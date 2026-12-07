"""Tests for bounded upload reads at the API boundary."""

import asyncio
from io import BytesIO

import pytest
from fastapi import UploadFile

from app.core.exceptions import AppError
from app.modules.ingestion.uploads import read_upload_limited


def test_upload_reader_accepts_file_at_configured_limit() -> None:
    upload = UploadFile(file=BytesIO(b"12345"), filename="small.csv")

    assert asyncio.run(read_upload_limited(upload, max_bytes=5)) == b"12345"


def test_upload_reader_stops_after_limit_and_rejects_oversized_file() -> None:
    upload = UploadFile(file=BytesIO(b"123456789"), filename="large.csv")

    with pytest.raises(AppError) as error:
        asyncio.run(read_upload_limited(upload, max_bytes=5))

    assert error.value.status_code == 413
    assert upload.file.tell() == 6
