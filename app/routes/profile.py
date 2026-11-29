"""User profile routes."""
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.models import UserCreate
from app.auth import get_current_user, get_password_hash
from app import database as db


router = APIRouter(prefix="/api", tags=["profile"])


class ProfilePictureUpdate(BaseModel):
    """Model for profile picture update."""
    profile_picture_base64: Optional[str] = None


@router.get("/user-profile")
def get_user_profile(user: dict = Depends(get_current_user)):
    """Get current user's profile including profile picture."""
    with db.get_db() as conn:
        profile_picture = db.get_user_profile_picture(conn, user["id"])
    
    return {
        "name": user["name"],
        "email": user["email"],
        "phone": user["phone"],
        "location": user["location"],
        "linkedin": user["linkedin"],
        "linkedin_blocked": user.get("linkedin_blocked", 0),
        "github": user["github"],
        "website": user["website"],
        "profile_picture_base64": profile_picture
    }


@router.put("/user-profile")
def update_user_profile(
    user_data: UserCreate,
    user: dict = Depends(get_current_user)
):
    """Update current user's profile."""
    with db.get_db() as conn:
        password_hash = None
        if user_data.password:
            password_hash = get_password_hash(user_data.password)
        
        db.update_user(
            conn,
            user_id=user["id"],
            name=user_data.name,
            email=user_data.email,
            phone=user_data.phone,
            location=user_data.location,
            linkedin=user_data.linkedin,
            linkedin_blocked=user_data.linkedin_blocked or False,
            github=user_data.github,
            website=user_data.website,
            password_hash=password_hash
        )
        
        updated = db.get_user_by_id(conn, user["id"])
        profile_picture = db.get_user_profile_picture(conn, user["id"])
    
    return {
        "name": updated["name"],
        "email": updated["email"],
        "phone": updated["phone"],
        "location": updated["location"],
        "linkedin": updated["linkedin"],
        "linkedin_blocked": updated.get("linkedin_blocked", 0),
        "github": updated["github"],
        "website": updated["website"],
        "profile_picture_base64": profile_picture
    }


@router.put("/user-profile/picture")
def update_profile_picture(
    data: ProfilePictureUpdate,
    user: dict = Depends(get_current_user)
):
    """Update user's profile picture."""
    with db.get_db() as conn:
        db.update_user_profile_picture(conn, user["id"], data.profile_picture_base64)
    
    return {"success": True, "message": "Profile picture updated"}


@router.delete("/user-profile/picture")
def delete_profile_picture(user: dict = Depends(get_current_user)):
    """Delete user's profile picture."""
    with db.get_db() as conn:
        db.update_user_profile_picture(conn, user["id"], None)
    
    return {"success": True, "message": "Profile picture deleted"}
