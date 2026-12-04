import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from starlette import status

from app.ingestion.errors import UploadValidationError
from app.ingestion.extraction import extract_pdf_text


def build_pdf(page_texts: list[str]) -> bytes:
    writer = PdfWriter()
    for text in page_texts:
        page = writer.add_blank_page(width=200, height=200)
        if text:
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 180 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = stream
            font = DictionaryObject()
            font.update(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                    NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
                }
            )
            fonts = DictionaryObject()
            fonts[NameObject("/F1")] = font
            resources = DictionaryObject()
            resources[NameObject("/Font")] = fonts
            page[NameObject("/Resources")] = resources
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def build_encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt("secret-password")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_extract_pdf_text_reads_single_page() -> None:
    content = build_pdf(["Hello PDF extraction"])

    assert extract_pdf_text(content) == "Hello PDF extraction"


def test_extract_pdf_text_reads_all_pages() -> None:
    content = build_pdf(["First page", "Second page"])

    assert extract_pdf_text(content) == "First page\nSecond page"


@pytest.mark.parametrize(
    "content",
    [
        b"%PDF-1.4\nthis is not a real pdf body at all",
        build_pdf(["Truncated document"])[:40],
    ],
)
def test_extract_pdf_text_rejects_malformed_pdf(content: bytes) -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(content)

    assert error.value.code == "invalid_pdf"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST


def test_extract_pdf_text_rejects_encrypted_pdf() -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(build_encrypted_pdf())

    assert error.value.code == "encrypted_pdf"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST


def test_extract_pdf_text_rejects_pdf_without_text() -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(build_pdf([""]))

    assert error.value.code == "no_extractable_text"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST
