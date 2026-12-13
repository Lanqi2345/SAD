from collections import OrderedDict
from datetime import timedelta
from hashlib import sha256
import secrets
from threading import Lock
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pwdlib import PasswordHash
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.core.config import COOKIE_SECURE
from app.models import SessionToken, User, now
from app.repositories.db import session
from app.schemas import AccountView, Credentials, Profile, Register

router = APIRouter()
COOKIE = "tripwise_session"
GUEST_DOMAIN = "@browser.tripwise.invalid"
PASSWORD = PasswordHash.recommended()
DUMMY_HASH = PASSWORD.hash("tripwise-placeholder-for-unknown-account")
_attempts = OrderedDict()
_lock = Lock()


def rate_limit(request, action, maximum, interval):
    key = (request.client.host if request.client else "unknown", action)
    with _lock:
        stamp = time.monotonic()
        values = [value for value in _attempts.get(key, []) if value > stamp - interval]
        if len(values) >= maximum:
            raise HTTPException(429, "操作过于频繁")
        _attempts[key] = [*values, stamp]
        _attempts.move_to_end(key)
        if len(_attempts) > 2048:
            _attempts.popitem(last=False)


def token_digest(token):
    return sha256(token.encode()).hexdigest()


def signed_in(request: Request, db=Depends(session)):
    token = request.cookies.get(COOKIE)
    record = db.get(SessionToken, token_digest(token)) if token and len(token) <= 100 else None
    if not record or record.expires_at <= now():
        raise HTTPException(401, "请先登录")
    user = db.get(User, record.user_id)
    if not user or not user.active:
        raise HTTPException(401, "账号不可用")
    return user


def admin(user=Depends(signed_in)):
    if not user.admin:
        raise HTTPException(403, "需要管理员权限")
    return user


def profile(user):
    return dict(id=user.id, email=user.email, nickname=user.nickname, preferences=user.preferences,
                admin=user.admin)


def establish(db, user, response, request, days=7):
    previous = request.cookies.get(COOKIE)
    if previous:
        db.execute(delete(SessionToken).where(SessionToken.digest == token_digest(previous)))
    token = secrets.token_urlsafe(32)
    db.add(SessionToken(digest=token_digest(token), user_id=user.id, expires_at=now() + timedelta(days=days)))
    db.commit()
    response.set_cookie(COOKIE, token, httponly=True, secure=COOKIE_SECURE, samesite="strict", max_age=days * 86400)
    return profile(user)


@router.post("/auth/browser", response_model=AccountView)
def browser_profile(request: Request, response: Response, db=Depends(session)):
    try:
        return profile(signed_in(request, db))
    except HTTPException as error:
        if error.status_code != 401:
            raise
    rate_limit(request, "browser_profile", 20, 60)
    user = User(email=secrets.token_hex(16) + GUEST_DOMAIN, nickname="旅行者", password_hash=DUMMY_HASH)
    db.add(user)
    db.flush()
    return establish(db, user, response, request, days=365)


@router.post("/auth/register", status_code=201, response_model=AccountView)
def register(data: Register, request: Request, response: Response, db=Depends(session)):
    rate_limit(request, "register", 5, 60)
    if data.email.lower().endswith(GUEST_DOMAIN):
        raise HTTPException(422, "该邮箱域名不可用于注册")
    user = User(email=data.email.lower(), nickname=data.nickname, password_hash=PASSWORD.hash(data.password))
    db.add(user)
    try:
        db.flush()
        return establish(db, user, response, request)
    except IntegrityError:
        raise HTTPException(409, "该邮箱已注册") from None


@router.post("/auth/login", response_model=AccountView)
def login(data: Credentials, request: Request, response: Response, db=Depends(session)):
    rate_limit(request, "login", 12, 60)
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    valid = PASSWORD.verify(data.password, user.password_hash if user else DUMMY_HASH)
    if not user or not user.active or not valid or user.email.endswith(GUEST_DOMAIN):
        raise HTTPException(401, "邮箱或密码不正确，或账号不可用")
    return establish(db, user, response, request)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db=Depends(session)):
    token = request.cookies.get(COOKIE)
    if token:
        db.execute(delete(SessionToken).where(SessionToken.digest == token_digest(token)))
        db.commit()
    response.delete_cookie(COOKIE, secure=COOKIE_SECURE, httponly=True, samesite="strict")


@router.get("/me", response_model=AccountView)
def me(user=Depends(signed_in)):
    return profile(user)


@router.put("/me", response_model=AccountView)
def update_me(data: Profile, user=Depends(signed_in), db=Depends(session)):
    user.nickname = data.nickname
    user.preferences = data.preferences.model_dump(mode="json")
    db.commit()
    return profile(user)

