"""Flight + train feed helpers (simulated feeds) and shared transport queries."""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database.models import Asset, Transport
from . import audit_service


def eff_dep(t: Transport):
    return t.dep_time + timedelta(minutes=t.delay_minutes or 0)


def eff_arr(t: Transport):
    return t.arr_time + timedelta(minutes=t.delay_minutes or 0)


def apply_delay(db: Session, t: Transport, minutes: int, status: str | None, actor: str) -> None:
    t.delay_minutes = max(0, int(minutes))
    if status:
        t.status = status
    elif t.status != "CANCELLED":
        t.status = "DELAYED" if t.delay_minutes >= config.AIR_DELAY_STATUS_MIN else "SCHEDULED"
    t.version += 1
    audit_service.log(db, actor, "TRANSPORT_STATUS", "transport", t.id,
                      {"status": t.status, "delay_minutes": t.delay_minutes})


def list_transports(db: Session, mode: str | None = None) -> list[Transport]:
    q = select(Transport).order_by(Transport.dep_time)
    if mode:
        q = q.where(Transport.mode == mode)
    return list(db.scalars(q))


def corridor_trains(db: Session, corridor: str, start, end) -> list[Transport]:
    return [t for t in db.scalars(select(Transport).where(Transport.mode == "RAIL", Transport.corridor == corridor))
            if start <= t.dep_time <= end and t.status != "CANCELLED"]


def asset_map(db: Session) -> dict[str, Asset]:
    return {a.id: a for a in db.scalars(select(Asset))}
