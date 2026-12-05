from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.db.models.document import ChunkingStrategy, DocumentStatus


class DocumentUploadResponse(BaseModel):
    document_id: UUID
    status: DocumentStatus
    chunk_count: int
    processing_seconds: float


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    content_type: str
    size_bytes: int
    chunking_strategy: ChunkingStrategy
    status: DocumentStatus
    chunk_count: int
    created_at: datetime
    updated_at: datetime
