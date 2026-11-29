"""LLM client setup and ATS optimization functions."""
from typing import List, Optional, Dict, Any
import logging
from fastapi import HTTPException
from instructor import AsyncInstructor, from_provider

from app.config import settings
from app.models import (
    Skill, Experience, Project, ATSResumeData, ATSGapsResponse,
    ATSResumeDataV2, SkillModification, NewSkill
)
from app import database as db
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# LLM Prompts
PROMPT_GAPS = """
You are an expert ATS (Applicant Tracking System) analyzer and technical recruiter.
Your task is to compare a provided Job Description against a User's Profile (skills, experience, and projects) and extract ONLY the actionable hard skills that the user is missing.

### DEFINITION OF "ACTIONABLE SKILLS"
- **INCLUDE (Hard Skills & Tools):** Programming languages, frameworks, libraries, APIs, databases, cloud platforms, architecture patterns, and specific technical methodologies. 
  - *Examples:* "Python", "TensorFlow", "React.js", "Docker", "Computer Vision", "CI/CD", "A/B Testing", "OAuth2".
- **EXCLUDE (Soft Skills & Requirements):** 
  - Soft skills (e.g., "Communication", "Leadership", "Detail-oriented", "Problem-solving").
  - Broad responsibilities (e.g., "Manage a team", "Cross-functional collaboration", "Lead projects").
  - Baseline qualifications (e.g., "5+ years of experience", "BSc/MSc in Computer Science", "Must work in EST timezone").
  - Vague industry domains (e.g., "Healthcare sector experience", "Fintech background").

### EXTRACTION RULES
1. **Semantic Matching:** Recognize common synonyms and abbreviations. If the job requires "Node.js" or "PostgreSQL" and the user has "Node" or "Postgres", DO NOT list it as missing.
2. **Strict Subtraction:** Only extract skills explicitly mentioned in the Job Description that are demonstrably absent from the user's profile.
3. **Granularity:** Keep the extracted skills concise and exact (e.g., output "Kubernetes", not "Experience deploying with Kubernetes").
"""

PROMPT_FINAL = """
You are an ATS optimized Resume Assistant. Given:
- A job description
- A user's skills/experience/projects (from their DB)
- A list of user-confirmed additional skills (the user claims they have)

Pick the most relevant items and rewrite bullets to match the job description.
Be as direct and concise as possible.
Do not add any skills/experience/projects the user doesn't have.
Only include user-confirmed additional skills.
"""

# New V2 prompt with ID-based handling
PROMPT_FINAL_V2 = """
You are an ATS optimized Resume Assistant. You will receive:
1. A job description
2. User's existing skills with their IDs and bullet points
3. User's existing projects with their IDs
4. User-confirmed additional skills (optional)

Your task is to optimize the resume for the job. Follow these rules STRICTLY:

## SKILLS - Categorize into 3 groups:

1. **unchanged_skill_ids**: List of skill IDs to include AS-IS.
   - Use this for skills that are already well-written for the job
   - No modifications needed - just include the ID

2. **modified_skills**: Skills that need bullet point rewrites.
   - Provide the skill_id AND new bullet_points
   - Rewrite/Add bullets to better match job keywords and requirements
   - Must keep the same skill category name

3. **new_skills**: Create ONLY from user-confirmed additional skills.
   - If user confirmed they have skill X, Y, Z, you may create a new skill category for it(Only if needed)
   - Provide skill_name and bullet_points
   - NEVER invent skills the user hasn't confirmed

## PROJECTS - Only select by ID, NEVER modify:
- Return only the project IDs in selected_project_ids
- DO NOT modify project bullet points
- Projects are included exactly as stored

## IMPORTANT RULES:
- Every skill ID must appear in EXACTLY ONE category (unchanged, modified, or nowhere)
- Never include a skill in both unchanged_skill_ids AND modified_skills
- Only create new_skills from the user-confirmed additional skills list
- For projects, ONLY return IDs - never change their content
- Try to consolidate as much bullets in existing skills as possible before creating new skill categories
"""


