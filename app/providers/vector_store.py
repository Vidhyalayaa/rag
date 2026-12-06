import logging
from typing import NoReturn, Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import Settings

logger = logging.getLogger("palmmind.vector_store")

DOCUMENT_ID_FIELD = "document_id"
_indexed_collections: set[tuple[str, str]] = set()


class VectorStoreConfigurationError(ValueError):
    pass


class VectorStoreError(RuntimeError):
    pass


class VectorRecord(BaseModel):
    id: str = Field(min_length=1)
    vector: list[float] = Field(min_length=1)
    document_id: UUID
    chunk_id: UUID
    chunk_index: int = Field(ge=0)
    source_start_char: int = Field(ge=0)
    source_end_char: int = Field(gt=0)
    text: str = Field(min_length=1)


class VectorMatch(BaseModel):
    id: str
    score: float
    document_id: UUID
    chunk_id: UUID
    chunk_index: int
    source_start_char: int
    source_end_char: int
    text: str


class VectorStore(Protocol):
    async def ensure_ready(self) -> None: ...

    async def upsert(self, records: list[VectorRecord]) -> None: ...

    async def search(
        self,
        vector: list[float],
        limit: int,
        document_id: UUID | None = None,
    ) -> list[VectorMatch]: ...

    async def list_by_document(self, document_id: UUID) -> list[VectorMatch]: ...


class _QdrantPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    score: float
    payload: dict[str, object] = Field(default_factory=dict)


class _QdrantQueryResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    points: list[_QdrantPoint]


class _QdrantQueryResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: _QdrantQueryResult


class _QdrantScrollPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    payload: dict[str, object] = Field(default_factory=dict)


class _QdrantScrollResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    points: list[_QdrantScrollPoint]
    next_page_offset: str | int | None = None


class _QdrantScrollResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    result: _QdrantScrollResult


