import hashlib
import os
import secrets
from datetime import datetime
from typing import Optional

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from models import User

AUTH_SECRET = os.getenv("PORTAL_SECRET", "al-hilal-commercial-secret-2026")
ACTIVE_TOKENS: dict[str, dict] = {}


def hash_password(raw: str) -> str:
    salted = f"{AUTH_SECRET}:{raw}".encode("utf-8")
    return hashlib.sha256(salted).hexdigest()


def verify_password(raw: str, stored_hash: str) -> bool:
    return hash_password(raw) == stored_hash


def create_session_token(user: User) -> str:
    token = secrets.token_urlsafe(32)
    ACTIVE_TOKENS[token] = {
        "user_id": user.id,
        "role": user.role,
        "created_at": datetime.utcnow().isoformat(),
    }
    return token


def revoke_session_token(token: Optional[str]) -> None:
    if token and token in ACTIVE_TOKENS:
        ACTIVE_TOKENS.pop(token, None)


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    token = authorization.split(" ", 1)[1].strip()
    session_info = ACTIVE_TOKENS.get(token)
    if not session_info:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid token. Please sign in again.",
        )

    user = (
        db.query(User)
        .filter(User.id == session_info["user_id"], User.is_active == True)
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account inactive or not found.",
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required.",
        )
    return current_user


def require_staff(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ("admin", "teacher"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff access required.",
        )
    return current_user