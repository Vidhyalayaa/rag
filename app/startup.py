from app.config import Settings


def validate_runtime_settings(settings: Settings) -> None:
    problems: list[str] = []
    if not settings.database_url.strip():
        problems.append("DATABASE_URL must be configured")
    if not settings.qdrant_url.strip():
        problems.append("QDRANT_URL must be configured")
    if not settings.redis_url.strip():
        problems.append("REDIS_URL must be configured")
    if settings.retrieval_default_limit > settings.retrieval_max_limit:
        problems.append("RETRIEVAL_DEFAULT_LIMIT cannot exceed RETRIEVAL_MAX_LIMIT")
    if settings.environment != "test":
        subq_key = settings.subq_api_key
        google_key = settings.google_api_key
        if subq_key is None or not subq_key.get_secret_value().strip():
            problems.append("SUBQ_API_KEY must be configured")
        if google_key is None or not google_key.get_secret_value().strip():
            problems.append("GOOGLE_API_KEY must be configured")
        if settings.google_embedding_model is None or not settings.google_embedding_model.strip():
            problems.append("GOOGLE_EMBEDDING_MODEL must be configured")
    if problems:
        raise RuntimeError("Invalid application configuration: " + "; ".join(problems))
