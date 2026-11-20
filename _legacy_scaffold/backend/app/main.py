from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import assistant, auth, conversations
from app.core.config import get_settings
from app.core.database import close_database, connect_database


@asynccontextmanager
async def lifespan(_: FastAPI):
    await connect_database()
    yield
    await close_database()


settings = get_settings()
app = FastAPI(title="LifeOS AI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])
app.include_router(auth.router, prefix="/api/v1")
app.include_router(conversations.router, prefix="/api/v1")
app.include_router(assistant.router, prefix="/api/v1")


@app.get("/health")
async def root_health():
    return {"status": "ok"}
