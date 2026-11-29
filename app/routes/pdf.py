"""PDF generation routes - generates PDF server-side with WeasyPrint."""
import os
import base64
import io
import logging
from functools import lru_cache
from typing import List

from fastapi import APIRouter, Request, Depends
from fastapi.responses import JSONResponse, Response
import jinja2
from PIL import Image

try:
    from weasyprint import HTML
except Exception as exc:  # pragma: no cover - depends on host system libraries
    # WeasyPrint needs Pango/HarfBuzz/Fontconfig at import time. Some hosts
    # (including FastAPI Cloud) don't provide those native libraries, so keep
    # the app bootable and let the browser fallback handle PDF generation.
    HTML = None
    logging.warning(
        "WeasyPrint unavailable (%s); server-side PDF rendering is disabled "
        "and the client-side html2pdf.js fallback will be used.",
        exc,
    )

from app.models import ResumeData, Experience, Education
from app.auth import get_current_user
from app import database as db


router = APIRouter(tags=["pdf"])

TEMPLATE_DIR = "html_templates"
STATIC_DIR = "static"

# Image compression settings
MAX_IMAGE_WIDTH = 400  # pixels
MAX_IMAGE_HEIGHT = 500  # pixels
JPEG_QUALITY = 70  # 0-100, lower = smaller file

# Contact icons are raster art. Downscale them before embedding as data URIs
# so each template only carries a few kilobytes of icon data.
CONTACT_ICON_SIZE = 96

_WEBSITE_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
    '<circle cx="12" cy="12" r="10" fill="#111"/>'
    '<g fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round">'
    '<circle cx="12" cy="12" r="7.4"/>'
    '<path d="M4.6 12h14.8"/>'
    '<path d="M12 4.6c2.2 2.2 2.2 12.6 0 14.8"/>'
    '<path d="M12 4.6c-2.2 2.2-2.2 12.6 0 14.8"/>'
    "</g></svg>"
)


def list_template_names() -> list[str]:
    """Return the available resume template filenames."""
    return sorted(
        filename for filename in os.listdir(TEMPLATE_DIR) if filename.endswith(".html")
    )


def external_url(value: str | None) -> str:
    """Turn a bare domain or profile handle into a clickable http(s) URL."""
    if not value:
        return ""
    value = value.strip()
    if value.startswith(("http://", "https://", "mailto:")):
        return value
    return f"https://{value}"


@lru_cache(maxsize=None)
def icon_data_uri(filename: str, gray: bool = False) -> str:
    """
    Return a static contact icon as a self-contained data URI.

    Data URIs work both in WeasyPrint and in the client-side html2pdf fallback,
    unlike file paths which depend on the renderer's base URL.
    """
    name = os.path.basename(filename)

    if name in ("website.png", "website.svg"):
        svg = _WEBSITE_ICON_SVG.encode("utf-8")
        return "data:image/svg+xml;base64," + base64.b64encode(svg).decode()

    path = os.path.join(STATIC_DIR, name)
    try:
        with Image.open(path) as source:
            image = source.convert("RGBA")
            if gray:
                alpha = image.getchannel("A")
                image = image.convert("L")
                image.putalpha(alpha)
            image.thumbnail(
                (CONTACT_ICON_SIZE, CONTACT_ICON_SIZE),
                Image.Resampling.LANCZOS,
            )
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=True)
    except Exception as exc:
        logging.warning("Unable to load contact icon %s: %s", path, exc)
        return ""

    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def save_resume_data(conn, data: ResumeData, user_id: int):
    """Save resume data to database (skills, experience, projects, etc.)"""
    # Save summary if provided
    if data.summary and data.summary.strip():
        existing_summary = db.get_summary_by_text(conn, data.summary, user_id)
        if not existing_summary:
            db.create_summary(conn, data.summary, user_id)

    # Save skills
    for skill_data in data.skills:
        if skill_data.skill_name and skill_data.skill_name.strip():
            existing_skill = db.get_skill_by_name(conn, skill_data.skill_name, user_id)
            if not existing_skill:
                db.create_skill(conn, skill_data.skill_name, user_id, skill_data.bullet_points)

    # Save experiences
    for exp_data in data.experience:
        if exp_data.experience_name and exp_data.experience_name.strip():
            existing_exp = db.get_experience_by_details(
                conn, exp_data.experience_name, exp_data.start_year, exp_data.end_year, user_id
            )
            if not existing_exp:
                db.create_experience(
                    conn, exp_data.experience_name, user_id,
                    exp_data.start_year, exp_data.end_year, exp_data.bullet_points
                )

    # Save projects
    for proj_data in data.projects:
        if proj_data.project_name and proj_data.project_name.strip():
            existing_proj = db.get_project_by_details(
                conn, proj_data.project_name, proj_data.github_link, user_id
            )
            if not existing_proj:
                db.create_project(
                    conn, proj_data.project_name, user_id,
                    proj_data.github_link, proj_data.bullet_points
                )

    # Save education
    for edu_data in data.education:
        if edu_data.education_name and edu_data.education_name.strip():
            existing_edu = db.get_education_by_details(
                conn, edu_data.education_name, edu_data.institution,
                edu_data.start, edu_data.end, edu_data.grade, user_id
            )
            if not existing_edu:
                db.create_education(
                    conn, edu_data.education_name, edu_data.institution, user_id,
                    edu_data.start, edu_data.end, edu_data.grade
                )

    # Save references
    for ref_data in data.references:
        if ref_data.referer_name and ref_data.referer_name.strip():
            existing_ref = db.get_reference_by_details(
                conn, ref_data.referer_name, ref_data.referer_institute,
                ref_data.position, ref_data.connection_type, ref_data.institution_url, user_id
            )
            if not existing_ref:
                db.create_reference(
                    conn, ref_data.referer_name, ref_data.referer_institute, user_id,
                    ref_data.position, ref_data.connection_type, ref_data.institution_url
                )


