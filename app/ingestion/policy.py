from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

SUPPORTED_UPLOAD_CONTENT_TYPES: Final[Mapping[str, str]] = MappingProxyType(
    {
        ".pdf": "application/pdf",
        ".txt": "text/plain",
    }
)
