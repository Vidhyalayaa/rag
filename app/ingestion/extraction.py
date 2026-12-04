import io
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from starlette import status

from app.ingestion.errors import UploadValidationError


def extract_txt_text(content: bytes) -> str:
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        raise UploadValidationError(
            "invalid_text_encoding",
            "TXT files must contain valid UTF-8 text",
            status.HTTP_400_BAD_REQUEST,
        ) from None


def extract_pdf_text(content: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise UploadValidationError(
                "encrypted_pdf",
                "Encrypted PDF files are not supported",
                status.HTTP_400_BAD_REQUEST,
            )
        text = "\n".join(page.extract_text() for page in reader.pages)
    except PdfReadError:
        raise UploadValidationError(
            "invalid_pdf",
            "The PDF file is malformed and could not be read",
            status.HTTP_400_BAD_REQUEST,
        ) from None
    if not text.strip():
        raise UploadValidationError(
            "no_extractable_text",
            "The PDF file contains no extractable text",
            status.HTTP_400_BAD_REQUEST,
        )
    return text


def normalize_text(text: str) -> str:
    unified = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).rstrip() for line in unified.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
