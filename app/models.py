"""
models.py
---------
Pydantic models used across the application for request/response validation
and internal data transfer between modules.
"""

from datetime import date
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class PassportData(BaseModel):
    """
    Structured representation of the data extracted from a passport.
    This model is used both internally (after parsing) and as part of the
    final API response.
    """

    name: str = Field(..., description="Given name(s) of the passport holder")
    surname: str = Field(..., description="Surname / family name of the passport holder")
    passport_number: str = Field(..., description="Passport document number")
    nationality: str = Field(..., description="3-letter nationality / country code")
    date_of_birth: date = Field(..., description="Date of birth")
    gender: str = Field(..., description="Gender as printed on the passport (M/F/X)")
    issue_date: Optional[date] = Field(None, description="Date the passport was issued")
    expiry_date: date = Field(..., description="Date the passport expires")
    photo_path: Optional[str] = Field(None, description="Path to extracted passport photo")

    @field_validator("gender")
    @classmethod
    def normalize_gender(cls, v: str) -> str:
        v = v.strip().upper()
        if v not in ("M", "F", "X"):
            # Some MRZ fields use '<' for unspecified; normalize to X
            return "X"
        return v


class MRZData(BaseModel):
    """Raw fields decoded directly from the Machine Readable Zone."""

    surname: str
    names: str
    document_number: str
    nationality: str
    date_of_birth: str  # raw YYMMDD as found in MRZ
    sex: str
    expiry_date: str    # raw YYMMDD
    valid_score: int = Field(..., description="PassportEye/parser confidence score (0-100)")
    raw_text: str = Field(..., description="Raw MRZ text lines")


class ValidationIssue(BaseModel):
    """A single validation error/warning raised during the pipeline."""
    field: str
    message: str


class UploadResponse(BaseModel):
    """Final response returned by the /upload-passport endpoint."""

    success: bool
    message: str
    data: Optional[PassportData] = None
    pdf_path: Optional[str] = None
    issues: list[ValidationIssue] = []
