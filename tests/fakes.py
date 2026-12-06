from uuid import UUID

from app.providers.embeddings import EmbeddingClient
from app.providers.llm import ChatMessage
from app.providers.vector_store import VectorMatch, VectorRecord, VectorStore


class FakeLLMClient:
    def __init__(self, answer: str = "fake answer") -> None:
        self.answer = answer
        self.calls: list[list[ChatMessage]] = []

    async def complete(self, messages: list[ChatMessage]) -> str:
        self.calls.append(messages)
        return self.answer


class ScriptedLLMClient:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.calls: list[list[ChatMessage]] = []

    async def complete(self, messages: list[ChatMessage]) -> str:
        self.calls.append(messages)
        if not self.responses:
            raise AssertionError("No scripted LLM response remains")
        return self.responses.pop(0)


class FakeEmbeddingClient:
    def __init__(self, dimensions: int = 4) -> None:
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(texts)
        return [
            [float(len(text) + index) for index in range(self.dimensions)] for text in texts
        ]


class InMemoryVectorStore:
    def __init__(self) -> None:
        self.ready = False
        self.records: dict[str, VectorRecord] = {}

    async def ensure_ready(self) -> None:
        self.ready = True

    async def upsert(self, records: list[VectorRecord]) -> None:
        if not self.ready:
            raise RuntimeError("Vector store is not ready")
        for record in records:
            self.records[record.id] = record

    async def search(
        self,
        vector: list[float],
        limit: int,
        document_id: UUID | None = None,
    ) -> list[VectorMatch]:
        if not self.ready:
            raise RuntimeError("Vector store is not ready")

        def score(record: VectorRecord) -> float:
            return sum(left * right for left, right in zip(vector, record.vector, strict=False))

        records = [
            record
            for record in self.records.values()
            if document_id is None or record.document_id == document_id
        ]
        ranked = sorted(records, key=score, reverse=True)[:limit]
        return [self._match(record, score(record)) for record in ranked]

    async def list_by_document(self, document_id: UUID) -> list[VectorMatch]:
        if not self.ready:
            raise RuntimeError("Vector store is not ready")
        records = sorted(
            (
                record
                for record in self.records.values()
                if record.document_id == document_id
            ),
            key=lambda record: record.chunk_index,
        )
        return [self._match(record, 0.0) for record in records]

    def _match(self, record: VectorRecord, score: float) -> VectorMatch:
        return VectorMatch(
            id=record.id,
            score=score,
            document_id=record.document_id,
            chunk_id=record.chunk_id,
            chunk_index=record.chunk_index,
            source_start_char=record.source_start_char,
            source_end_char=record.source_end_char,
            text=record.text,
        )


def make_vector_record(
    chunk_id: UUID,
    document_id: UUID,
    chunk_index: int = 0,
    text: str = "chunk text",
    vector: list[float] | None = None,
) -> VectorRecord:
    return VectorRecord(
        id=str(chunk_id),
        vector=vector if vector is not None else [1.0, 0.0, 0.0, 0.0],
        document_id=document_id,
        chunk_id=chunk_id,
        chunk_index=chunk_index,
        source_start_char=chunk_index * 10,
        source_end_char=chunk_index * 10 + len(text),
        text=text,
    )


def implements_embedding_protocol(client: EmbeddingClient) -> EmbeddingClient:
    return client


def implements_vector_store_protocol(store: VectorStore) -> VectorStore:
    return store
