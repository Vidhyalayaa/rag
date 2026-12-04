from dataclasses import dataclass
from typing import Final

from starlette import status

from app.db.models.document import ChunkingStrategy
from app.ingestion.errors import UploadValidationError

DEFAULT_CHUNK_SIZE: Final = 1000
DEFAULT_CHUNK_OVERLAP: Final = 200


@dataclass(frozen=True, slots=True)
class ChunkingOptions:
    strategy: ChunkingStrategy = ChunkingStrategy.FIXED_WINDOW
    chunk_size: int = DEFAULT_CHUNK_SIZE
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP

    def __post_init__(self) -> None:
        if self.chunk_size <= 0:
            raise UploadValidationError(
                "invalid_chunk_options",
                "Chunk size must be a positive number of characters",
                status.HTTP_400_BAD_REQUEST,
            )
        if self.chunk_overlap < 0:
            raise UploadValidationError(
                "invalid_chunk_options",
                "Chunk overlap cannot be negative",
                status.HTTP_400_BAD_REQUEST,
            )
        if self.chunk_overlap >= self.chunk_size:
            raise UploadValidationError(
                "invalid_chunk_options",
                "Chunk overlap must be smaller than the chunk size",
                status.HTTP_400_BAD_REQUEST,
            )
