from uuid import UUID

from sqlalchemy.orm import Session

from app.db.models.document import Document


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, document: Document) -> Document:
        self._session.add(document)
        self._session.flush()
        return document

    def get_by_id(self, document_id: UUID) -> Document | None:
        return self._session.get(Document, document_id)
