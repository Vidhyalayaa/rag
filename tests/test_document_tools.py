import asyncio
from collections.abc import Iterator
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import ChunkingStrategy, Document, DocumentStatus
from app.db.repositories import DocumentRepository
from app.services.document_tools import (
    DocumentToolsError,
    DocumentToolsService,
    MCQResult,
    SummaryResult,
)
from tests.fakes import InMemoryVectorStore, ScriptedLLMClient, make_vector_record


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def add_document(
    session: Session,
    *,
    status: DocumentStatus = DocumentStatus.COMPLETED,
    created_at: datetime | None = None,
) -> Document:
    document = DocumentRepository(session).add(
        Document(
            original_filename="handbook.pdf",
            content_type="application/pdf",
            size_bytes=1024,
            chunking_strategy=ChunkingStrategy.RECURSIVE_STRUCTURE,
            status=status,
            chunk_count=2,
            created_at=created_at or datetime.now(timezone.utc),
        )
    )
    session.commit()
    return document


async def ready_store_with(document_id: UUID, texts: list[str]) -> InMemoryVectorStore:
    store = InMemoryVectorStore()
    await store.ensure_ready()
    await store.upsert(
        [
            make_vector_record(uuid4(), document_id, chunk_index=index, text=text)
            for index, text in enumerate(texts)
        ]
    )
    return store


def test_summarize_uses_the_latest_completed_document(db_session: Session) -> None:
    async def run() -> tuple[Document, Document, SummaryResult, ScriptedLLMClient]:
        older = add_document(
            db_session, created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)
        )
        newer = add_document(
            db_session, created_at=datetime(2026, 1, 2, tzinfo=timezone.utc)
        )
        store = await ready_store_with(newer.id, ["Chunk zero", "Chunk one"])
        llm = ScriptedLLMClient(["A short summary."])
        service = DocumentToolsService(db_session, store, llm, context_max_chars=1000)
        result = await service.summarize()
        return older, newer, result, llm

    _older, newer, result, llm = asyncio.run(run())

    assert result.document_id == newer.id
    assert result.summary == "A short summary."
    prompt = " ".join(message.content for message in llm.calls[0])
    assert prompt.find("Chunk zero") < prompt.find("Chunk one")


def test_generate_mcqs_parses_fenced_json_and_normalizes_answers(
    db_session: Session,
) -> None:
    async def run() -> MCQResult:
        document = add_document(db_session)
        store = await ready_store_with(document.id, ["Prompt injection tricks a model."])
        raw = (
            "```json\n"
            '[{"question": "What is it?", "options": ["alpha", "beta"], "answer": "B"}]\n'
            "```"
        )
        service = DocumentToolsService(
            db_session, store, ScriptedLLMClient([raw]), context_max_chars=1000
        )
        return await service.generate_mcqs(count=1)

    result = asyncio.run(run())

    assert result.mcqs[0].answer == "beta"


def test_generate_mcqs_rejects_malformed_ai_output(db_session: Session) -> None:
    async def run() -> DocumentToolsError:
        document = add_document(db_session)
        store = await ready_store_with(document.id, ["Some text."])
        service = DocumentToolsService(
            db_session, store, ScriptedLLMClient(["not json"]), context_max_chars=1000
        )
        with pytest.raises(DocumentToolsError) as excinfo:
            await service.generate_mcqs(count=1)
        return excinfo.value

    error = asyncio.run(run())

    assert error.code == "generation_failed"


def test_unknown_document_is_rejected(db_session: Session) -> None:
    async def run() -> DocumentToolsError:
        store = InMemoryVectorStore()
        await store.ensure_ready()
        service = DocumentToolsService(
            db_session, store, ScriptedLLMClient([]), context_max_chars=1000
        )
        with pytest.raises(DocumentToolsError) as excinfo:
            await service.summarize(uuid4())
        return excinfo.value

    error = asyncio.run(run())

    assert error.code == "document_not_found"
    assert error.status_code == 404


def test_document_still_processing_is_rejected(db_session: Session) -> None:
    async def run() -> DocumentToolsError:
        document = add_document(db_session, status=DocumentStatus.PROCESSING)
        store = await ready_store_with(document.id, ["Some text."])
        service = DocumentToolsService(
            db_session, store, ScriptedLLMClient([]), context_max_chars=1000
        )
        with pytest.raises(DocumentToolsError) as excinfo:
            await service.summarize(document.id)
        return excinfo.value

    error = asyncio.run(run())

    assert error.code == "document_not_ready"
    assert error.status_code == 409
