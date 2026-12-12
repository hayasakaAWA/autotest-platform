"""接口依赖：认证。"""
from __future__ import annotations

from fastapi import Header, HTTPException, Query, status

from app.core.security import decode_token
from app.db.models import User
from app.db.session import db_session


def _extract(authorization: str | None) -> str | None:
    if not authorization:
        return None
    return authorization[7:] if authorization.lower().startswith("bearer ") else authorization


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    token = _extract(authorization)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "未登录或缺少令牌")
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期，请重新登录")
    return payload


def get_user_from_query(token: str | None = Query(default=None)) -> dict:
    """SSE / EventSource 不能自定义请求头，退化成 query 参数传 token。"""
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "缺少令牌")
    payload = decode_token(token)
    if not payload:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登录已过期")
    return payload


def require_admin(user: dict = None) -> dict:  # pragma: no cover - 简单占位
    return user or {}


def load_user(user_id: int) -> User | None:
    with db_session() as s:
        return s.query(User).filter(User.id == user_id).first()
