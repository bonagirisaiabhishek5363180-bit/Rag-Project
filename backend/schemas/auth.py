from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr = Field(..., description="User's email address")
    password: str = Field(..., min_length=8, description="User's password (min 8 characters)")


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., description="User's email address")
    password: str = Field(..., description="User's password")


class EmailVerificationRequest(BaseModel):
    email: EmailStr = Field(..., description="User's email address")
    code: str = Field(..., pattern=r"^\d{6}$", description="Six-digit email verification code")


class ResendEmailVerificationRequest(BaseModel):
    email: EmailStr = Field(..., description="User's email address")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., description="User's registered email address")


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=1, description="Password reset token")
    new_password: str = Field(..., min_length=8, description="New password (min 8 characters)")


class OAuthSyncRequest(BaseModel):
    email: EmailStr = Field(..., description="OAuth user email address")
    name: Optional[str] = Field(None, description="OAuth display name")
    avatar_url: Optional[str] = Field(None, description="OAuth avatar image URL")
    neon_token: Optional[str] = Field(None, description="Neon Auth session token or JWT for validation")


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    display_name: str
    bio: str
    avatar_url: Optional[str] = None
    avatar_content_type: Optional[str] = None
    avatar_size_bytes: Optional[int] = None


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    email_verified: bool
    profile: Optional[ProfileResponse] = None
