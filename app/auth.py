"""
app/auth.py
-----------
Authentication helpers and RBAC guards for OfferTrust.

Provides:
  - Password hashing / verification via bcrypt (passlib)
  - JWT creation and verification via python-jose
  - FastAPI dependency functions for retrieving the current user
  - Role-guard dependencies: require_candidate, require_hr, require_admin
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User, UserRole

# ---------------------------------------------------------------------------
# Configuration — secrets loaded from environment only
# ---------------------------------------------------------------------------

SECRET_KEY: str = os.getenv("SECRET_KEY", "CHANGE_ME_in_production_please_123!")
ALGORITHM: str = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "480"))

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain: str) -> str:
    """Return a bcrypt hash of *plain*."""
    return pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if *plain* matches *hashed*."""
    return pwd_context.verify(plain, hashed)


# ---------------------------------------------------------------------------
# JWT helpers
# ---------------------------------------------------------------------------


class TokenData(BaseModel):
    """Payload extracted from a validated JWT."""
    sub: str          # user email
    role: str
    user_id: int


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """
    Encode *data* into a signed JWT.

    Parameters
    ----------
    data:
        Dict that must include ``sub`` (email), ``role``, and ``user_id``.
    expires_delta:
        How long the token is valid.  Defaults to ACCESS_TOKEN_EXPIRE_MINUTES.
    """
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode["exp"] = expire
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# ---------------------------------------------------------------------------
# OAuth2 scheme — tokens are sent as Bearer in the Authorization header
# ---------------------------------------------------------------------------

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def _decode_token(token: str) -> TokenData:
    """Decode and validate *token*; raises 401 on any failure."""
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        sub: str | None = payload.get("sub")
        role: str | None = payload.get("role")
        user_id: int | None = payload.get("user_id")
        if sub is None or role is None or user_id is None:
            raise credentials_exc
        return TokenData(sub=sub, role=role, user_id=user_id)
    except JWTError:
        raise credentials_exc


# ---------------------------------------------------------------------------
# Current-user dependency
# ---------------------------------------------------------------------------


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """
    FastAPI dependency: decode the Bearer token and return the matching
    User ORM object.  Raises 401 if the token is invalid or the user
    no longer exists / is deactivated.
    """
    token_data = _decode_token(token)
    # Parameterized query — SQLAlchemy handles escaping
    user: User | None = db.query(User).filter(
        User.id == token_data.user_id,
        User.email == token_data.sub,
        User.is_active.is_(True),
    ).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or deactivated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


# ---------------------------------------------------------------------------
# Role guards
# ---------------------------------------------------------------------------


def _role_guard(required_role: UserRole):
    """Factory that returns a dependency enforcing a specific role."""

    def _guard(current_user: Annotated[User, Depends(get_current_user)]) -> User:
        if current_user.role != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access restricted to '{required_role.value}' role",
            )
        return current_user

    return _guard


require_candidate = _role_guard(UserRole.candidate)
require_hr = _role_guard(UserRole.hr)
require_admin = _role_guard(UserRole.admin)


def require_hr_or_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Allow both HR and Admin users through."""
    if current_user.role not in (UserRole.hr, UserRole.admin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access restricted to hr or admin roles",
        )
    return current_user
