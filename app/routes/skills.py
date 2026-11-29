"""Skills CRUD routes with version management."""
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status

from app.models import Skill, SkillVersionResponse, SetBaseVersionRequest
from app.auth import get_current_user
from app import database as db


router = APIRouter(prefix="/api", tags=["skills"])


@router.get("/skills")
def get_skills(
    q: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    """Get all skills for the current user with base version bullets."""
    with db.get_db() as conn:
        skills = db.get_skills_with_base_versions(conn, user["id"], query=q)
    
    return [
        {
            "id": s["id"],
            "skill_name": s["skill_name"],
            "bullet_points": s.get("bullet_points", [])
        }
        for s in skills
    ]


@router.get("/skills_with_bullets")
def get_skills_with_bullets(
    q: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    """Get all skills with bullets for the current user."""
    return get_skills(q=q, user=user)


@router.get("/skills/{skill_id}/bullets")
def get_skill_bullets(
    skill_id: int,
    q: Optional[str] = None,
    user: dict = Depends(get_current_user)
):
    """Get bullets for a specific skill."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        
        bullets = db.get_skill_bullets(conn, skill_id, query=q)
    
    return bullets


@router.post("/skills", status_code=status.HTTP_201_CREATED)
def create_skill(
    skill_data: Skill,
    user: dict = Depends(get_current_user)
):
    """Create a new skill with a base version."""
    with db.get_db() as conn:
        existing = db.get_skill_by_name(conn, skill_data.skill_name, user["id"])
        if existing:
            raise HTTPException(status_code=409, detail="A skill with this name already exists.")

        # Create skill in old table for backward compatibility
        skill_id = db.create_skill(
            conn, 
            skill_data.skill_name, 
            user["id"], 
            skill_data.bullet_points
        )
        
        # Also create base version in new versioning system
        db.create_skill_version(
            conn,
            skill_id=skill_id,
            bullet_points=skill_data.bullet_points,
            version_name="Base Version",
            is_base=True
        )
        
        bullets = db.get_skill_bullets(conn, skill_id)
    
    return {
        "id": skill_id,
        "skill_name": skill_data.skill_name,
        "bullet_points": bullets
    }


@router.get("/skills/{skill_id}")
def get_skill(
    skill_id: int,
    user: dict = Depends(get_current_user)
):
    """Get a single skill by ID with base version bullets."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id_with_bullets(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
    
    return {
        "id": skill["id"],
        "skill_name": skill["skill_name"],
        "bullet_points": skill.get("bullet_points", [])
    }


@router.put("/skills/{skill_id}")
def update_skill(
    skill_id: int,
    skill_data: Skill,
    user: dict = Depends(get_current_user)
):
    """Update a skill (modifies the base version directly)."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")

        # Update the old skill_bullets table
        db.update_skill(conn, skill_id, skill_data.skill_name, skill_data.bullet_points)
        
        # Also update the base version in the versioning system
        db.update_base_skill_version(conn, skill_id, skill_data.bullet_points)
        
        bullets = db.get_skill_bullets(conn, skill_id)
    
    return {
        "id": skill_id,
        "skill_name": skill_data.skill_name,
        "bullet_points": bullets
    }


@router.delete("/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(
    skill_id: int,
    user: dict = Depends(get_current_user)
):
    """Delete a skill."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")

        db.delete_skill(conn, skill_id)
    return


# =============================================================================
# VERSION MANAGEMENT ENDPOINTS
# =============================================================================

@router.get("/skills/{skill_id}/versions")
def get_skill_versions(
    skill_id: int,
    user: dict = Depends(get_current_user)
) -> List[SkillVersionResponse]:
    """Get all versions for a skill."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        
        versions = db.get_skill_versions(conn, skill_id)
    
    return [
        SkillVersionResponse(
            id=v["id"],
            skill_id=skill_id,
            version_name=v.get("version_name"),
            is_base=bool(v.get("is_base")),
            job_description_summary=v.get("job_description_summary"),
            created_at=v.get("created_at"),
            bullet_points=v.get("bullet_points", [])
        )
        for v in versions
    ]


@router.put("/skills/{skill_id}/versions/{version_id}/set-base")
def set_skill_version_as_base(
    skill_id: int,
    version_id: int,
    user: dict = Depends(get_current_user)
):
    """Mark a version as the base version."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        
        success = db.set_skill_version_as_base(conn, skill_id, version_id)
        if not success:
            raise HTTPException(status_code=404, detail="Version not found")
    
    return {"success": True, "message": "Version set as base"}


@router.delete("/skills/{skill_id}/versions/{version_id}")
def delete_skill_version(
    skill_id: int,
    version_id: int,
    user: dict = Depends(get_current_user)
):
    """Delete a skill version."""
    with db.get_db() as conn:
        skill = db.get_skill_by_id(conn, skill_id, user["id"])
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        
        success, message = db.delete_skill_version(conn, skill_id, version_id)
        if not success:
            raise HTTPException(status_code=400, detail=message)
    
    return {"success": True, "message": message}
