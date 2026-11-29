"""Pydantic models for request/response validation."""
from typing import List, Optional
from pydantic import BaseModel, Field


# =============================================================================
# USER MODELS
# =============================================================================

class UserCreate(BaseModel):
    name: str
    email: str
    password: str
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    linkedin_blocked: Optional[bool] = None
    github: Optional[str] = None
    website: Optional[str] = None


class UserLogin(BaseModel):
    email: str
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str


class TokenData(BaseModel):
    email: Optional[str] = None
    user_id: Optional[int] = None


# =============================================================================
# CONTACT MODEL
# =============================================================================

class Contact(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin: Optional[str] = None
    linkedin_blocked: Optional[bool] = None
    github: Optional[str] = None
    website: Optional[str] = None


# =============================================================================
# SUMMARY MODEL
# =============================================================================

class SummaryModel(BaseModel):
    text: str


# =============================================================================
# SKILL MODELS
# =============================================================================

class Skill(BaseModel):
    skill_name: str = Field(description="Name of the Skill Group/Category. This describes a category of skills which are related.")
    bullet_points: List[str] = Field(description="List of bullet points describing the skill category")

    def to_ai_context_string(self) -> str:
        bullets_str = "Skill_Bullet_Points\n".join([f"- {bp}" for bp in self.bullet_points])
        return f"Skill Catetory:  {self.skill_name}:\n{bullets_str}"


# =============================================================================
# EXPERIENCE MODELS
# =============================================================================

class Experience(BaseModel):
    experience_name: str = Field(description="Name of the Experience")
    bullet_points: List[str] = Field(description="List of bullet points describing the experience")
    start_year: Optional[str] = None
    end_year: Optional[str] = None

    def to_ai_context_string(self) -> str:
        bullets_str = "Experience_Bullet_Points\n".join([f"- {bp}" for bp in self.bullet_points])
        return f"Experience:  {self.experience_name} (From {self.start_year} to {self.end_year}):\n{bullets_str}"


# =============================================================================
# PROJECT MODELS
# =============================================================================

class Project(BaseModel):
    project_name: str = Field(description="Name of the Project")
    bullet_points: List[str] = Field(description="List of bullet points describing the project")
    github_link: Optional[str] = None

    def to_ai_context_string(self) -> str:
        bullets_str = "Project_Bullet_Points\n".join([f"- {bp}" for bp in self.bullet_points])
        return f"Project:  {self.project_name} (GitHub: {self.github_link}):\n{bullets_str}"


# =============================================================================
# EDUCATION MODELS
# =============================================================================

class Education(BaseModel):
    education_name: str
    institution: str
    start: Optional[str] = None
    end: Optional[str] = None
    grade: Optional[str] = None


# =============================================================================
# REFERENCE MODELS
# =============================================================================

class Reference(BaseModel):
    referer_name: str
    referer_institute: str
    position: Optional[str] = None
    connection_type: Optional[str] = None
    institution_url: Optional[str] = None


# =============================================================================
# RESUME DATA MODELS
# =============================================================================

class ResumeData(BaseModel):
    name: str
    contact: Contact
    summary: Optional[str] = None
    image_base64: Optional[str] = None
    skills: List[Skill]
    experience: List[Experience]
    projects: List[Project]
    education: List[Education]
    references: List[Reference]
    job_description: Optional[str] = None


# =============================================================================
# ATS MODELS
# =============================================================================

class ATSResumeData(BaseModel):
    """Legacy ATS response model - kept for backward compatibility."""
    summary: str = Field(description="The optimized summery which fits the job description. Must be as concise as possible.")
    skills: List[Skill] = Field(description="List of Skills optimized for the job description. Don't add any skills which I don't have.")
    experience: List[Experience] = Field(description="List of Experience optimized for the job description. Don't add any experience which I don't have.")
    projects: List[Project] = Field(description="List of optimized projects for the job description. Don't add any projects which I don't have or which are not relevant.")


class ATSGapsResponse(BaseModel):
    missing_skills: List[str] = Field(default_factory=list)


class ATSOptimizeRequest(BaseModel):
    job_description: str
    selected_missing_skills: Optional[List[str]] = None


# =============================================================================
# NEW ATS MODELS (V2) - Granular control with IDs
# =============================================================================

class SkillModification(BaseModel):
    """An existing skill with modified bullet points for ATS optimization."""
    skill_id: int = Field(description="ID of the existing skill to modify")
    bullet_points: List[str] = Field(description="New/modified bullet points optimized for the job")


class NewSkill(BaseModel):
    """A new skill category created from user-confirmed additional skills."""
    skill_name: str = Field(description="Name of the new skill category")
    bullet_points: List[str] = Field(description="Bullet points for this new skill")


class ATSResumeDataV2(BaseModel):
    """
    New ATS optimization response with granular control.
    
    Skills are categorized into:
    - unchanged_skill_ids: Skills to include as-is (no modifications)
    - modified_skills: Skills with rewritten bullet points
    - new_skills: New skill categories from user-confirmed additional skills
    
    Projects are only referenced by ID (no modifications allowed).
    Experience is fetched directly from DB - not included in LLM response.
    """
    summary: str = Field(description="Optimized summary tailored for the job description. Be concise.")
    
    # Skills: 3 categories
    unchanged_skill_ids: List[int] = Field(
        default_factory=list,
        description="IDs of existing skills to include as-is without any bullet point changes"
    )
    modified_skills: List[SkillModification] = Field(
        default_factory=list,
        description="Existing skills that need bullet point modifications to better match the job"
    )
    new_skills: List[NewSkill] = Field(
        default_factory=list,
        description="New skill categories created ONLY from user-confirmed additional skills"
    )
    
    # Projects: Only IDs (no modifications allowed)
    selected_project_ids: List[int] = Field(
        default_factory=list,
        description="IDs of projects to include. Projects are included exactly as stored - no modifications."
    )
    
    # Note: Experience is NOT in LLM response - fetched directly from DB


# =============================================================================
# VERSION MANAGEMENT MODELS
# =============================================================================

class SkillVersionResponse(BaseModel):
    """Response model for a skill version."""
    id: int
    skill_id: int
    version_name: Optional[str] = None
    is_base: bool
    job_description_summary: Optional[str] = None
    created_at: Optional[str] = None
    bullet_points: List[str] = Field(default_factory=list)


class SetBaseVersionRequest(BaseModel):
    """Request to set a version as base."""
    version_id: int
