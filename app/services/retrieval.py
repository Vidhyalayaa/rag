from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, Field

from app.providers.embeddings import EmbeddingClient
from app.providers.vector_store import VectorMatch, VectorStore

SOURCE_HEADER_TEMPLATE = (
    "[Source {position}: document {document_id}, chunk {chunk_index}, chars {start}-{end}]"
)


class RetrievalResult(BaseModel):
    document_id: UUID
    chunk_id: UUID
    chunk_index: int = Field(ge=0)
    score: float
    text: str = Field(min_length=1)
    source_start_char: int = Field(ge=0)
    source_end_char: int = Field(gt=0)


@dataclass(frozen=True, slots=True)
class ComposedContext:
    text: str
    sources: list[RetrievalResult]
    truncated: bool


class RetrievalService:
    def __init__(
        self,
        embedding_client: EmbeddingClient,
        vector_store: VectorStore,
        default_limit: int,
        max_limit: int,
        context_max_chars: int,
    ) -> None:
        if default_limit <= 0 or max_limit <= 0:
            raise ValueError("Retrieval limits must be positive")
        if default_limit > max_limit:
            raise ValueError("The default retrieval limit cannot exceed the maximum limit")
        if context_max_chars <= 0:
            raise ValueError("The context size must be positive")

        self._embedding_client = embedding_client
        self._vector_store = vector_store
        self._default_limit = default_limit
        self._max_limit = max_limit
        self._context_max_chars = context_max_chars

    async def retrieve(
        self,
        query: str,
        limit: int | None = None,
        document_id: UUID | None = None,
    ) -> list[RetrievalResult]:
        if not query.strip():
            raise ValueError("The retrieval query cannot be empty")
        if limit is not None and limit <= 0:
            raise ValueError("The retrieval limit must be positive")

        effective_limit = min(limit if limit is not None else self._default_limit, self._max_limit)
        vectors = await self._embedding_client.embed_texts([query])
        matches = await self._vector_store.search(
            vectors[0], effective_limit, document_id=document_id
        )
        return [self._to_result(match) for match in matches]

    def compose_context(self, results: list[RetrievalResult]) -> ComposedContext:
        entries: list[str] = []
        sources: list[RetrievalResult] = []
        used_chars = 0
        truncated = False
        for position, result in enumerate(results, start=1):
            header = SOURCE_HEADER_TEMPLATE.format(
                position=position,
                document_id=result.document_id,
                chunk_index=result.chunk_index,
                start=result.source_start_char,
                end=result.source_end_char,
            )
            entry = f"{header}\n{result.text}"
            remaining = self._context_max_chars - used_chars
            if len(entry) > remaining:
                if not entries and remaining > len(header) + 1:
                    entries.append(entry[:remaining])
                    sources.append(result)
                truncated = True
                break
            entries.append(entry)
            sources.append(result)
            used_chars += len(entry) + 2
        return ComposedContext(text="\n\n".join(entries), sources=sources, truncated=truncated)

    def _to_result(self, match: VectorMatch) -> RetrievalResult:
        return RetrievalResult(
            document_id=match.document_id,
            chunk_id=match.chunk_id,
            chunk_index=match.chunk_index,
            score=match.score,
            text=match.text,
            source_start_char=match.source_start_char,
            source_end_char=match.source_end_char,
        )
