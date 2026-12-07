"""Shared bounded file reads for API upload endpoints."""

from fastapi import UploadFile, status

from app.core.exceptions import AppError


async def read_upload_limited(upload: UploadFile, *, max_bytes: int) -> bytes:
    """Read at most the configured upload limit plus one byte before rejecting."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive.")
    content = await upload.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise AppError(
            code="FILE_TOO_LARGE",
            message="Uploaded file exceeds the configured size limit.",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    return content