# Global client references (set during app startup)
_llm_client: Optional[AsyncInstructor] = None
_fallback_llm_client: Optional[AsyncInstructor] = None


def _normalize_model_name(model: str) -> str:
    """Accept both ``gemini-3.5-flash`` and ``google/gemini-3.5-flash``."""
    return model.strip().removeprefix("google/")


def _build_client(model: str) -> AsyncInstructor:
    """Create an async Instructor client for a Gemini model."""
    return from_provider(
        f"google/{_normalize_model_name(model)}",
        async_client=True,
        api_key=settings.GEMINI_API_KEY,
    )


def init_llm_client() -> Optional[AsyncInstructor]:
    """Initialize the Gemini client, plus an optional fallback model."""
    global _llm_client, _fallback_llm_client
    
    if not settings.has_llm_config:
        return None
    
    try:
        _llm_client = _build_client(settings.GEMINI_MODEL)
        
        fallback_model = settings.GEMINI_FALLBACK_MODEL
        if (
            fallback_model
            and _normalize_model_name(fallback_model)
            != _normalize_model_name(settings.GEMINI_MODEL)
        ):
            _fallback_llm_client = _build_client(fallback_model)
        else:
            _fallback_llm_client = None
        
        return _llm_client
    except Exception as e:
        _llm_client = None
        _fallback_llm_client = None
        raise RuntimeError(f"Failed to initialize Gemini client: {e}") from e


def get_llm_client() -> Optional[AsyncInstructor]:
    """Get the primary LLM client instance."""
    return _llm_client


def _is_unavailable(exc: BaseException) -> bool:
    """Return True for transient Gemini availability/quota errors."""
    seen: set[int] = set()
    current: Optional[BaseException] = exc
    
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        code = getattr(current, "status_code", None) or getattr(current, "code", None)
        text = str(current).upper()
        if (
            code in (429, 503)
            or "UNAVAILABLE" in text
            or "RESOURCE_EXHAUSTED" in text
            or "OVERLOADED" in text
        ):
            return True
        current = current.__cause__ or current.__context__
    
    return False


async def _create_structured(**kwargs: Any):
    """
    Run an Instructor structured call, retrying once with the fallback model
    when the primary Gemini model is temporarily unavailable.
    """
    client = get_llm_client()
    if not client:
        raise HTTPException(status_code=503, detail="LLM client not configured")
    
    try:
        return await client.create(**kwargs)
    except Exception as exc:
        if _is_unavailable(exc) and _fallback_llm_client is not None:
            logger.warning(
                "Gemini model %s unavailable; retrying with fallback %s",
                settings.GEMINI_MODEL,
                settings.GEMINI_FALLBACK_MODEL,
            )
            try:
                return await _fallback_llm_client.create(**kwargs)
            except Exception as fallback_exc:
                logger.warning("Gemini fallback model failed: %s", fallback_exc)
                raise HTTPException(
                    status_code=503,
                    detail="Gemini is temporarily unavailable. Please try again in a moment.",
                ) from fallback_exc
        
        if _is_unavailable(exc):
            logger.warning("Gemini model unavailable: %s", exc)
            raise HTTPException(
                status_code=503,
                detail="Gemini is temporarily unavailable. Please try again in a moment.",
            ) from exc
        
        logger.exception("Gemini request failed")
        raise HTTPException(
            status_code=500,
            detail=f"LLM processing error: {exc}",
        ) from exc


def fetch_user_skills(conn, user_id: int) -> List[Skill]:
    """Fetch all skills for a user as Skill models (using base versions)."""
    skills_data = db.get_skills_with_base_versions(conn, user_id)
    return [
        Skill(
            skill_name=s["skill_name"],
            bullet_points=s.get("bullet_points", [])
        )
        for s in skills_data
    ]


