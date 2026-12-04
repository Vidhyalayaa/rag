import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from starlette import status

from app.ingestion.errors import UploadValidationError
from app.ingestion.extraction import extract_pdf_text, extract_txt_text, normalize_text
from app.ingestion.validation import validate_upload


def build_pdf(page_texts: list[str], metadata: dict[str, str] | None = None) -> bytes:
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
    if metadata:
        writer.add_metadata(metadata)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_validate_upload_accepts_content_at_exact_size_limit() -> None:
    upload = validate_upload("notes.txt", "text/plain", b"12345", 5)

    assert upload.size_bytes == 5


def test_validate_upload_accepts_case_insensitive_content_type() -> None:
    upload = validate_upload("notes.txt", "Text/Plain; Charset=UTF-8", b"text", 100)

    assert upload.content_type == "text/plain"


def test_validate_upload_accepts_pdf_header_after_leading_bytes() -> None:
    upload = validate_upload("odd.pdf", "application/pdf", b"junk%PDF-1.7 body", 100)

    assert upload.extension == ".pdf"


@pytest.mark.parametrize(
    ("filename", "content_type", "content", "limit", "expected_code", "expected_status"),
    [
        ("   ", "text/plain", b"text", 100, "invalid_filename", 400),
        ("empty.pdf", "application/pdf", b"", 100, "empty_file", 400),
        ("README", "text/plain", b"text", 100, "unsupported_file_type", 415),
        ("notes.txt", None, b"text", 100, "content_type_mismatch", 415),
        ("notes.txt", "text/plain", b"%PDF-1.7\nbody", 100, "content_type_mismatch", 415),
    ],
)
def test_validate_upload_rejects_edge_case_files(
    filename: str,
    content_type: str | None,
    content: bytes,
    limit: int,
    expected_code: str,
    expected_status: int,
) -> None:
    with pytest.raises(UploadValidationError) as error:
        validate_upload(filename, content_type, content, limit)

    assert error.value.code == expected_code
    assert error.value.status_code == expected_status


def test_extract_txt_text_returns_empty_string_for_empty_content() -> None:
    assert extract_txt_text(b"") == ""


def test_extract_txt_text_preserves_whitespace_only_content() -> None:
    assert extract_txt_text(b"  \n\t ") == "  \n\t "


def test_extract_pdf_text_rejects_empty_content() -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(b"")

    assert error.value.code == "invalid_pdf"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST


def test_extract_pdf_text_rejects_pdf_with_metadata_but_no_text() -> None:
    content = build_pdf([""], {"/Title": "Annual Report", "/Author": "Finance"})

    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(content)

    assert error.value.code == "no_extractable_text"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST


def test_extract_pdf_text_rejects_whitespace_only_text() -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_pdf_text(build_pdf(["   "]))

    assert error.value.code == "no_extractable_text"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST


def test_extract_pdf_text_keeps_text_when_other_pages_are_blank() -> None:
    assert extract_pdf_text(build_pdf(["First page", ""])) == "First page\n"


def test_txt_pipeline_yields_normalized_text() -> None:
    content = b"First line\r\nSecond   line\r\n\r\n\r\nNew paragraph"
    upload = validate_upload("notes.txt", "text/plain", content, 1024)

    result = normalize_text(extract_txt_text(content))

    assert upload.extension == ".txt"
    assert result == "First line\nSecond line\n\nNew paragraph"


def test_pdf_pipeline_yields_normalized_text() -> None:
    content = build_pdf(["Hello   PDF"])
    upload = validate_upload("report.pdf", "application/pdf", content, 100_000)

    result = normalize_text(extract_pdf_text(content))

    assert upload.extension == ".pdf"
    assert result == "Hello PDF"


def test_whitespace_only_txt_normalizes_to_empty() -> None:
    assert normalize_text(extract_txt_text(b"  \n\t ")) == ""
