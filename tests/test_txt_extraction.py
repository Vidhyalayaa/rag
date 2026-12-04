import pytest
from starlette import status

from app.ingestion.errors import UploadValidationError
from app.ingestion.extraction import extract_txt_text


def test_extract_txt_text_decodes_plain_utf8() -> None:
    content = b"Interview notes\nSecond line"

    assert extract_txt_text(content) == "Interview notes\nSecond line"


def test_extract_txt_text_decodes_multibyte_utf8() -> None:
    content = "café — naïve €".encode()

    assert extract_txt_text(content) == "café — naïve €"


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe invalid bytes",
        b"truncated sequence \xc3",
        b"stray continuation \x80 byte",
    ],
)
def test_extract_txt_text_rejects_invalid_utf8(content: bytes) -> None:
    with pytest.raises(UploadValidationError) as error:
        extract_txt_text(content)

    assert error.value.code == "invalid_text_encoding"
    assert error.value.status_code == status.HTTP_400_BAD_REQUEST
