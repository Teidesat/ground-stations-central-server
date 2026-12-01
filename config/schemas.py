# config/schemas.py
"""Pydantic/Ninja schemas for common API responses."""

from ninja import Schema
from typing import Any, Dict

class UserSchema(Schema):
    """User information response schema."""

    username: str
    email: str = ''
    first_name: str = ''
    last_name: str = ''


class UserError(Schema):
    """User error response schema."""

    message: str


class MsgSchema(Schema):
    """Generic message response schema."""

    content: str


class ErrorDetailSchema(Schema):
    """Error response with a single detail message (e.g. 401 Unauthorized)."""

    detail: str


class HealthSchema(Schema):
    """Health check response."""

    status: str
    buffer_size: int


class ApiRootSchema(Schema):
    """API root response with metadata and main endpoint URLs."""

    name: str
    version: str
    endpoints: Dict[str, str]