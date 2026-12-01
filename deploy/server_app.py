"""Serve the built website and authenticated API on one loopback port."""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
from backend.app.main import app as backend, lifespan as backend_lifespan


class Website(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code == 404 and not Path(path).suffix and not path.startswith("api/"):
                return await super().get_response("index.html", scope)
            raise


@asynccontextmanager
async def lifespan(app):
    async with backend_lifespan(backend):
        yield


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/api", backend)
app.mount("/", Website(directory=Path(__file__).resolve().parents[1] / "frontend/dist", html=True))
