from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import jwt
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.entities import RolePermission, User, UserSession
from app.schemas.schemas import (
    AuthResponse,
    LoginRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    UserOut,
    UserRoleUpdateRequest,
)
from app.services.security import (
    ROLE_PERMISSIONS,
    create_access_token,
    get_current_user,
    hash_password,
    log_audit,
    oauth2_scheme,
    require_roles,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["Auth & Users"])
settings = get_settings()


@router.post("/auth/login", response_model=AuthResponse)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.lower()).first()
    if not user or not verify_password(body.password, user.hashed_password):
        log_audit(db, "LOGIN_FAILED", "auth", body.email, details={"reason": "bad_credentials"}, status_code=401, request=request)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    # Note: we authenticate against the user's persisted DB role; if demo@infrascan.test selects a demo role on login, allow switching role for Demo User only
    if body.role and user.email == "demo@infrascan.test" and body.role in ROLE_PERMISSIONS:
        user.role = body.role
        db.commit()
        db.refresh(user)

    token, _ = create_access_token(user, db, request)
    log_audit(db, "LOGIN_SUCCESS", "user", str(user.id), user=user, request=request)
    return AuthResponse(token=token, expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, user=UserOut.model_validate(user))


@router.post("/auth/token")
def oauth2_token(form_data: OAuth2PasswordRequestForm = Depends(), request: Request = None, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form_data.username.lower()).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password")
    token, _ = create_access_token(user, db, request)
    return {"access_token": token, "token_type": "bearer"}


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    user = User(
        name=body.name.strip(),
        email=email,
        hashed_password=hash_password(body.password),
        role=body.role,
        department=body.department.strip(),
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token, _ = create_access_token(user, db, request)
    log_audit(db, "USER_REGISTERED", "user", str(user.id), user=user, status_code=201, request=request)
    return AuthResponse(token=token, expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, user=UserOut.model_validate(user))


@router.post("/auth/logout")
def logout(request: Request, token: str | None = Depends(oauth2_scheme), current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if token:
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            jti = payload.get("jti")
            if jti:
                sess = db.query(UserSession).filter(UserSession.token_jti == jti).first()
                if sess:
                    sess.revoked = True
                    db.commit()
        except Exception:
            pass
    log_audit(db, "LOGOUT", "user", str(current.id), user=current, request=request)
    return {"ok": True}


@router.get("/auth/me", response_model=UserOut)
def get_me(current: User = Depends(get_current_user)):
    return UserOut.model_validate(current)


@router.patch("/auth/me", response_model=UserOut)
def update_me(body: ProfileUpdateRequest, request: Request, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        current.name = body.name.strip()
    if body.department is not None:
        current.department = body.department.strip()
    db.commit()
    db.refresh(current)
    log_audit(db, "PROFILE_UPDATED", "user", str(current.id), user=current, request=request)
    return UserOut.model_validate(current)


@router.post("/auth/change-password")
def change_password(body: PasswordChangeRequest, request: Request, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current_password, current.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    current.hashed_password = hash_password(body.new_password)
    db.commit()
    log_audit(db, "PASSWORD_CHANGED", "user", str(current.id), user=current, request=request)
    return {"ok": True, "message": "Password updated successfully."}


@router.get("/users", response_model=list[UserOut])
def list_users(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(User).order_by(User.id.asc()).all()
    return [UserOut.model_validate(u) for u in rows]


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    body: UserRoleUpdateRequest,
    request: Request,
    admin: User = Depends(require_roles("Administrator")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    target.role = body.role
    if body.is_active is not None:
        target.is_active = body.is_active
    db.commit()
    db.refresh(target)
    log_audit(db, "USER_ROLE_UPDATED", "user", str(target.id), user=admin, details={"role": body.role, "is_active": target.is_active}, request=request)
    return UserOut.model_validate(target)


@router.get("/roles")
def list_roles(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(RolePermission).all()
    grouped: dict[str, list[str]] = {r: [] for r in ROLE_PERMISSIONS}
    for row in rows:
        grouped.setdefault(row.role_name, []).append(row.permission_code)
    return [{"role": k, "permissions": v} for k, v in grouped.items()]
