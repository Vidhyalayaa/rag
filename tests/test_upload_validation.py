import pytest
from starlette import status

from app.ingestion.errors import UploadValidationError
from app.ingestion.validation import ValidatedUpload, validate_upload


def test_validate_upload_accepts_pdf_and_txt() -> None:
    pdf = validate_upload("handbook.PDF", "application/pdf", b"%PDF-1.7 sample", 100)
    text = validate_upload(
        "notes.txt",
        "text/plain; charset=utf-8",
        b"UTF-8 text",
        100,
    )

    assert pdf == ValidatedUpload("handbook.PDF", ".pdf", "application/pdf", 15)
    assert text == ValidatedUpload("notes.txt", ".txt", "text/plain", 10)


@pytest.mark.parametrize(
    ("filename", "content_type", "content", "limit", "expected_code", "expected_status"),
    [
        ("report.docx", "application/octet-stream", b"data", 100, "unsupported_file_type", 415),
        ("empty.txt", "text/plain", b"", 100, "empty_file", 400),
        ("large.txt", "text/plain", b"12345", 4, "file_too_large", 413),
        ("notes.txt", "application/pdf", b"text", 100, "content_type_mismatch", 415),
        ("broken.pdf", "application/pdf", b"not a PDF", 100, "invalid_pdf", 400),
        ("binary.txt", "text/plain", b"\xff", 100, "invalid_text_encoding", 400),
    ],
)
def test_validate_upload_rejects_invalid_files(
    filename: str,
    content_type: str,
    content: bytes,
    limit: int,
    expected_code: str,
    expected_status: int,
) -> None:
    with pytest.raises(UploadValidationError) as error:
        validate_upload(filename, content_type, content, limit)

    assert error.value.code == expected_code
    assert error.value.status_code == expected_status


def test_validate_upload_requires_filename() -> None:
    with pytest.raises(UploadValidationError) as error:
        validate_upload(None, "text/plain", b"body", 100)

    assert error.value.code == "invalid_filename"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST
