import os
import tempfile
import uuid
from pathlib import Path

import httpx
import pytest

temp = tempfile.TemporaryDirectory(prefix="nexus-tests-")
root = Path(temp.name)
os.environ.update(DATABASE_URL=f"sqlite:///{root / 'api.db'}", CHECKPOINT_PATH=str(root / "graph.db"),
                  LLM_PROVIDER="tools", DEMO_MODE="true", MAX_DAILY_TASKS="200", ENVIRONMENT="development")

from app.api import app  # noqa: E402


@pytest.fixture
async def client():
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(str(uuid.uuid4()), 12345)), base_url="http://nexus.test") as session:
            yield session