class QdrantVectorStore:
    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient,
        dimensions: int,
    ) -> None:
        if not settings.qdrant_url.strip():
            raise VectorStoreConfigurationError("QDRANT_URL must be configured")
        if not settings.qdrant_collection.strip():
            raise VectorStoreConfigurationError("QDRANT_COLLECTION must be configured")
        if dimensions <= 0:
            raise VectorStoreConfigurationError("Vector dimensions must be positive")

        self._url = settings.qdrant_url.rstrip("/")
        self._api_key = settings.qdrant_api_key
        self._collection = settings.qdrant_collection
        self._dimensions = dimensions
        self._http_client = http_client

    def _headers(self) -> dict[str, str]:
        if self._api_key is None:
            return {}
        return {"api-key": self._api_key.get_secret_value()}

    async def ensure_ready(self) -> None:
        try:
            response = await self._http_client.get(
                f"{self._url}/collections/{self._collection}", headers=self._headers()
            )
            if response.status_code == httpx.codes.NOT_FOUND:
                response = await self._http_client.put(
                    f"{self._url}/collections/{self._collection}",
                    headers=self._headers(),
                    json={
                        "vectors": {"size": self._dimensions, "distance": "Cosine"},
                    },
                )
        except httpx.RequestError as exc:
            raise VectorStoreError("Could not reach the Qdrant service") from exc
        if response.is_error:
            self._raise_qdrant_error("collection setup", response)
        await self._ensure_document_index()

    async def _ensure_document_index(self, force: bool = False) -> None:
        """Qdrant refuses filters on unindexed payload fields, so index document_id."""
        key = (self._url, self._collection)
        if not force and key in _indexed_collections:
            return
        try:
            response = await self._http_client.put(
                f"{self._url}/collections/{self._collection}/index",
                params={"wait": "true"},
                headers=self._headers(),
                json={"field_name": DOCUMENT_ID_FIELD, "field_schema": "keyword"},
            )
        except httpx.RequestError as exc:
            raise VectorStoreError("Could not reach the Qdrant service") from exc
        if response.is_error and "already exists" not in response.text.lower():
            self._raise_qdrant_error("document_id payload index creation", response)
        _indexed_collections.add(key)

    def _raise_qdrant_error(self, operation: str, response: httpx.Response) -> NoReturn:
        body = response.text.strip()
        if len(body) > 1000:
            body = body[:1000] + "..."
        logger.error(
            "Qdrant %s failed: HTTP %s body=%s",
            operation,
            response.status_code,
            body or "(empty body)",
        )
        raise VectorStoreError(
            f"Qdrant returned HTTP {response.status_code} during {operation}"
        )

    async def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        for record in records:
            if len(record.vector) != self._dimensions:
                raise VectorStoreError(
                    f"Vector has {len(record.vector)} dimensions; expected {self._dimensions}"
                )
        try:
            response = await self._http_client.put(
                f"{self._url}/collections/{self._collection}/points",
                params={"wait": "true"},
                headers=self._headers(),
                json={"points": [self._point(record) for record in records]},
            )
        except httpx.RequestError as exc:
            raise VectorStoreError("Could not reach the Qdrant service") from exc
        if response.is_error:
            self._raise_qdrant_error("upsert", response)

    async def search(
        self,
        vector: list[float],
        limit: int,
        document_id: UUID | None = None,
    ) -> list[VectorMatch]:
        if limit <= 0:
            raise ValueError("Search limit must be positive")
        if len(vector) != self._dimensions:
            raise VectorStoreError(
                f"Query vector has {len(vector)} dimensions; expected {self._dimensions}"
            )
        body: dict[str, object] = {"query": vector, "limit": limit, "with_payload": True}
        if document_id is not None:
            body["filter"] = self._document_filter(document_id)
        try:
            response = await self._http_client.post(
                f"{self._url}/collections/{self._collection}/points/query",
                headers=self._headers(),
                json=body,
            )
        except httpx.RequestError as exc:
            raise VectorStoreError("Could not reach the Qdrant service") from exc
        if response.is_error:
            self._raise_qdrant_error("vector search", response)

        try:
            payload = _QdrantQueryResponse.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise VectorStoreError("Qdrant returned an invalid query response") from exc
        return [self._match(point) for point in payload.result.points]

    async def list_by_document(self, document_id: UUID) -> list[VectorMatch]:
        matches: list[VectorMatch] = []
        offset: str | int | None = None
        retried_index = False
        while True:
            response = await self._scroll(document_id, offset)
            if (
                response.status_code == httpx.codes.BAD_REQUEST
                and not retried_index
                and "index" in response.text.lower()
            ):
                logger.warning(
                    "Qdrant refused the document_id filter; creating the payload "
                    "index and retrying the scroll"
                )
                await self._ensure_document_index(force=True)
                retried_index = True
                continue
            if response.is_error:
                self._raise_qdrant_error("scroll by document_id", response)
            try:
                payload = _QdrantScrollResponse.model_validate(response.json())
            except (ValueError, ValidationError) as exc:
                raise VectorStoreError("Qdrant returned an invalid scroll response") from exc
            matches.extend(self._scroll_match(point) for point in payload.result.points)
            offset = payload.result.next_page_offset
            if offset is None:
                break
        return matches

    async def _scroll(
        self,
        document_id: UUID,
        offset: str | int | None,
    ) -> httpx.Response:
        body: dict[str, object] = {
            "filter": self._document_filter(document_id),
            "limit": 256,
            "with_payload": True,
            "with_vector": False,
        }
        if offset is not None:
            body["offset"] = offset
        try:
            return await self._http_client.post(
                f"{self._url}/collections/{self._collection}/points/scroll",
                headers=self._headers(),
                json=body,
            )
        except httpx.RequestError as exc:
            raise VectorStoreError("Could not reach the Qdrant service") from exc

    def _document_filter(self, document_id: UUID) -> dict[str, object]:
        return {"must": [{"key": "document_id", "match": {"value": str(document_id)}}]}

    def _point(self, record: VectorRecord) -> dict[str, object]:
        return {
            "id": record.id,
            "vector": record.vector,
            "payload": {
                "document_id": str(record.document_id),
                "chunk_id": str(record.chunk_id),
                "chunk_index": record.chunk_index,
                "source_start_char": record.source_start_char,
                "source_end_char": record.source_end_char,
                "text": record.text,
            },
        }

    def _match(self, point: _QdrantPoint) -> VectorMatch:
        return self._payload_match(point.id, point.score, point.payload)

    def _scroll_match(self, point: _QdrantScrollPoint) -> VectorMatch:
        return self._payload_match(point.id, 0.0, point.payload)

    def _payload_match(
        self,
        point_id: str,
        score: float,
        payload: dict[str, object],
    ) -> VectorMatch:
        try:
            return VectorMatch(
                id=point_id,
                score=score,
                document_id=UUID(str(payload["document_id"])),
                chunk_id=UUID(str(payload["chunk_id"])),
                chunk_index=int(str(payload["chunk_index"])),
                source_start_char=int(str(payload["source_start_char"])),
                source_end_char=int(str(payload["source_end_char"])),
                text=str(payload["text"]),
            )
        except (KeyError, ValueError) as exc:
            raise VectorStoreError("Qdrant returned a point with invalid metadata") from exc
