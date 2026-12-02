from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import Role


class TokenVerifyIn(BaseModel):
    token: str = Field(min_length=20, description="Access token JWT emitido por Supabase Auth")


class SignUpIn(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    role: Literal["customer", "owner"] = "customer"
    document: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=30)
    business_name: str | None = Field(default=None, max_length=150)


class SignUpOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int | None = None
    user_id: uuid.UUID
    email: str | None = None
    role: str | None = None
    full_name: str | None = None


class TokenClaimsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    email: str | None = None
    token_role: str | None = Field(default=None, description="Claim 'role' del JWT (no autoritativo)")
    expires_at: datetime | None = None
    audience: str | None = None


class CurrentUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    merchant_id: uuid.UUID | None = None
    full_name: str
    email: str | None = None
    document: str | None = None
    phone: str | None = None
    role: Role
    assigned_gate: str | None
    is_active: bool


class PinHashIn(BaseModel):
    pin: str = Field(min_length=4, max_length=8, pattern=r"^\d+$")


class PinHashOut(BaseModel):
    pin_hash: str
    algorithm: str = "pbkdf2_sha256"


class MessageOut(BaseModel):
    message: str
