"""AIR-RESCUE AI - FastAPI app.  Run:  python -m uvicorn backend.main:app --port 8010"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select

from . import config
from .api import (admin_routes, auth_routes, data_routes, disruption_routes, impact_routes, passenger_routes,
                  recovery_routes)
from .database.database import SessionLocal, init_db
from .database.models import Disruption, PassengerOffer, Transport, User
from .orchestrator import live
from .orchestrator.workflow import WorkflowError
from .services import booking_service, llm_client
from .services.asset_service import ClearanceError


def _bootstrap() -> None:
    init_db()
    from .orchestrator import workflow as wf
    with SessionLocal() as db:
        try:
            empty = db.scalars(select(Transport)).first() is None
            db.scalars(select(Disruption)).first()        # schema checks (tables/columns added in later versions)
            db.scalars(select(User)).first()
            db.scalars(select(PassengerOffer)).first()
            db.scalars(select(Transport.operator)).first()
        except Exception:
            db.rollback()
            empty = True
        if empty:
            wf.demo_reset(db)


@asynccontextmanager
async def lifespan(_: FastAPI):
    _bootstrap()
    live.start()
    yield
    live.stop()


app = FastAPI(title="AIR-RESCUE AI", version="2.0", description="Detect Early. Analyze Intelligently. Recover Efficiently.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth_routes, data_routes, disruption_routes, impact_routes, recovery_routes, passenger_routes, admin_routes):
    app.include_router(r.router)


def _err(status: int, code: str, message: str, details: dict | None = None):
    return JSONResponse(status_code=status, content={"code": code, "message": message, "details": details or {}})


@app.exception_handler(WorkflowError)
async def _wf(_: Request, e: WorkflowError):
    return _err(e.status, e.code, e.message, e.details)


@app.exception_handler(booking_service.BookingError)
async def _bk(_: Request, e: booking_service.BookingError):
    return _err(403 if e.code == "NOT_OWNER" else 409, e.code, e.message, e.details)


@app.exception_handler(ClearanceError)
async def _cl(_: Request, e: ClearanceError):
    return _err(403, "CLEARANCE_DENIED", str(e))


@app.exception_handler(HTTPException)
async def _http(_: Request, e: HTTPException):
    code = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND"}.get(e.status_code, "HTTP_ERROR")
    return _err(e.status_code, code, str(e.detail))


@app.exception_handler(RequestValidationError)
async def _val(_: Request, e: RequestValidationError):
    return _err(422, "VALIDATION_ERROR", "invalid request", {"errors": [str(x.get("msg")) for x in e.errors()]})


@app.get("/health")
def health():
    return {"status": "ok", "llm": llm_client.provider(), "llm_model": llm_client.model_name(), "feed": live.public_status(),
            "sim_seed": config.SIM_SEED}
