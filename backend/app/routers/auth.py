from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.core.database import get_db
from backend.app.core.auth import (
    verify_password, hash_password, create_access_token, create_refresh_token,
    decode_token, get_current_user
)
from backend.app.core.audit import log_audit_action
from backend.app.models.user import User
from backend.app.models.tenant import Tenant

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication & Identity"])

class LoginRequest(BaseModel):
    email: str
    password: str
    tenant_slug: Optional[str] = None

class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in_seconds: int
    user: Dict[str, Any]
    tenant: Optional[Dict[str, Any]] = None

class RefreshRequest(BaseModel):
    refresh_token: str

@router.post("/login", response_model=TokenResponse)
def login_user(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """
    Authenticates user using Argon2id password verification.
    Issues cryptographically signed JWT access tokens with tenant scoping.
    """
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        # Log failed attempt
        log_audit_action(
            db, action="auth.login_failed",
            actor_email=payload.email,
            details_json={"reason": "Invalid credentials", "attempted_email": payload.email},
            request=request
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been deactivated. Please contact your institution administrator."
        )

    # If tenant_slug provided, verify user belongs to this tenant (unless Owner)
    tenant_data = None
    if user.tenant_id:
        tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
        if payload.tenant_slug and tenant and tenant.slug != payload.tenant_slug.lower() and user.role != "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This user account does not belong to institution '{payload.tenant_slug}'."
            )
        if tenant:
            tenant_data = {
                "id": tenant.id,
                "name": tenant.name,
                "slug": tenant.slug,
                "domain": tenant.domain,
                "branding": tenant.config_json
            }

    # Generate JWT Claims
    token_payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "full_name": user.full_name
    }

    access_token = create_access_token(token_payload)
    refresh_token = create_refresh_token(token_payload)

    # Log successful login
    log_audit_action(
        db, action="auth.login_success",
        actor_user=user,
        details_json={"role": user.role, "tenant_id": user.tenant_id},
        request=request
    )

    user_data = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "is_verified": user.is_verified
    }

    if user.student_profile:
        user_data["student_profile"] = {
            "enrollment_id": user.student_profile.enrollment_id,
            "department": user.student_profile.department,
            "verification_status": user.student_profile.verification_status,
            "class_id": user.student_profile.class_id
        }

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in_seconds": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": user_data,
        "tenant": tenant_data
    }

@router.get("/me")
def get_my_profile(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Returns the authenticated user's profile and active permissions."""
    profile_data = {
        "id": current_user.id,
        "email": current_user.email,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "tenant_id": current_user.tenant_id,
        "is_verified": current_user.is_verified
    }

    if current_user.tenant:
        profile_data["tenant"] = {
            "id": current_user.tenant.id,
            "name": current_user.tenant.name,
            "slug": current_user.tenant.slug,
            "branding": current_user.tenant.config_json
        }

    if current_user.student_profile:
        profile_data["student_profile"] = {
            "enrollment_id": current_user.student_profile.enrollment_id,
            "department": current_user.student_profile.department,
            "verification_status": current_user.student_profile.verification_status,
            "class_id": current_user.student_profile.class_id
        }

    return profile_data

@router.post("/refresh")
def refresh_access_token(payload: RefreshRequest, db: Session = Depends(get_db)):
    """Rotates refresh token into a new access token."""
    decoded = decode_token(payload.refresh_token)
    if decoded.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid token type: expected refresh token."
        )

    user_id = decoded.get("sub")
    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive.")

    token_payload = {
        "sub": user.id,
        "email": user.email,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "full_name": user.full_name
    }

    new_access = create_access_token(token_payload)
    new_refresh = create_refresh_token(token_payload)
    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in_seconds": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "tenant_id": user.tenant_id,
            "is_verified": user.is_verified,
        },
    }


class ChangeOwnPasswordRequest(BaseModel):
    current_password: str
    new_password: str


@router.post("/change-password")
def change_own_password(
    payload: ChangeOwnPasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Allows any authenticated user to change their own password cleanly."""
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect."
        )
    clean_new = payload.new_password.strip()
    if len(clean_new) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be at least 8 characters."
        )

    current_user.password_hash = hash_password(clean_new)
    db.commit()

    log_audit_action(
        db,
        action="auth.password_changed",
        actor_user=current_user,
        resource_type="user",
        resource_id=current_user.id,
        details_json={"email": current_user.email},
        request=request
    )
    return {"status": "success", "message": "Password updated successfully."}
