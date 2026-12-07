"""Shared Pydantic response schemas."""

from typing import Any

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    field: str
    issue: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class VersionMetaResponse(BaseModel):
    name: str
    version: str
    phase: str
    environment: str
    api_prefix: str
    pilot_scope: dict[str, Any]
