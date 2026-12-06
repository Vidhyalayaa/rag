import json
import re
from dataclasses import dataclass
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.db.models.document import Document, DocumentStatus
from app.db.repositories.document import DocumentRepository
from app.providers.llm import ChatMessage, LLMClient
from app.providers.vector_store import VectorMatch, VectorStore
from app.schemas.public import MCQItem

SUMMARY_SYSTEM_PROMPT = (
    "You are a document summarization assistant. Summarize ONLY the supplied "
    "document text. Do not add outside knowledge. Cover the main topic, the key "
    "points, and any conclusions. Use a short paragraph followed by concise bullet "
    "points when that improves readability."
)
MCQ_SYSTEM_PROMPT = (
    "You are an exam question generator. Write multiple-choice questions using ONLY "
    "the supplied document text. Return ONLY a JSON array and no prose. Each item "
    'must be {"question": string, "options": [four distinct strings], '
    '"answer": the exact text of the correct option}.'
)


class DocumentToolsError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class SummaryResult:
    summary: str
    document_id: UUID


@dataclass(frozen=True, slots=True)
class MCQResult:
    mcqs: list[MCQItem]
    document_id: UUID


class DocumentToolsService:
    def __init__(
        self,
        session: Session,
        vector_store: VectorStore,
        llm: LLMClient,
        context_max_chars: int,
    ) -> None:
        if context_max_chars <= 0:
            raise ValueError("The context size must be positive")
        self._session = session
        self._vector_store = vector_store
        self._llm = llm
        self._context_max_chars = context_max_chars

    async def summarize(self, document_id: UUID | None = None) -> SummaryResult:
        document, text = await self._document_text(document_id)
        messages = [
            ChatMessage(role="system", content=SUMMARY_SYSTEM_PROMPT),
            ChatMessage(role="user", content=f"Document text:\n{text}"),
        ]
        summary = (await self._llm.complete(messages)).strip()
        if not summary:
            raise DocumentToolsError("generation_failed", "The AI returned an empty summary")
        return SummaryResult(summary=summary, document_id=document.id)

    async def generate_mcqs(
        self,
        count: int = 5,
        document_id: UUID | None = None,
    ) -> MCQResult:
        if count <= 0:
            raise ValueError("The question count must be positive")
        document, text = await self._document_text(document_id)
        messages = [
            ChatMessage(role="system", content=MCQ_SYSTEM_PROMPT),
            ChatMessage(
                role="user",
                content=f"Create exactly {count} questions.\n\nDocument text:\n{text}",
            ),
        ]
        raw = await self._llm.complete(messages)
        return MCQResult(mcqs=self._parse_mcqs(raw), document_id=document.id)

    async def _document_text(self, document_id: UUID | None) -> tuple[Document, str]:
        repository = DocumentRepository(self._session)
        if document_id is None:
            document = repository.get_latest_completed()
            if document is None:
                raise DocumentToolsError(
                    "document_not_found",
                    "No processed document is available",
                    status_code=404,
                )
        else:
            document = repository.get_by_id(document_id)
            if document is None:
                raise DocumentToolsError(
                    "document_not_found", "Document not found", status_code=404
                )
        if document.status is not DocumentStatus.COMPLETED:
            raise DocumentToolsError(
                "document_not_ready",
                "The document is still processing",
                status_code=409,
            )
        matches = await self._vector_store.list_by_document(document.id)
        if not matches:
            raise DocumentToolsError(
                "document_empty",
                "The document contains no indexed text",
                status_code=400,
            )
        return document, self._join_chunks(matches)

    def _join_chunks(self, matches: list[VectorMatch]) -> str:
        entries: list[str] = []
        used = 0
        for match in sorted(matches, key=lambda item: item.chunk_index):
            remaining = self._context_max_chars - used
            if remaining <= 0:
                break
            text = match.text[:remaining]
            entries.append(text)
            used += len(text) + 2
        return "\n\n".join(entries)

    def _parse_mcqs(self, raw: str) -> list[MCQItem]:
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        start = cleaned.find("[")
        end = cleaned.rfind("]")
        if start == -1 or end < start:
            raise DocumentToolsError("generation_failed", "The AI returned no MCQ list")
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise DocumentToolsError(
                "generation_failed", "The AI returned invalid MCQ JSON"
            ) from exc
        if not isinstance(data, list) or not data:
            raise DocumentToolsError("generation_failed", "The AI returned no MCQs")
        try:
            items = [MCQItem.model_validate(item) for item in data]
        except ValidationError as exc:
            raise DocumentToolsError(
                "generation_failed", "The AI returned malformed MCQs"
            ) from exc
        return [self._normalize_answer(item) for item in items]

    def _normalize_answer(self, item: MCQItem) -> MCQItem:
        answer = item.answer.strip()
        if answer in item.options:
            return item
        letter = re.match(r"^([A-Za-z])(?:[).:\s]|$)", answer)
        if letter is not None:
            index = ord(letter.group(1).upper()) - ord("A")
            if 0 <= index < len(item.options):
                return item.model_copy(update={"answer": item.options[index]})
        return item
