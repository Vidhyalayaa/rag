from uuid import UUID, uuid4

from sqlalchemy.orm import Session
from starlette import status

from app.db.models.chunk import Chunk
from app.db.models.document import ChunkingStrategy, Document, DocumentStatus
from app.db.repositories.chunk import ChunkRepository
from app.db.repositories.document import DocumentRepository
from app.ingestion.chunking import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    ChunkingOptions,
    chunk_text,
)
from app.ingestion.errors import UploadValidationError
from app.ingestion.extraction import (
    extract_pdf_text,
    extract_txt_text,
    normalize_text,
)
from app.ingestion.validation import validate_upload
from app.providers.embeddings import EmbeddingClient, EmbeddingProviderError
from app.providers.vector_store import VectorRecord, VectorStore, VectorStoreError


class IngestionError(RuntimeError):
    pass


class IngestionService:
    def __init__(
        self,
        session: Session,
        embedding_client: EmbeddingClient,
        vector_store: VectorStore,
        max_upload_bytes: int,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    ) -> None:
        self._session = session
        self._embedding_client = embedding_client
        self._vector_store = vector_store
        self._max_upload_bytes = max_upload_bytes
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    async def ingest(
        self,
        filename: str | None,
        content_type: str | None,
        content: bytes,
        strategy: ChunkingStrategy,
    ) -> Document:
        upload = validate_upload(filename, content_type, content, self._max_upload_bytes)
        text = normalize_text(self._extract_text(upload.extension, content))
        chunks = chunk_text(
            text,
            ChunkingOptions(
                strategy=strategy,
                chunk_size=self._chunk_size,
                chunk_overlap=self._chunk_overlap,
            ),
        )
        if not chunks:
            raise UploadValidationError(
                "empty_document_content",
                "The document contains no chunkable text",
                status.HTTP_400_BAD_REQUEST,
            )

        try:
            vectors = await self._embedding_client.embed_texts([chunk.text for chunk in chunks])
        except EmbeddingProviderError as exc:
            raise IngestionError("Embedding generation failed") from exc

        document = Document(
            original_filename=upload.filename,
            content_type=upload.content_type,
            size_bytes=upload.size_bytes,
            chunking_strategy=strategy,
            status=DocumentStatus.PROCESSING,
        )
        DocumentRepository(self._session).add(document)

        chunk_rows: list[Chunk] = []
        for chunk in chunks:
            chunk_rows.append(
                Chunk(
                    document_id=document.id,
                    vector_id=str(uuid4()),
                    chunk_index=chunk.index,
                    source_start_char=chunk.start_char,
                    source_end_char=chunk.end_char,
                )
            )
        ChunkRepository(self._session).add_many(chunk_rows)
        self._session.commit()

        records = [
            VectorRecord(
                id=row.vector_id,
                vector=vector,
                document_id=document.id,
                chunk_id=row.id,
                chunk_index=chunk.index,
                source_start_char=chunk.start_char,
                source_end_char=chunk.end_char,
                text=chunk.text,
            )
            for chunk, row, vector in zip(chunks, chunk_rows, vectors, strict=True)
        ]
        try:
            await self._vector_store.ensure_ready()
            await self._vector_store.upsert(records)
        except VectorStoreError as exc:
            self._mark_failed(document.id)
            raise IngestionError("Vector storage failed") from exc

        document.status = DocumentStatus.COMPLETED
        document.chunk_count = len(chunk_rows)
        self._session.commit()
        return document

    def _extract_text(self, extension: str, content: bytes) -> str:
        if extension == ".pdf":
            return extract_pdf_text(content)
        return extract_txt_text(content)

    def _mark_failed(self, document_id: UUID) -> None:
        self._session.rollback()
        document = self._session.get(Document, document_id)
        if document is not None:
            document.status = DocumentStatus.FAILED
            self._session.commit()