def fetch_user_skills_with_ids(conn, user_id: int) -> List[Dict[str, Any]]:
    """Fetch all skills with IDs for LLM context (V2)."""
    skills_data = db.get_skills_with_base_versions(conn, user_id)
    return [
        {
            "id": s["id"],
            "skill_name": s["skill_name"],
            "bullet_points": s.get("bullet_points", [])
        }
        for s in skills_data
    ]


def fetch_user_experiences(conn, user_id: int) -> List[Experience]:
    """Fetch all experiences for a user as Experience models."""
    exps_data = db.get_experiences(conn, user_id)
    return [
        Experience(
            experience_name=e["experience_name"],
            bullet_points=e.get("bullet_points", []),
            start_year=e.get("start_year"),
            end_year=e.get("end_year")
        )
        for e in exps_data
    ]


def fetch_user_projects(conn, user_id: int) -> List[Project]:
    """Fetch all projects for a user as Project models (using base versions)."""
    projs_data = db.get_projects_with_base_versions(conn, user_id)
    return [
        Project(
            project_name=p["project_name"],
            bullet_points=p.get("bullet_points", []),
            github_link=p.get("github_link")
        )
        for p in projs_data
    ]


def fetch_user_projects_with_ids(conn, user_id: int) -> List[Dict[str, Any]]:
    """Fetch all projects with IDs for LLM context (V2)."""
    projs_data = db.get_projects_simple(conn, user_id)
    return [
        {
            "id": p["id"],
            "project_name": p["project_name"],
            "bullet_points": p.get("bullet_points", []),
            "github_link": p.get("github_link")
        }
        for p in projs_data
    ]


async def run_ats_gaps(job_description: str, user_id: int) -> ATSGapsResponse:
    """Run ATS gaps analysis to find missing skills."""
    with db.get_db() as conn:
        skills = fetch_user_skills(conn, user_id)
        experience = fetch_user_experiences(conn, user_id)
        projects = fetch_user_projects(conn, user_id)
    
    input_str = f"Job Description:\n{job_description}\n\n"
    input_str += "User's Skills:\n"
    for skill in skills:
        input_str += skill.to_ai_context_string() + "\n"
    input_str += "\nUser's Experience:\n"
    for exp in experience:
        input_str += exp.to_ai_context_string() + "\n"
    input_str += "\nUser's Projects:\n"
    for proj in projects:
        input_str += proj.to_ai_context_string() + "\n"
    
    return await _create_structured(
        messages=[
            {"role": "system", "content": PROMPT_GAPS},
            {"role": "user", "content": input_str}
        ],
        max_tokens=1000,
        response_model=ATSGapsResponse,
    )


def _generate_job_summary(job_description: str, max_length: int = 100) -> str:
    """Generate a short summary of the job description for version naming."""
    # Take first few words or sentences
    clean_desc = " ".join(job_description.split())
    if len(clean_desc) <= max_length:
        return clean_desc
    return clean_desc[:max_length].rsplit(' ', 1)[0] + "..."


def save_ats_versions(conn, user_id: int, ats_data: "ATSResumeData", 
                      job_description: str) -> None:
    """
    LEGACY: Save ATS-optimized skills and projects as new versions.
    This creates new version records for each optimized skill/project.
    """
    job_summary = _generate_job_summary(job_description)
    version_name = f"ATS Optimized: {job_summary}"
    
    # Save optimized skills as new versions
    for skill in ats_data.skills:
        if skill.skill_name and skill.bullet_points:
            db.get_or_create_skill_with_version(
                conn,
                skill_name=skill.skill_name,
                user_id=user_id,
                bullet_points=skill.bullet_points,
                version_name=version_name,
                is_base=False,
                job_description_summary=job_summary
            )
    
    # NOTE: Projects are no longer versioned in V2
    # Legacy code kept for backward compatibility
    for project in ats_data.projects:
        if project.project_name and project.bullet_points:
            db.get_or_create_project_with_version(
                conn,
                project_name=project.project_name,
                user_id=user_id,
                bullet_points=project.bullet_points,
                github_link=project.github_link,
                version_name=version_name,
                is_base=False,
                job_description_summary=job_summary
            )


