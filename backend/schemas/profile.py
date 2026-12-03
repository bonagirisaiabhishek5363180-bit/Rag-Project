from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


class DeleteProfileRequest(BaseModel):
    confirmation: Literal["DELETE"]


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=100, description="User's display name")
    bio: Optional[str] = Field(default=None, max_length=1000, description="User's biography")

    @field_validator("display_name", mode="before")
    def clean_name(cls, v):
        if isinstance(v, str):
            return v.strip()
        return v

    @field_validator("bio", mode="before")
    def clean_bio(cls, v):
        if isinstance(v, str):
            return v.strip()
        return v
