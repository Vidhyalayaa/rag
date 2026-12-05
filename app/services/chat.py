from dataclasses import dataclass
from datetime import datetime, timezone

from app.providers.llm import ChatMessage, LLMClient
from app.schemas.booking import BookingInfo
from app.services.booking import BookingFlow
from app.services.memory import ConversationMemory, ConversationMessage
from app.services.retrieval import RetrievalResult, RetrievalService

SYSTEM_PROMPT = (
    "You are the PalmMind assistant. Answer the user using the provided document context "
    "when it is relevant. If the context does not contain the answer, say so instead of "
    "inventing details. Only reference sources that appear in the context."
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

    async def chat(self, conversation_id: str, message: str) -> ChatTurn:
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

        results = await self._retrieval.retrieve(message)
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
