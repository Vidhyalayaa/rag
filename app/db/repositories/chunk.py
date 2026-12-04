from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.chunk import Chunk


class ChunkRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, chunks: Sequence[Chunk]) -> list[Chunk]:
        chunk_list = list(chunks)
        if chunk_list:
            self._session.add_all(chunk_list)
            self._session.flush()
        return chunk_list

    def get_by_document_id(self, document_id: UUID) -> list[Chunk]:
        statement = (
            select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.chunk_index)
        )
        return list(self._session.scalars(statement).all())
