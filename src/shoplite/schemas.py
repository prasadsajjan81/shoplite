import re

from pydantic import BaseModel, Field, field_validator

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class LoginRequest(BaseModel):
    email: str = Field(strict=True)
    password: str = Field(strict=True, min_length=1)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        if not isinstance(value, str) or not EMAIL_PATTERN.match(value.strip().lower()):
            raise ValueError("must be a valid email address")
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def valid_password(cls, value: str) -> str:
        if not isinstance(value, str) or not value:
            raise ValueError("must be a non-empty string")
        return value


class CartItemRequest(BaseModel):
    product_id: int = Field(strict=True, gt=0)
    quantity: int = Field(strict=True, ge=1, le=10)
