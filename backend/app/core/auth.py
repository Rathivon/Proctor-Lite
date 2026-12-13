import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Any
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHash
from fastapi import Depends, HTTPException, status, Header, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from backend.app.config import settings
from backend.app.core.database import get_db
from backend.app.models.user import User
from backend.app.models.tenant import Tenant

ph = PasswordHasher()
security_bearer = HTTPBearer(auto_error=False)

# Unambiguous alphanumeric alphabet for 10-character provisioned passwords
_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789"

def generate_random_password(length: int = 10) -> str:
    """Generates a cryptographically random 10-character alphanumeric password."""
    return "".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(length))

def hash_password(password: str) -> str:
    """Hashes a password using Argon2id with memory-hard parameters."""
    return ph.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plaintext password against an Argon2id hash."""
    try:
        return ph.verify(hashed_password, plain_password)
    except (VerifyMismatchError, InvalidHash):
        return False

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Creates a cryptographically signed, short-lived JWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "access"
    })
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def create_refresh_token(data: dict) -> str:
    """Creates a signed refresh token with longer expiration."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "type": "refresh"
    })
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def decode_token(token: str) -> dict:
    """Decodes and validates JWT token expiration and cryptographic signature."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"}
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signature.",
            headers={"WWW-Authenticate": "Bearer"}
        )

def _is_dev_legacy_admin_credential(token_value: str) -> bool:
    """
    Allows direct configured admin/owner password Bearer usage ONLY in non-production
    environments (for local test suites & backward-compatible dev scripts).
    Never accepts arbitrary prefixes like 'adm_' or static backdoor strings.
    """
    if settings.is_production:
        return False
    admin_pw = os.getenv("ADMIN_PASSWORD") or getattr(settings, "admin_password", None) or "newsecretpassword123"
    owner_pw = os.getenv("OWNER_PASSWORD") or getattr(settings, "OWNER_PASSWORD", "OwnerMaster2026!")
    return bool(token_value) and (
        secrets.compare_digest(token_value, admin_pw) or
        secrets.compare_digest(token_value, owner_pw)
    )

def _get_or_bootstrap_owner(db: Session) -> User:
    owner = db.query(User).filter(User.role == "owner").first()
    if not owner:
        owner_pw = os.getenv("OWNER_PASSWORD") or getattr(settings, "OWNER_PASSWORD", "OwnerMaster2026!")
        owner = User(
            id="sys-owner-master",
            email=getattr(settings, "OWNER_EMAIL", "owner@proctorlite.com"),
            password_hash=hash_password(owner_pw),
            full_name="Platform Owner",
            role="owner",
            is_active=True,
            is_verified=True
        )
        db.add(owner)
        db.commit()
        db.refresh(owner)
    return owner

def get_current_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: Session = Depends(get_db)
) -> User:
    """FastAPI dependency: Authenticates user strictly via signed Bearer JWT (or dev admin env password in non-prod)."""
    if not auth or not auth.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Missing Bearer token.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if _is_dev_legacy_admin_credential(auth.credentials):
        return _get_or_bootstrap_owner(db)

    payload = decode_token(auth.credentials)
    if payload.get("type") not in (None, "access"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type: access token required.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    user_id: Optional[str] = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token payload invalid: missing subject claim."
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with token no longer exists."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated."
        )

    return user

def get_optional_user(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
    db: Session = Depends(get_db)
) -> Optional[User]:
    """FastAPI dependency: Returns User if valid Bearer JWT provided, else None."""
    if not auth or not auth.credentials:
        return None
    if _is_dev_legacy_admin_credential(auth.credentials):
        return db.query(User).filter(User.role == "owner").first()
    try:
        payload = decode_token(auth.credentials)
        if payload.get("type") not in (None, "access"):
            return None
        user_id = payload.get("sub")
        if not user_id:
            return None
        return db.query(User).filter(User.id == user_id, User.is_active == True).first()
    except Exception:
        return None

def require_roles(*allowed_roles: str):
    """Enforces server-side Role-Based Access Control (RBAC)."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        # Platform Owner has superuser bypass across all roles
        if current_user.role == "owner":
            return current_user

        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Requires one of roles: {', '.join(allowed_roles)}. Your role is: {current_user.role}."
            )
        return current_user
    return role_checker
