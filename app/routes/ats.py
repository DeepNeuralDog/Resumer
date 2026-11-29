"""ATS optimization routes."""
from fastapi import APIRouter, Depends
from typing import List

from app.models import ATSOptimizeRequest, Skill, Project, Experience
from app.auth import get_current_user
from app.llm import run_ats_gaps, run_ats_optimization_v2
from app import database as db
import logging

router = APIRouter(prefix="/api", tags=["ats"])
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@router.post("/ats-gaps")
async def ats_gaps(
    payload: ATSOptimizeRequest,
    user: dict = Depends(get_current_user)
):
    """Analyze job description to find skill gaps."""
    gaps = await run_ats_gaps(payload.job_description, user["id"])
    logger.info(f"GAPS FOUND: {', '.join(gaps.missing_skills)}")
    return gaps


@router.post("/ats-optimize")
async def ats_optimize(
    payload: ATSOptimizeRequest,
    user: dict = Depends(get_current_user)
):
    """
    Optimize resume for a specific job description using V2 format.
    
    Returns a fully resolved response with:
    - skills: List of all skills (unchanged + modified + new) with full data
    - experience: All experiences from DB (no LLM rewriting)
    - projects: List of selected projects with full data
    - summary: Optimized summary
    """
    ats_data = await run_ats_optimization_v2(
        payload.job_description,
        user["id"],
        selected_missing_skills=payload.selected_missing_skills
    )
    
    # Resolve IDs to full data for frontend consumption
    with db.get_db() as conn:
        # Build skills list with full data
        skills: List[Skill] = []
        
        # 1. Unchanged skills - fetch from DB with base version bullets
        for skill_id in ats_data.unchanged_skill_ids:
            skill_data = db.get_skill_base_version(conn, skill_id)
            if skill_data:
                skills.append(Skill(
                    skill_name=skill_data["skill_name"],
                    bullet_points=skill_data.get("bullet_points", [])
                ))
        
        # 2. Modified skills - use the new bullets from LLM response
        for mod_skill in ats_data.modified_skills:
            # Get skill name from DB
            skill_data = db.get_skill_base_version(conn, mod_skill.skill_id)
            if skill_data:
                skills.append(Skill(
                    skill_name=skill_data["skill_name"],
                    bullet_points=mod_skill.bullet_points
                ))
        
        # 3. New skills - use data directly from response
        for new_skill in ats_data.new_skills:
            skills.append(Skill(
                skill_name=new_skill.skill_name,
                bullet_points=new_skill.bullet_points
            ))
        
        # Build projects list from selected IDs
        projects: List[Project] = []
        for project_id in ats_data.selected_project_ids:
            proj_data = db.get_project_by_id_with_bullets(conn, project_id, user["id"])
            if proj_data:
                projects.append(Project(
                    project_name=proj_data["project_name"],
                    bullet_points=proj_data.get("bullet_points", []),
                    github_link=proj_data.get("github_link")
                ))
        
        # Fetch ALL experiences from DB as-is (no LLM rewriting)
        experiences_data = db.get_experiences(conn, user["id"])
        experiences: List[Experience] = [
            Experience(
                experience_name=e["experience_name"],
                bullet_points=e.get("bullet_points", []),
                start_year=e.get("start_year"),
                end_year=e.get("end_year")
            )
            for e in experiences_data
        ]
    
    # Return in legacy-compatible format for frontend
    return {
        "summary": ats_data.summary,
        "skills": [s.model_dump() for s in skills],
        "experience": [e.model_dump() for e in experiences],
        "projects": [p.model_dump() for p in projects]
    }