def compress_image_for_pdf(image_base64: str) -> str | None:
    """
    Compress an image for PDF embedding.
    - Resize if too large
    - Convert to JPEG with quality compression
    - Return as data URI
    """
    try:
        # Extract base64 data
        if ',' in image_base64:
            image_data_b64 = image_base64.split(',', 1)[1]
        else:
            image_data_b64 = image_base64
        
        image_data = base64.b64decode(image_data_b64)
        image = Image.open(io.BytesIO(image_data))
        
        # Convert to RGB if needed (for JPEG)
        if image.mode in ('RGBA', 'LA', 'P'):
            # Create white background for transparent images
            background = Image.new('RGB', image.size, (255, 255, 255))
            if image.mode == 'P':
                image = image.convert('RGBA')
            background.paste(image, mask=image.split()[-1] if image.mode == 'RGBA' else None)
            image = background
        elif image.mode != 'RGB':
            image = image.convert('RGB')
        
        # Resize if too large
        width, height = image.size
        if width > MAX_IMAGE_WIDTH or height > MAX_IMAGE_HEIGHT:
            ratio = min(MAX_IMAGE_WIDTH / width, MAX_IMAGE_HEIGHT / height)
            new_size = (int(width * ratio), int(height * ratio))
            image = image.resize(new_size, Image.Resampling.LANCZOS)
        
        # Save as JPEG with compression
        buffered = io.BytesIO()
        image.save(buffered, format="JPEG", quality=JPEG_QUALITY, optimize=True)
        
        return f"data:image/jpeg;base64,{base64.b64encode(buffered.getvalue()).decode()}"
    
    except Exception as e:
        logging.error(f"Error compressing image: {e}")
        return None


def convert_html_to_pdf(html_content: str) -> tuple[bytes | None, bool]:
    """
    Convert HTML content to PDF using WeasyPrint.
    Returns tuple of (pdf_bytes, success_status).
    """
    if HTML is None:
        return None, False

    try:
        pdf_bytes = HTML(
            string=html_content,
            base_url=os.path.abspath(TEMPLATE_DIR) + os.sep,
        ).write_pdf()
        return pdf_bytes, True
    except Exception:
        logging.exception("WeasyPrint failed to render the resume")
        return None, False


