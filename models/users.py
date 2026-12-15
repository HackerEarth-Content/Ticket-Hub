from datetime import datetime
from typing import Optional

from fastapi_users import schemas
from pydantic import field_validator


class UserRead(schemas.BaseUser[str]):
    name: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class UserUpdate(schemas.BaseUserUpdate):
    """Self-service profile edits: the name only. Access roles are keyed on the email, so letting a user change their
    own email (the default) would let anyone take over another person's role."""

    name: Optional[str] = None

    @field_validator("email", "password")
    @classmethod
    def _not_editable(cls, v):
        if v is not None:
            raise ValueError("can't be changed here")
        return v
