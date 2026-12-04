from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Chunk, ChunkingStrategy, Document
from app.db.repositories import ChunkRepository, DocumentRepository


@pytest.fixture
def db_session() -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_document_repository_adds_and_retrieves_document(db_session: Session) -> None:
    repository = DocumentRepository(db_session)
    document = repository.add(
        Document(
            original_filename="handbook.pdf",
            content_type="application/pdf",
            size_bytes=4096,
            chunking_strategy=ChunkingStrategy.FIXED_WINDOW,
        )
    )
    document_id = document.id
    db_session.commit()
    db_session.expire_all()

    stored = repository.get_by_id(document_id)

    assert stored is not None
    assert stored.id == document_id
    assert stored.original_filename == "handbook.pdf"
    assert stored.content_type == "application/pdf"


def test_chunk_repository_adds_and_returns_chunks_in_order(
    db_session: Session,
) -> None:
    document = DocumentRepository(db_session).add(
        Document(
            original_filename="handbook.txt",
            content_type="text/plain",
            size_bytes=2048,
            chunking_strategy=ChunkingStrategy.RECURSIVE_STRUCTURE,
        )
    )
    document_id = document.id
    repository = ChunkRepository(db_session)
    repository.add_many(
        [
            Chunk(
                document_id=document_id,
                vector_id="vector-second",
                chunk_index=1,
                source_start_char=100,
                source_end_char=200,
            ),
            Chunk(
                document_id=document_id,
                vector_id="vector-first",
                chunk_index=0,
                source_start_char=0,
                source_end_char=100,
            ),
        ]
    )
    db_session.commit()
    db_session.expire_all()

    stored = repository.get_by_document_id(document_id)

    assert [chunk.chunk_index for chunk in stored] == [0, 1]
    assert [chunk.vector_id for chunk in stored] == ["vector-first", "vector-second"]


@pytest.mark.parametrize(
    ("duplicate_index", "duplicate_vector_id"),
    [(0, "vector-second"), (1, "vector-first")],
)
def test_chunk_repository_rejects_duplicate_identity(
    db_session: Session,
    duplicate_index: int,
    duplicate_vector_id: str,
) -> None:
    document = DocumentRepository(db_session).add(
        Document(
            original_filename="handbook.txt",
            content_type="text/plain",
            size_bytes=2048,
            chunking_strategy=ChunkingStrategy.FIXED_WINDOW,
        )
    )
    repository = ChunkRepository(db_session)
    repository.add_many(
        [
            Chunk(
                document_id=document.id,
                vector_id="vector-first",
                chunk_index=0,
            )
        ]
    )

    with pytest.raises(IntegrityError):
        repository.add_many(
            [
                Chunk(
                    document_id=document.id,
                    vector_id=duplicate_vector_id,
                    chunk_index=duplicate_index,
                )
            ]
        )

    db_session.rollback()


def test_document_repository_returns_none_for_unknown_id(db_session: Session) -> None:
    stored = DocumentRepository(db_session).get_by_id(uuid4())

    assert stored is None
