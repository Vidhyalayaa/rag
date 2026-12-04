from dataclasses import dataclass
from pathlib import Path

from starlette import status

from app.ingestion.errors import UploadValidationError
from app.ingestion.policy import SUPPORTED_UPLOAD_CONTENT_TYPES


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    filename: str
    extension: str
    content_type: str
    size_bytes: int


def validate_upload(
    filename: str | None,
    content_type: str | None,
    content: bytes,
    max_bytes: int,
) -> ValidatedUpload:
    if filename is None or not filename.strip():
        raise UploadValidationError(
            "invalid_filename",
            "A filename is required",
            status.HTTP_400_BAD_REQUEST,
        )
    if not content:
        raise UploadValidationError(
            "empty_file",
            "The uploaded file is empty",
            status.HTTP_400_BAD_REQUEST,
        )
    if len(content) > max_bytes:
        raise UploadValidationError(
            "file_too_large",
            f"The uploaded file exceeds the {max_bytes}-byte limit",
            status.HTTP_413_CONTENT_TOO_LARGE,
        )

    extension = Path(filename).suffix.lower()
    expected_content_type = SUPPORTED_UPLOAD_CONTENT_TYPES.get(extension)
    if expected_content_type is None:
        raise UploadValidationError(
            "unsupported_file_type",
            "Only PDF and TXT files are supported",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    normalized_content_type = (
        content_type.partition(";")[0].strip().lower() if content_type else ""
    )
    if normalized_content_type != expected_content_type:
        raise UploadValidationError(
            "content_type_mismatch",
            f"File extension {extension} requires content type {expected_content_type}",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )

    pdf_signature_found = b"%PDF-" in content[:1024]
    if extension == ".pdf" and not pdf_signature_found:
        raise UploadValidationError(
            "invalid_pdf",
            "The file does not contain a valid PDF header",
            status.HTTP_400_BAD_REQUEST,
        )
    if extension == ".txt" and pdf_signature_found:
        raise UploadValidationError(
            "content_type_mismatch",
            "PDF content cannot be uploaded as a TXT file",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    if extension == ".txt":
        try:
            content.decode("utf-8")
        except UnicodeDecodeError:
            raise UploadValidationError(
                "invalid_text_encoding",
                "TXT files must contain valid UTF-8 text",
                status.HTTP_400_BAD_REQUEST,
            ) from None

    return ValidatedUpload(
        filename=filename,
        extension=extension,
        content_type=normalized_content_type,
        size_bytes=len(content),
    )
