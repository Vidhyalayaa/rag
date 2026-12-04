import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models.document import ChunkingStrategy, Document, DocumentStatus


@pytest.fixture
def engine():
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


def test_document_round_trip_persists_metadata_and_defaults(engine) -> None:
    with Session(engine) as session:
        document = Document(
            original_filename="handbook.pdf",
            content_type="application/pdf",
            size_bytes=4096,
            chunking_strategy=ChunkingStrategy.FIXED_WINDOW,
        )
        session.add(document)
        session.commit()
        document_id = document.id
        session.expire_all()

        stored = session.get(Document, document_id)

    assert stored is not None
    assert stored.original_filename == "handbook.pdf"
    assert stored.chunking_strategy is ChunkingStrategy.FIXED_WINDOW
    assert stored.status is DocumentStatus.PENDING
    assert stored.chunk_count == 0
    assert stored.created_at is not None
    assert stored.updated_at is not None


def test_document_rejects_nonpositive_file_size(engine) -> None:
    with Session(engine) as session:
        session.add(
            Document(
                original_filename="empty.txt",
                content_type="text/plain",
                size_bytes=0,
                chunking_strategy=ChunkingStrategy.RECURSIVE_STRUCTURE,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
