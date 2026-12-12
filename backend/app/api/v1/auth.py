"""认证接口。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.core.security import create_token, verify_password
from app.db.models import User
from app.db.session import db_session
from app.schemas import LoginIn, LoginOut

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", response_model=LoginOut, summary="登录")
def login(payload: LoginIn) -> LoginOut:
    with db_session() as s:
        user = s.query(User).filter(User.username == payload.username).first()
        if not user or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "用户名或密码错误")
        if not user.enabled:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "账号已被禁用")
        token = create_token(user.id, user.username, user.role or "tester")
        info = {
            "id": user.id, "username": user.username,
            "real_name": user.real_name or user.username, "role": user.role or "tester",
        }
    return LoginOut(token=token, user=info)


@router.get("/me", summary="当前登录用户")
def me(user: dict = Depends(get_current_user)) -> dict:
    return {
        "id": user.get("uid"), "username": user.get("sub"),
        "role": user.get("role"), "real_name": user.get("sub"),
    }