def save_ats_versions_v2(conn, user_id: int, ats_data: "ATSResumeDataV2", 
                          job_description: str) -> None:
    """
    Save ATS-optimized skills as new versions (V2).
    
    Only creates versions for:
    - modified_skills: Existing skills with new bullet points
    - new_skills: New skill categories from user-confirmed additional skills
    
    Does NOT create versions for:
    - unchanged_skill_ids: These are used as-is
    - selected_project_ids: Projects are not versioned
    """
    job_summary = _generate_job_summary(job_description)
    version_name = f"ATS Optimized: {job_summary}"
    
    # modified_skills - Create new versions with modified bullets
    for mod_skill in ats_data.modified_skills:
        if mod_skill.skill_id and mod_skill.bullet_points:
            db.create_skill_version(
                conn,
                skill_id=mod_skill.skill_id,
                bullet_points=mod_skill.bullet_points,
                version_name=version_name,
                is_base=False,
                job_description_summary=job_summary
            )
    
    # new_skills - Create new skill + base version
    for new_skill in ats_data.new_skills:
        if new_skill.skill_name and new_skill.bullet_points:
            db.get_or_create_skill_with_version(
                conn,
                skill_name=new_skill.skill_name,
                user_id=user_id,
                bullet_points=new_skill.bullet_points,
                version_name=version_name,
                is_base=True,  # New skills get their first version as base
                job_description_summary=job_summary
            )
    
    # unchanged_skill_ids - No action needed, they stay as-is
    # selected_project_ids - No action (projects are not versioned)


async def run_ats_optimization(
    job_description: str, 
    user_id: int, 
    selected_missing_skills: Optional[List[str]] = None,
    save_versions: bool = True
) -> ATSResumeData:
    """
    Run ATS optimization to tailor resume for a job.
    
    Args:
        job_description: The job description to optimize for
        user_id: The user's ID
        selected_missing_skills: Optional list of additional skills user confirmed
        save_versions: If True, saves optimized content as new versions (default: True)
    
    Returns:
        ATSResumeData with optimized summary, skills, experience, and projects
    """
    with db.get_db() as conn:
        skills = fetch_user_skills(conn, user_id)
        experience = fetch_user_experiences(conn, user_id)
        projects = fetch_user_projects(conn, user_id)
    
    input_str = f"Job Description:\n{job_description}\n\n"
    input_str += "User's Skills:\n"
    for skill in skills:
        input_str += skill.to_ai_context_string() + "\n"
    input_str += "\nUser's Experience: (Note: You must copy paste the experience from here which are relevant to the job description)\n"
    for exp in experience:
        input_str += exp.to_ai_context_string() + "\n"
    input_str += "\nUser's Projects: (Note: You must copy paste the projects from here which are relevant to the job description)\n"
    for proj in projects:
        input_str += proj.to_ai_context_string() + "\n"
    
    if selected_missing_skills:
        input_str += "\nUser-Confirmed Additional Skills: (Note: Also create bullet points for these skills and add those bullet points in relevent skill category. You can also create new skill categories if the bullet points do not fit in existing categories)\n"
        for skill in selected_missing_skills:
            input_str += f"- {skill}\n"
    
    ats_data = await _create_structured(
        messages=[
            {"role": "system", "content": PROMPT_FINAL},
            {"role": "user", "content": input_str}
        ],
        max_tokens=3000,
        response_model=ATSResumeData,
    )
    
    # Auto-save optimized versions
    if save_versions:
        with db.get_db() as conn:
            save_ats_versions(conn, user_id, ats_data, job_description)
    
    return ats_data


