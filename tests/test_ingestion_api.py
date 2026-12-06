import asyncio
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_embedding_client, get_vector_store
from app.config import Settings
from app.db.base import Base
from app.db.models import Document, DocumentStatus
from app.db.session import build_engine
from app.main import create_app
from app.providers.embeddings import EmbeddingProviderError
from app.providers.vector_store import VectorMatch, VectorStoreError
from tests.fakes import FakeEmbeddingClient, InMemoryVectorStore


class FailingEmbeddingClient:
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingProviderError("secret provider detail")


class FailingVectorStore:
    async def ensure_ready(self) -> None:
        raise VectorStoreError("secret storage detail")

    async def upsert(self, records: list) -> None:
        raise VectorStoreError("secret storage detail")

    async def search(
        self, vector: list[float], limit: int, document_id: UUID | None = None
    ) -> list[VectorMatch]:
        raise VectorStoreError("secret storage detail")


def make_app(
    database_url: str,
    embedding_client: object | None = None,
    vector_store: object | None = None,
) -> FastAPI:
    application = create_app(
        Settings(_env_file=None, environment="test", database_url=database_url)
    )
    embedding = embedding_client if embedding_client is not None else FakeEmbeddingClient()
    store = vector_store if vector_store is not None else InMemoryVectorStore()
    application.dependency_overrides[get_embedding_client] = lambda: embedding
    application.dependency_overrides[get_vector_store] = lambda: store
    return application


def request(
    application: FastAPI,
    method: str,
    path: str,
    **kwargs: object,
) -> httpx.Response:
    async def run() -> httpx.Response:
        async with application.router.lifespan_context(application):
            Base.metadata.create_all(application.state.db_engine)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application),
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **kwargs)

    return asyncio.run(run())


def upload(
    application: FastAPI,
    filename: str,
    content: bytes,
    content_type: str,
    strategy: str = "fixed_window",
) -> httpx.Response:
    return request(
        application,
        "POST",
        "/api/v1/documents",
        files={"file": (filename, content, content_type)},
        data={"chunking_strategy": strategy},
    )


def document_states(database_url: str) -> list[tuple[DocumentStatus, int]]:
    engine = build_engine(database_url)
    try:
        with Session(engine) as session:
            return [
                (document.status, document.chunk_count)
                for document in session.scalars(select(Document)).all()
            ]
    finally:
        engine.dispose()


def test_txt_upload_persists_metadata_chunks_and_vectors(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}"
    store = InMemoryVectorStore()
    application = make_app(database_url, vector_store=store)

    response = upload(
        application, "notes.txt", b"First paragraph.\n\nSecond paragraph.", "text/plain"
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "completed"
    assert body["chunk_count"] >= 1
    assert body["processing_seconds"] >= 0
    assert len(store.records) == body["chunk_count"]

    detail = request(application, "GET", f"/api/v1/documents/{body['document_id']}")
    assert detail.status_code == 200
    assert detail.json()["original_filename"] == "notes.txt"
    assert detail.json()["status"] == "completed"
    assert detail.json()["chunk_count"] == body["chunk_count"]
    assert document_states(database_url) == [(DocumentStatus.COMPLETED, body["chunk_count"])]


def test_unsupported_file_type_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.md", b"# heading", "text/markdown")

    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"


def test_empty_file_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.txt", b"", "text/plain")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_file"


def test_invalid_txt_encoding_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.txt", b"\xff\xfe bad bytes", "text/plain")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_text_encoding"


def test_whitespace_only_txt_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.txt", b"   \n\t  ", "text/plain")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "empty_document_content"


def test_blank_pdf_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buffer = BytesIO()
    writer.write(buffer)

    response = upload(application, "blank.pdf", buffer.getvalue(), "application/pdf")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "no_extractable_text"


def test_malformed_pdf_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "broken.pdf", b"%PDF-1.4 not really a pdf", "application/pdf")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_pdf"


def test_embedding_failure_is_reported_without_persisting(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}"
    application = make_app(database_url, embedding_client=FailingEmbeddingClient())

    response = upload(application, "notes.txt", b"Some text", "text/plain")

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ingestion_failed"
    assert "secret provider detail" not in response.text
    assert document_states(database_url) == []


def test_vector_storage_failure_marks_the_document_failed(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}"
    application = make_app(database_url, vector_store=FailingVectorStore())

    response = upload(application, "notes.txt", b"Some text", "text/plain")

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ingestion_failed"
    assert "secret storage detail" not in response.text
    assert document_states(database_url) == [(DocumentStatus.FAILED, 0)]


def test_unknown_document_returns_stable_not_found(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = request(application, "GET", f"/api/v1/documents/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "http_error", "message": "Document not found"}}


def test_invalid_chunking_strategy_is_rejected(tmp_path: Path) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.txt", b"Some text", "text/plain", strategy="unknown")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize("strategy", ["fixed_window", "recursive_structure"])
def test_both_chunking_strategies_are_selectable(tmp_path: Path, strategy: str) -> None:
    application = make_app(f"sqlite+pysqlite:///{tmp_path / 'ingestion.db'}")

    response = upload(application, "notes.txt", b"Some text. More text.", "text/plain", strategy)

    assert response.status_code == 201
    assert response.json()["status"] == "completed"
