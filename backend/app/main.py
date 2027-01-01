from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.database import engine
from app.routers.admin import router as admin_router
from app.routers.auth import router as auth_router
from app.routers.categories import router as categories_router
from app.routers.health import router as health_router
from app.routers.kb import router as kb_router
from app.routers.tickets import router as tickets_router
from app.services.kb_ingestion import load_embedding_model


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        try:
            await load_embedding_model()
        except Exception:
            pass
        yield
    finally:
        # Release pooled database connections when the application shuts down.
        await engine.dispose()

app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
    responses={422: {
        "description": "Request validation failed",
        "content": {"application/json": {"schema": {
            "type": "object",
            "properties": {"detail": {"type": "string"}},
            "required": ["detail"],
        }}},
    }},
)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Return field names and messages, never the rejected inputs (e.g. passwords).
    messages = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in exc.errors()
    ]

    return JSONResponse(status_code=422, content={"detail": "; ".join(messages)})


app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "test"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth_router)
app.include_router(health_router)
app.include_router(tickets_router)
app.include_router(categories_router)
app.include_router(admin_router)
app.include_router(kb_router)
