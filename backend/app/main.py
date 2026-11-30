import logging
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.routers import auth, courses, similarity, student, student_courses, teacher, users
from app.services.similarity import start_loading_model
from app.services.storage import ALLOWED_TYPES, ATTACHMENT_TYPES
from app.services.submissions import MAX_ATTEMPTS

settings = get_settings()
logging.basicConfig(level=logging.INFO)

# Auto-apply any pending migrations on startup so the DB always matches the models.
_alembic_cfg = Config("alembic.ini")
command.upgrade(_alembic_cfg, "head")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_loading_model()
    yield


app = FastAPI(
    lifespan=lifespan,
    title=f"{settings.app_name} API",
    docs_url="/api/docs" if settings.environment != "production" else None,
    openapi_url="/api/openapi.json" if settings.environment != "production" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-Requested-With"],
)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf_and_headers(request: Request, call_next):
    # Defence in depth on top of SameSite=Lax cookies: state-changing API calls must carry a
    # custom header, which browsers will not attach to cross-site requests without CORS approval.
    if (
        request.method in UNSAFE_METHODS
        and request.url.path.startswith("/api/")
        and request.headers.get("x-requested-with") != "XMLHttpRequest"
    ):
        return JSONResponse({"detail": "Missing or invalid request header."}, status_code=403)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/auth") or request.url.path.startswith("/api/users"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(_request: Request, exc: RequestValidationError):
    errors: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
        field = loc[-1] if loc else "_"
        msg = str(err.get("msg", "Invalid value."))
        msg = msg.removeprefix("Value error, ")
        if err.get("type") == "missing":
            msg = "This field is required."
        if field == "email" and "email" in msg.lower() and err.get("type") != "missing":
            msg = "Enter a valid email address."
        errors.setdefault(field, msg)
    first = next(iter(errors.values()), "Some fields are invalid.")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": first, "errors": errors},
    )


app.include_router(auth.router)
app.include_router(users.router)
app.include_router(student.router)
app.include_router(student_courses.router)
app.include_router(teacher.router)
app.include_router(courses.router)
app.include_router(similarity.router)


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}


@app.get("/api/config", tags=["meta"])
def public_config():
    """Values the frontend needs so limits stay consistent with the backend."""
    return {
        "app_name": settings.app_name,
        "max_upload_mb": settings.max_upload_mb,
        "allowed_extensions": list(ALLOWED_TYPES.keys()),
        "email_configured": settings.email_configured,
        "reset_token_minutes": settings.reset_token_minutes,
        "max_attempts": MAX_ATTEMPTS,
        "attachment_extensions": list(ATTACHMENT_TYPES.keys()),
    }
