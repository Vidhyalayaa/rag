import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import Chunk, ChunkingStrategy, Document


@pytest.fixture
def engine():
    test_engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


def test_chunk_round_trip_tracks_document_vector_and_source_span(engine) -> None:
    with Session(engine) as session:
        document = Document(
            original_filename="handbook.pdf",
            content_type="application/pdf",
            size_bytes=4096,
            chunking_strategy=ChunkingStrategy.FIXED_WINDOW,
        )
        document.chunks.append(
            Chunk(
                vector_id="qdrant-vector-1",
                chunk_index=0,
                source_start_char=0,
                source_end_char=120,
            )
        )
        session.add(document)
        session.commit()

        stored = session.scalars(select(Chunk).where(Chunk.document_id == document.id)).one()

        assert stored.document.original_filename == "handbook.pdf"
        assert stored.vector_id == "qdrant-vector-1"
        assert stored.chunk_index == 0
        assert stored.source_start_char == 0
        assert stored.source_end_char == 120


def test_chunk_rejects_invalid_source_span(engine) -> None:
    with Session(engine) as session:
        document = Document(
            original_filename="handbook.pdf",
            content_type="application/pdf",
            size_bytes=4096,
            chunking_strategy=ChunkingStrategy.FIXED_WINDOW,
        )
        document.chunks.append(
            Chunk(
                vector_id="qdrant-vector-invalid",
                chunk_index=0,
                source_start_char=120,
                source_end_char=100,
            )
        )
        session.add(document)

        with pytest.raises(IntegrityError):
            session.commit()
