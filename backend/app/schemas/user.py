"""Pydantic v2 schemas for User, authentication payloads, and RefreshToken metadata."""

import uuid
from datetime import datetime

from pydantic import ConfigDict, Field

from app.schemas.common import CamelSchema, NonNegativeMoney, UserRole, ValidatedEmail, to_camel


class UserCreate(CamelSchema):
    """Registration payload (forbids role/privilege fields; password never echoed)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    email: ValidatedEmail
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    plan_label: str = Field(default="Personal Intelligence Plan", min_length=1, max_length=120)


class UserUpdate(CamelSchema):
    """Authenticated profile update payload (role/status cannot be modified)."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        alias_generator=to_camel,
        str_strip_whitespace=True,
        extra="forbid",
    )

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    plan_label: str | None = Field(default=None, min_length=1, max_length=120)


class LoginRequest(CamelSchema):
    """Email and password login payload."""

    email: ValidatedEmail
    password: str = Field(min_length=1, max_length=128)


class RefreshTokenRequest(CamelSchema):
    """Refresh token rotation payload."""

    refresh_token: str = Field(min_length=16, max_length=512)


class LogoutRequest(CamelSchema):
    """Logout payload identifying the refresh session to revoke."""

    refresh_token: str = Field(min_length=16, max_length=512)


class ChangePasswordRequest(CamelSchema):
    """Authenticated password change payload."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserRead(CamelSchema):
    """Safe user representation excluding sensitive password hashes."""

    id: uuid.UUID
    email: ValidatedEmail
    full_name: str
    plan_label: str
    role: UserRole
    credit_score: int
    is_active: bool
    is_demo: bool
    created_at: datetime


class TokenPairResponse(CamelSchema):
    """JWT access token and opaque refresh token response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class AuthResponse(CamelSchema):
    """Authentication response pairing user metadata with issued tokens."""

    user: UserRead
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class MessageResponse(CamelSchema):
    """Standard status message response."""

    message: str


class UserFinancialProfileResponse(CamelSchema):
    """Dashboard financial profile summary matching frontend UserFinancialProfile."""

    name: str
    college_or_work: str
    total_balance: NonNegativeMoney
    monthly_income: NonNegativeMoney
    monthly_expenses: NonNegativeMoney
    monthly_savings: NonNegativeMoney
    savings_rate: int = Field(ge=0, le=100)
    credit_score: int = Field(ge=300, le=900)
    safety_net_days: int = Field(ge=0)


class RefreshTokenRead(CamelSchema):
    """Safe refresh token metadata excluding token_hash."""

    id: uuid.UUID
    user_id: uuid.UUID
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
