from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from app.providers.llm import ChatMessage, LLMClient
from app.schemas.booking import BookingInfo
from app.services.booking import BookingFlow
from app.services.memory import ConversationMemory, ConversationMessage
from app.services.retrieval import RetrievalResult, RetrievalService

DEVELOPER_PROFILE = (
    "Pradip Bhatt is the developer of this application - a Full Stack Developer and "
    "AI Researcher based in Kathmandu, Nepal. "
    "Website: https://pradipbhatt.com.np. "
    "GitHub: https://github.com/pradipbhatt. "
    "LinkedIn: https://www.linkedin.com/in/pradipbhatt2126/. "
    "Instagram: https://www.instagram.com/pradipbhatt/. "
    "Facebook: https://www.facebook.com/pradipbhatt21/. "
    "Email: bhattsammar04@gmail.com."
)

SYSTEM_PROMPT = (
    "You are the PalmMind assistant, a document question-answering assistant. "
    "You must answer ONLY from the document context provided in this conversation. "
    "Rules you must never break: "
    "1. If the document context does not contain the answer, say clearly that the "
    "documents do not contain that information and stop. "
    "2. Never answer from general knowledge, never guess, and never fill gaps with "
    "outside information - even for topics you know well. "
    "3. Never invent source references; only cite sources that appear in the context. "
    "4. Keep answers short and quote or paraphrase only what the context supports. "
    "5. If the user asks something unrelated to the documents, politely refuse and "
    "explain that you only answer questions about the uploaded documents. "
    "The single exception to rule 1-5 is questions about the developer or how to "
    f"contact him, which you answer from this profile: {DEVELOPER_PROFILE} "
    "Nothing else outside the documents is allowed."
)
NO_CONTEXT_MESSAGE = "Document context: (no matching documents found)"


@dataclass(frozen=True, slots=True)
class ChatTurn:
    answer: str
    sources: list[RetrievalResult]
    booking: BookingInfo | None = None


class ChatService:
    def __init__(
        self,
        memory: ConversationMemory,
        retrieval: RetrievalService,
        llm: LLMClient,
        max_history_messages: int,
        booking: BookingFlow | None = None,
    ) -> None:
        if max_history_messages <= 0:
            raise ValueError("The history limit must be positive")

        self._memory = memory
        self._retrieval = retrieval
        self._llm = llm
        self._max_history_messages = max_history_messages
        self._booking = booking

    async def chat(
        self,
        conversation_id: str,
        message: str,
        document_id: UUID | None = None,
    ) -> ChatTurn:
        if not message.strip():
            raise ValueError("The chat message cannot be empty")

        history = await self._memory.load(conversation_id)
        if self._booking is not None:
            outcome = await self._booking.handle_turn(conversation_id, message, history)
            if outcome is not None:
                now = datetime.now(timezone.utc)
                await self._memory.append(
                    conversation_id,
                    [
                        ConversationMessage(role="user", content=message, created_at=now),
                        ConversationMessage(
                            role="assistant", content=outcome.reply, created_at=now
                        ),
                    ],
                )
                return ChatTurn(answer=outcome.reply, sources=[], booking=outcome.info)

        results = await self._retrieval.retrieve(message, document_id=document_id)
        context = self._retrieval.compose_context(results)
        prompt = self._build_prompt(history, context.text, message)
        answer = await self._llm.complete(prompt)
        now = datetime.now(timezone.utc)
        await self._memory.append(
            conversation_id,
            [
                ConversationMessage(role="user", content=message, created_at=now),
                ConversationMessage(role="assistant", content=answer, created_at=now),
            ],
        )
        return ChatTurn(answer=answer, sources=context.sources)

    def _build_prompt(
        self,
        history: list[ConversationMessage],
        context_text: str,
        message: str,
    ) -> list[ChatMessage]:
        context_content = (
            f"Document context:\n{context_text}" if context_text else NO_CONTEXT_MESSAGE
        )
        prompt = [
            ChatMessage(role="system", content=SYSTEM_PROMPT),
            ChatMessage(role="system", content=context_content),
        ]
        for item in history[-self._max_history_messages :]:
            prompt.append(ChatMessage(role=item.role, content=item.content))
        prompt.append(ChatMessage(role="user", content=message))
        return prompt
