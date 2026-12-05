from dataclasses import dataclass
from typing import Final

from starlette import status

from app.db.models.document import ChunkingStrategy
from app.ingestion.errors import UploadValidationError

DEFAULT_CHUNK_SIZE: Final = 1000
DEFAULT_CHUNK_OVERLAP: Final = 200
RECURSIVE_SEPARATORS: Final = ("\n\n", "\n", ". ", " ")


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


@dataclass(frozen=True, slots=True)
class ChunkResult:
    index: int
    text: str
    start_char: int
    end_char: int

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("Chunk index cannot be negative")
        if not self.text.strip():
            raise ValueError("Chunk text cannot be empty")
        if self.start_char < 0:
            raise ValueError("Chunk start position cannot be negative")
        if self.end_char <= self.start_char:
            raise ValueError("Chunk end position must be greater than its start position")


def chunk_fixed_window(text: str, options: ChunkingOptions) -> list[ChunkResult]:
    if not text.strip():
        return []

    step = options.chunk_size - options.chunk_overlap
    results: list[ChunkResult] = []
    index = 0
    start = 0
    while start < len(text):
        end = min(start + options.chunk_size, len(text))
        segment = text[start:end]
        if segment.strip():
            results.append(
                ChunkResult(index=index, text=segment, start_char=start, end_char=end)
            )
            index += 1
        if end == len(text):
            break
        start += step
    return results


def chunk_text(text: str, options: ChunkingOptions) -> list[ChunkResult]:
    if options.strategy is ChunkingStrategy.RECURSIVE_STRUCTURE:
        return chunk_recursive_structure(text, options)
    return chunk_fixed_window(text, options)


def chunk_recursive_structure(text: str, options: ChunkingOptions) -> list[ChunkResult]:
    if not text.strip():
        return []

    spans = _split_spans(text, 0, len(text), options.chunk_size)
    results: list[ChunkResult] = []
    index = 0
    current_start, current_end = spans[0]
    for _, span_end in spans[1:]:
        if span_end - current_start <= options.chunk_size:
            current_end = span_end
            continue
        results.append(_build_result(text, index, current_start, current_end))
        index += 1
        overlap_start = max(current_start, current_end - options.chunk_overlap)
        current_start = max(overlap_start, span_end - options.chunk_size)
        current_end = span_end
    results.append(_build_result(text, index, current_start, current_end))
    return results


def _build_result(text: str, index: int, start: int, end: int) -> ChunkResult:
    return ChunkResult(index=index, text=text[start:end], start_char=start, end_char=end)


def _split_spans(text: str, start: int, end: int, max_size: int) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    pending = [(start, end)]
    while pending:
        span_start, span_end = pending.pop()
        if span_end - span_start <= max_size:
            if text[span_start:span_end].strip():
                spans.append((span_start, span_end))
            continue
        cut = _find_cut(text, span_start, span_end, max_size)
        pending.append((cut, span_end))
        pending.append((span_start, cut))
    return spans


def _find_cut(text: str, start: int, end: int, max_size: int) -> int:
    window_end = start + max_size
    for separator in RECURSIVE_SEPARATORS:
        position = text.rfind(separator, start, window_end)
        if position > start:
            return position + len(separator)
    return window_end