@router.post("/generate-pdf")
def generate_pdf(
    data: ResumeData,
    request: Request,
    user: dict = Depends(get_current_user)
):
    """
    Generate resume PDF server-side using WeasyPrint.
    Returns PDF binary directly, or falls back to HTML for client-side generation.
    
    Note: ATS optimization is NOT re-run here. The frontend should call
    /api/ats-optimize first if needed, which updates the form data.
    The form data sent here is used as-is to generate the PDF.
    This ensures the PDF matches what the user sees in the form.
    """
    try:
        # Note: We intentionally do NOT re-run ATS optimization here.
        # The frontend calls /api/ats-optimize which updates the form,
        # then the form data is sent here as-is.
        # Re-running optimization would produce different results without
        # the user's selected_missing_skills.

        # Save resume data to database
        with db.get_db() as conn:
            save_resume_data(conn, data, user["id"])

        template_name = os.path.basename(
            request.headers.get("X-Template-Name", "basic_resume.html") or "basic_resume.html"
        )

        if template_name not in list_template_names():
            return JSONResponse({"error": f"Template '{template_name}' not found."}, status_code=404)

        # Set up Jinja2 environment for HTML templates
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(TEMPLATE_DIR),
            autoescape=True
        )
        env.filters["url"] = external_url
        env.filters["icon"] = icon_data_uri
        template = env.get_template(template_name)

        # Process profile image to base64 data URI with compression
        # Priority: 1) image from request, 2) stored profile picture
        image_data_uri = None
        image_base64_to_use = data.image_base64
        
        # If no image in request, try to use stored profile picture
        if not image_base64_to_use:
            with db.get_db() as conn:
                stored_picture = db.get_user_profile_picture(conn, user["id"])
                if stored_picture:
                    image_base64_to_use = stored_picture
        
        if image_base64_to_use:
            # Use compressed image for smaller PDF size
            image_data_uri = compress_image_for_pdf(image_base64_to_use)

        # Update contact info from user data
        contact_data = {
            "email": data.contact.email or user["email"],
            "phone": data.contact.phone or user["phone"],
            "location": data.contact.location or user["location"],
            "linkedin": data.contact.linkedin or user["linkedin"],
            "linkedin_blocked": data.contact.linkedin_blocked or user.get("linkedin_blocked", 0),
            "github": data.contact.github or user["github"],
            "website": data.contact.website or user["website"]
        }

        # Sanitize experience and education dates
        sanitized_exp: List[Experience] = []
        sanitized_edu: List[Education] = []

        for exp in data.experience:
            if exp.end_year == "":
                new_exp = Experience(
                    experience_name=exp.experience_name,
                    bullet_points=exp.bullet_points,
                    start_year=exp.start_year,
                    end_year="Present"
                )
                sanitized_exp.append(new_exp)
            else:
                sanitized_exp.append(exp)

        for edu in data.education:
            if edu.end == "":
                new_edu = Education(
                    education_name=edu.education_name,
                    institution=edu.institution,
                    start=edu.start,
                    grade=edu.grade,
                    end="Present",
                )
                sanitized_edu.append(new_edu)
            else:
                sanitized_edu.append(edu)

        data.experience = sanitized_exp
        data.education = sanitized_edu

        # Render HTML template
        html_content = template.render(
            name=data.name or user["name"],
            contact=contact_data,
            summary=data.summary,
            image_data_uri=image_data_uri,
            skills=[s.model_dump() for s in data.skills],
            experience=[e.model_dump() for e in data.experience],
            projects=[p.model_dump() for p in data.projects],
            education=[e.model_dump() for e in data.education],
            references=[r.model_dump() for r in data.references]
        )

        # Check if client prefers HTML fallback (for client-side PDF generation)
        prefer_html = request.headers.get("X-Prefer-HTML", "false").lower() == "true"
        
        if prefer_html:
            # Return HTML for client-side PDF generation (fallback mode)
            return JSONResponse({
                "html": html_content,
                "filename": "resume.pdf",
                "fallback": True
            })

        # Generate PDF server-side using WeasyPrint
        pdf_bytes, success = convert_html_to_pdf(html_content)
        
        if not success or pdf_bytes is None:
            logging.warning("Server-side PDF generation failed, returning HTML for fallback")
            # Return HTML for client-side fallback
            return JSONResponse({
                "html": html_content,
                "filename": "resume.pdf",
                "fallback": True
            })

        # Return PDF binary directly
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": "attachment; filename=resume.pdf"
            }
        )

    except Exception as e:
        import traceback
        logging.error(f"SERVER ERROR: {traceback.format_exc()}")
        return JSONResponse({"error": str(e)}, status_code=500)


@router.post("/save-json")
async def save_json(
    data: ResumeData,
    user: dict = Depends(get_current_user)
):
    """Save resume data without generating PDF."""
    with db.get_db() as conn:
        save_resume_data(conn, data, user["id"])
    
    response_data = data.model_dump()
    response_data["image_base64"] = None
    return JSONResponse(response_data)


@router.get("/templates")
def list_templates():
    """List available resume templates."""
    try:
        return JSONResponse(list_template_names())
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