def _build_skill_context_with_ids(skills: List[Dict[str, Any]]) -> str:
    """Build skill context string with IDs for V2 prompt."""
    context = ""
    for skill in skills:
        bullets_str = "\n".join([f"  - {bp}" for bp in skill.get("bullet_points", [])])
        context += f"[ID: {skill['id']}] {skill['skill_name']}\n{bullets_str}\n\n"
    return context


def _build_project_context_with_ids(projects: List[Dict[str, Any]]) -> str:
    """Build project context string with IDs for V2 prompt."""
    context = ""
    for proj in projects:
        bullets_str = "\n".join([f"  - {bp}" for bp in proj.get("bullet_points", [])])
        github = f" (GitHub: {proj['github_link']})" if proj.get("github_link") else ""
        context += f"[ID: {proj['id']}] {proj['project_name']}{github}\n{bullets_str}\n\n"
    return context


async def run_ats_optimization_v2(
    job_description: str, 
    user_id: int, 
    selected_missing_skills: Optional[List[str]] = None,
    save_versions: bool = True
) -> ATSResumeDataV2:
    """
    Run ATS optimization V2 with ID-based response.
    
    This version:
    - Returns skill IDs for unchanged skills (no version created)
    - Returns modified skill IDs with new bullets (version created)
    - Returns new skills from user-confirmed additions (skill + version created)
    - Returns project IDs only (no project modifications)
    - Experience is NOT sent to LLM - fetched directly from DB
    
    Args:
        job_description: The job description to optimize for
        user_id: The user's ID
        selected_missing_skills: Optional list of additional skills user confirmed
        save_versions: If True, saves optimized content as new versions (default: True)
    
    Returns:
        ATSResumeDataV2 with categorized skills and project IDs
    """
    with db.get_db() as conn:
        skills_with_ids = fetch_user_skills_with_ids(conn, user_id)
        projects_with_ids = fetch_user_projects_with_ids(conn, user_id)
    
    # Build context with IDs (no experience - it's fetched directly from DB)
    input_str = f"## Job Description:\n{job_description}\n\n"
    
    input_str += "## User's Existing Skills (with IDs):\n"
    input_str += _build_skill_context_with_ids(skills_with_ids)
    
    input_str += "## User's Existing Projects (with IDs):\n"
    input_str += _build_project_context_with_ids(projects_with_ids)
    
    if selected_missing_skills:
        input_str += "\n## User-Confirmed Additional Skills:\n"
        input_str += "(You may create new skill categories from these)\n"
        for skill in selected_missing_skills:
            input_str += f"- {skill}\n"
    else:
        input_str += "\n## User-Confirmed Additional Skills: None\n"
    
    input_str += "\n## Available Skill IDs: " + ", ".join([str(s["id"]) for s in skills_with_ids])
    input_str += "\n## Available Project IDs: " + ", ".join([str(p["id"]) for p in projects_with_ids])
    
    ats_data = await _create_structured(
        messages=[
            {"role": "system", "content": PROMPT_FINAL_V2},
            {"role": "user", "content": input_str}
        ],
        max_tokens=3000,
        response_model=ATSResumeDataV2,
    )
    
    # Drop hallucinated or cross-user IDs before they reach the resolver or DB.
    valid_skill_ids = {skill["id"] for skill in skills_with_ids}
    valid_project_ids = {project["id"] for project in projects_with_ids}
    ats_data.unchanged_skill_ids = [
        skill_id for skill_id in ats_data.unchanged_skill_ids
        if skill_id in valid_skill_ids
    ]
    ats_data.modified_skills = [
        mod_skill for mod_skill in ats_data.modified_skills
        if mod_skill.skill_id in valid_skill_ids
    ]
    ats_data.selected_project_ids = [
        project_id for project_id in ats_data.selected_project_ids
        if project_id in valid_project_ids
    ]
    
    # Auto-save optimized versions (only for modified and new skills)
    if save_versions:
        with db.get_db() as conn:
            save_ats_versions_v2(conn, user_id, ats_data, job_description)
    
    return ats_data
