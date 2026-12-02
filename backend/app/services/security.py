from __future__ import annotations
import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
import bcrypt
from sqlalchemy.orm import Session
from app.config import get_settings
from app.database import get_db
from app.models.entities import AuditLog, User, UserSession

settings = get_settings()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "Civil Engineer": {
        "assets:read", "inspections:read", "inspections:review",
        "images:upload", "analysis:run", "analysis:read",
        "reports:read", "reports:export", "history:read", "map:read",
        "maintenance:read", "notifications:read", "models:read",
    },
    "Infrastructure Inspector": {
        "assets:read", "inspections:read", "inspections:create",
        "images:upload", "analysis:run", "analysis:read",
        "reports:read", "history:read", "map:read", "notifications:read",
    },
    "Maintenance Engineer": {
        "assets:read", "assets:write", "inspections:read",
        "maintenance:read", "maintenance:write", "workorders:write",
        "reports:read", "history:read", "map:read", "notifications:read",
    },
    "Infrastructure Manager": {
        "assets:read", "assets:write", "inspections:read", "inspections:create",
        "maintenance:read", "maintenance:write", "reports:read", "reports:export",
        "history:read", "map:read", "notifications:read", "models:read",
    },
    "Administrator": {
        "*",
    },
}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_access_token(user: User, db: Session, request: Optional[Request] = None) -> tuple[str, str]:
    jti = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "name": user.name,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    session = UserSession(
        user_id=user.id,
        token_jti=jti,
        expires_at=expires,
        revoked=False,
        ip_address=(request.client.host if request and request.client else ""),
        user_agent=(request.headers.get("user-agent", "")[:250] if request else ""),
    )
    db.add(session)
    db.commit()
    return token, jti


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = int(payload.get("sub", "0"))
        jti = payload.get("jti", "")
    except (JWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")

    session = db.query(UserSession).filter(UserSession.token_jti == jti).first()
    if session and session.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or unknown user.")
    return user


def has_permission(role: str, perm: str) -> bool:
    perms = ROLE_PERMISSIONS.get(role, set())
    return "*" in perms or perm in perms


def require_permission(perm: str) -> Callable:
    def _dep(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, perm):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' lacks permission '{perm}'.",
            )
        return user
    return _dep


def require_roles(*roles: str) -> Callable:
    def _dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles and user.role != "Administrator":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access restricted to roles: {', '.join(roles)}.",
            )
        return user
    return _dep


def log_audit(
    db: Session,
    action: str,
    resource_type: str = "",
    resource_id: str = "",
    user: Optional[User] = None,
    details: Optional[dict] = None,
    status_code: int = 200,
    request: Optional[Request] = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        user_email=user.email if user else "",
        user_role=user.role if user else "",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        details=details or {},
        status_code=status_code,
        ip_address=(request.client.host if request and request.client else ""),
    )
    db.add(entry)
    db.commit()
