"""Asset state changes. AI paths may only mark assets UNAVAILABLE; only a maintenance clearance
(authorised user + work order in CLEARED) can return an asset to AVAILABLE."""
from sqlalchemy.orm import Session

from ..database.models import Asset, WorkOrder
from . import audit_service


class ClearanceError(Exception):
    pass


AUTHORISED_CLEARANCE_ROLES = {"maintenance"}


def mark_unavailable(db: Session, asset: Asset, actor: str, reason: str) -> None:
    if asset.status != "UNAVAILABLE":
        asset.status = "UNAVAILABLE"
        audit_service.log(db, actor, "ASSET_UNAVAILABLE", "asset", asset.id, {"reason": reason})


def clear_asset(db: Session, asset: Asset, work_order: WorkOrder, actor: str, actor_role: str) -> None:
    """The ONLY function that sets an asset AVAILABLE."""
    if actor_role not in AUTHORISED_CLEARANCE_ROLES:
        raise ClearanceError(f"role '{actor_role}' cannot clear assets; maintenance clearance required")
    if work_order.asset_id != asset.id or work_order.status != "CLEARED":
        raise ClearanceError("asset can only be cleared via its work order in CLEARED state")
    asset.status = "AVAILABLE"
    audit_service.log(db, actor, "ASSET_CLEARED", "asset", asset.id, {"work_order_id": work_order.id})
