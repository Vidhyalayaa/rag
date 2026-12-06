from typing import Annotated

import httpx
from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.session import get_db
from app.providers.embeddings import EmbeddingClient, GoogleEmbeddingClient
from app.providers.llm import LLMClient
from app.providers.subq import SubQChatClient
from app.providers.vector_store import QdrantVectorStore, VectorStore
from app.services.booking import (
    BookingFlow,
    RedisBookingStateStore,
    SqlBookingStore,
)
from app.services.chat import ChatService
from app.services.document_tools import DocumentToolsService
from app.services.ingestion import IngestionService
from app.services.memory import ConversationMemory, RedisConversationMemory
from app.services.retrieval import RetrievalService


def get_app_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_http_client(request: Request) -> httpx.AsyncClient:
    client: httpx.AsyncClient = request.app.state.http_client
    return client


def get_redis_client(request: Request) -> Redis:
    client: Redis = request.app.state.redis_client
    return client


def get_embedding_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> EmbeddingClient:
    return GoogleEmbeddingClient(settings, http_client)


def get_vector_store(
    settings: Annotated[Settings, Depends(get_app_settings)],
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> VectorStore:
    return QdrantVectorStore(settings, http_client, settings.google_embedding_dimensions)


def get_ingestion_service(
    session: Annotated[Session, Depends(get_db)],
    embedding_client: Annotated[EmbeddingClient, Depends(get_embedding_client)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> IngestionService:
    return IngestionService(
        session=session,
        embedding_client=embedding_client,
        vector_store=vector_store,
        max_upload_bytes=settings.upload_max_bytes,
    )


def get_retrieval_service(
    embedding_client: Annotated[EmbeddingClient, Depends(get_embedding_client)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> RetrievalService:
    return RetrievalService(
        embedding_client=embedding_client,
        vector_store=vector_store,
        default_limit=settings.retrieval_default_limit,
        max_limit=settings.retrieval_max_limit,
        context_max_chars=settings.context_max_chars,
    )


def get_llm_client(
    settings: Annotated[Settings, Depends(get_app_settings)],
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
) -> LLMClient:
    return SubQChatClient(settings, http_client)


def get_conversation_memory(
    redis_client: Annotated[Redis, Depends(get_redis_client)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ConversationMemory:
    return RedisConversationMemory(
        redis_client,
        ttl_seconds=settings.redis_ttl_seconds,
        max_messages=settings.redis_max_messages,
    )


def get_booking_flow(
    session: Annotated[Session, Depends(get_db)],
    redis_client: Annotated[Redis, Depends(get_redis_client)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> BookingFlow:
    return BookingFlow(
        state_store=RedisBookingStateStore(
            redis_client, ttl_seconds=settings.redis_ttl_seconds
        ),
        booking_store=SqlBookingStore(session),
        llm=llm,
    )


def get_chat_service(
    memory: Annotated[ConversationMemory, Depends(get_conversation_memory)],
    retrieval: Annotated[RetrievalService, Depends(get_retrieval_service)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
    booking: Annotated[BookingFlow, Depends(get_booking_flow)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ChatService:
    return ChatService(
        memory=memory,
        retrieval=retrieval,
        llm=llm,
        max_history_messages=settings.redis_max_messages,
        booking=booking,
    )


def get_document_tools_service(
    session: Annotated[Session, Depends(get_db)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> DocumentToolsService:
    return DocumentToolsService(
        session=session,
        vector_store=vector_store,
        llm=llm,
        context_max_chars=settings.document_tools_max_chars,
    )
