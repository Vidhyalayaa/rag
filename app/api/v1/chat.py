from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_chat_service
from app.schemas.chat import ChatRequest, ChatResponse, ChatSource
from app.services.chat import ChatService

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatResponse:
    turn = await service.chat(request.conversation_id, request.message)
    return ChatResponse(
        conversation_id=request.conversation_id,
        answer=turn.answer,
        sources=[
            ChatSource(
                document_id=source.document_id,
                chunk_id=source.chunk_id,
                chunk_index=source.chunk_index,
                score=source.score,
            )
            for source in turn.sources
        ],
        booking=turn.booking,
    )
