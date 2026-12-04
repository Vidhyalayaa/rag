import asyncio
from pathlib import Path
from typing import Annotated
from unittest.mock import Mock

import httpx
from fastapi import Depends
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.session import get_db
from app.main import create_app


def test_database_session_is_available_per_request_and_engine_is_disposed(
    tmp_path: Path,
) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'lifecycle.db'}"
    application = create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=database_url,
        )
    )

    @application.get("/database-check")
    def database_check(session: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
        value = session.execute(text("select 1")).scalar_one()
        return {"value": value}

    async def verify_lifecycle() -> None:
        async with application.router.lifespan_context(application):
            engine: Engine = application.state.db_engine
            dispose = Mock(wraps=engine.dispose)
            engine.dispose = dispose

            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application),
                base_url="http://testserver",
            ) as client:
                response = await client.get("/database-check")

            assert response.status_code == 200
            assert response.json() == {"value": 1}
            assert engine.pool.checkedout() == 0

        dispose.assert_called_once_with()

    asyncio.run(verify_lifecycle())
