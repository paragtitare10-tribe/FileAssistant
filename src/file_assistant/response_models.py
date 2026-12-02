"""Pydantic response models used to validate and display assistant results."""

from pydantic import BaseModel, Field


class ExperienceEntry(BaseModel):
    """Structured work-history entry extracted from a resume."""

    job_title: str | None = None
    company: str | None = None
    duration: str | None = None
    responsibilities: list[str] = Field(default_factory=list)


class EducationEntry(BaseModel):
    """Structured education entry extracted from a resume."""

    degree: str | None = None
    field: str | None = None
    institution: str | None = None
    graduation_year: str | None = None


class ResumeProfile(BaseModel):
    """Structured details extracted from one resume file."""

    name: str | None = Field(
        default=None,
        description="Candidate name as written in the resume, if available.",
    )
    filename: str = Field(description="Name of the source resume file.")
    location: str | None = Field(
        default=None,
        description="Candidate location, if stated in the resume.",
    )
    summary: str = Field(
        default="",
        description="Brief resume-grounded summary of the candidate.",
    )
    skills: list[str] = Field(
        default_factory=list,
        description="Skills explicitly stated in the resume.",
    )
    experience: list[ExperienceEntry] = Field(
        default_factory=list,
        description=(
            "Work history with job_title, company, duration, and "
            "responsibilities."
        ),
    )
    education: list[EducationEntry] = Field(
        default_factory=list,
        description=(
            "Education history with degree, field, institution, "
            "and graduation_year."
        ),
    )


class AssistantResponse(BaseModel):
    """Validated JSON payload returned by the assistant."""

    success: bool = Field(description="Whether the requested task succeeded.")
    resumes: list[ResumeProfile] = Field(
        default_factory=list,
        description="Matching or requested resume profiles; empty if none.",
    )
