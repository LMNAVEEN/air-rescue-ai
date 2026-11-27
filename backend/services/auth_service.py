"""Authentication: staff (admin / controller) by username+password, passengers by passenger ID + surname.
Tokens are HMAC-signed (stdlib only, no extra dependencies)."""
import base64
import hashlib
import hmac
import json
import os
import time
from typing import Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database.database import get_db
from ..database.models import Passenger, User

ROLES = ("admin", "controller", "passenger")


def hash_password(pw: str, salt: Optional[bytes] = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 120_000)
    return f"{salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt_hex), 120_000)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(sub: str, role: str, name: str, passenger_id: Optional[str] = None) -> str:
    body = {"sub": sub, "role": role, "name": name, "pid": passenger_id, "exp": int(time.time()) + config.TOKEN_HOURS * 3600}
    payload = _b64(json.dumps(body).encode())
    sig = _b64(hmac.new(config.AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}"


def read_token(token: str) -> Optional[dict]:
    try:
        payload, sig = token.split(".")
        good = _b64(hmac.new(config.AUTH_SECRET.encode(), payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        body = json.loads(_unb64(payload))
        return body if body.get("exp", 0) > time.time() else None
    except Exception:
        return None


def login_staff(db: Session, username: str, password: str) -> Optional[dict]:
    u = db.scalars(select(User).where(User.username == username.strip().lower(), User.active.is_(True))).first()
    if not u or not verify_password(password, u.password_hash):
        return None
    return {"token": make_token(u.username, u.role, u.display_name), "role": u.role, "name": u.display_name, "language": u.language}


def login_passenger(db: Session, passenger_id: str, surname: str) -> Optional[dict]:
    p = db.get(Passenger, passenger_id.strip().upper())
    if not p or p.name.split()[-1].lower() != surname.strip().lower():
        return None
    return {"token": make_token(p.id, "passenger", p.name, p.id), "role": "passenger", "name": p.name,
            "passenger_id": p.id, "language": p.language}


def current_user(authorization: str = Header(default="")) -> dict:
    token = authorization.removeprefix("Bearer ").strip()
    user = read_token(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in")
    return user


def require(*roles: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(status_code=403, detail=f"This action needs the {' or '.join(roles)} role")
        return user
    return dep


staff = require("admin", "controller")
admin_only = require("admin")
any_user = require(*ROLES)


def own_passenger(passenger_id: str, user: dict) -> None:
    """Passengers may only see their own data; staff may see anyone's."""
    if user["role"] == "passenger" and user.get("pid") != passenger_id:
        raise HTTPException(status_code=403, detail="You can only access your own bookings")
