import asyncio
import contextlib
import logging
from uuid import uuid4

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.api import auth, care, communication, monitoring, organisation, patients
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.deps import DB
from app.services.monitoring import scan_missed_check_ins

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("careconnect")
SCAN_SECONDS = 3600


def _scan() -> None:
    with SessionLocal() as db:
        if raised := scan_missed_check_ins(db):
            log.info("Raised %d missed check-in alerts", raised)


async def _scan_forever() -> None:
    while True:
        try:
            await asyncio.to_thread(_scan)
        except Exception as error:
            log.error("Missed check-in scan failed: %s", type(error).__name__)
        await asyncio.sleep(SCAN_SECONDS)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    job = None if get_settings().app_env == "test" else asyncio.create_task(_scan_forever())
    yield
    if job:
        job.cancel()


app = FastAPI(
    title="CareConnect AI",
    version="1.0.0",
    description="Post-discharge monitoring research prototype. Synthetic data only. Not a medical device.",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.middleware("http")
async def request_log(request: Request, call_next):
    """Log method, route and status. Never query strings, bodies, names or patient identifiers."""
    request_id = uuid4().hex[:12]
    try:
        response = await call_next(request)
    except Exception as error:
        log.error("request=%s failed: %s", request_id, type(error).__name__)
        response = JSONResponse(
            {"detail": {"code": "server_error", "message": "Something went wrong on our side. Please try again."}}, 500
        )
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if route != "/api/health":
        log.info("request=%s %s %s %d", request_id, request.method, route, response.status_code)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_input(_: Request, error: RequestValidationError):
    """Say which field is wrong without echoing the submitted value back."""
    fields = [
        {
            "field": ".".join(str(p) for p in e["loc"][1:]),
            "message": "Enter a valid email address."
            if "valid email address" in e["msg"]
            else e["msg"].removeprefix("Value error, "),
        }
        for e in error.errors()
    ]
    message = fields[0]["message"] if len(fields) == 1 else "Please check the highlighted fields."
    return JSONResponse({"detail": {"code": "invalid_input", "message": message, "fields": fields}}, 422)


@app.exception_handler(IntegrityError)
async def conflicting_change(_: Request, __: IntegrityError):
    return JSONResponse(
        {"detail": {"code": "conflict", "message": "This conflicts with an existing record. Refresh and try again."}},
        409,
    )


api = APIRouter(prefix="/api")


@api.get("/health", tags=["System"])
def health(db: DB):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


for router in (
    auth.router,
    organisation.admin,
    organisation.hospitals,
    patients.dashboards,
    organisation.doctors,
    organisation.nurses,
    patients.router,
    care.admissions,
    care.discharge,
    care.care_plans,
    care.medications,
    monitoring.check_ins,
    monitoring.vitals,
    monitoring.alerts,
    monitoring.ai_routes,
    communication.appointments,
    communication.messages,
    communication.notifications,
    organisation.audit_logs,
):
    api.include_router(router)
app.include_router(api)
