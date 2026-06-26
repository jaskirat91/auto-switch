"""
auth.py — Authentication router.

Endpoints:
  POST /auth/login           → Exchange credentials for JWT
  POST /auth/change-password → Update admin password (requires valid JWT)
"""

import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import ChangePasswordRequest, LoginRequest, TokenResponse
from app.services.auth_service import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Obtain JWT access token",
    description="Exchange admin credentials for a Bearer JWT token valid for 24 hours.",
)
def login(request: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Validate credentials and return a JWT access token."""
    user = db.query(User).filter(User.username == request.username).first()

    if not user or not verify_password(request.password, user.hashed_password):
        logger.warning("[AUTH] Failed login attempt for username '%s'", request.username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(data={"sub": user.username})
    logger.info("[AUTH] Successful login for '%s'", user.username)
    return TokenResponse(access_token=token)


@router.post(
    "/change-password",
    summary="Change admin password",
    description="Update the admin password. Requires a valid JWT and the current password.",
)
def change_password(
    request: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Change the admin password after verifying the current one."""
    if not verify_password(request.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.hashed_password = hash_password(request.new_password)
    db.commit()
    logger.info("[AUTH] Password changed for user '%s'", current_user.username)
    return {"message": "Password updated successfully"}
