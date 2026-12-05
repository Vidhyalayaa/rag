import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session
from starlette import status

from app.api.dependencies import get_ingestion_service
from app.db.models.document import ChunkingStrategy
from app.db.repositories.document import DocumentRepository
from app.db.session import get_db
from app.schemas.documents import DocumentResponse, DocumentUploadResponse
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: Annotated[UploadFile, File()],
    chunking_strategy: Annotated[ChunkingStrategy, Form()],
    service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> DocumentUploadResponse:
    content = await file.read()
    started = time.perf_counter()
    document = await service.ingest(
        filename=file.filename,
        content_type=file.content_type,
        content=content,
        strategy=chunking_strategy,
    )
    return DocumentUploadResponse(
        document_id=document.id,
        status=document.status,
        chunk_count=document.chunk_count,
        processing_seconds=round(time.perf_counter() - started, 2),
    )


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: UUID,
    session: Annotated[Session, Depends(get_db)],
) -> DocumentResponse:
    document = DocumentRepository(session).get_by_id(document_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return DocumentResponse.model_validate(document)
