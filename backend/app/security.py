import hashlib
import hmac
import json
import re
from datetime import timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.config import settings
from app.database import Quota, Session, User, now

passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
dummy_password_hash = passwords.hash("unregistered-account-dummy-secret")
SECRET_PATTERN = re.compile(
    r"(?i)(?:-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-[a-z0-9_-]{16,}|gh[pousr]_[a-z0-9]{20,}|"
    r"akia[a-z0-9]{16}|AIza[a-z0-9_-]{30,}|(?:password|api[_ -]?key|secret|access[_ -]?token)\s*[:=]\s*[\x22\x27]?[\w/+@!.-]{7,}))"
)
COOKIE = "nexus_session"


def redact(value):
    if isinstance(value, str):
        return SECRET_PATTERN.sub("[redacted]", value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    return value


def contains_secret(value):
    return value != redact(value)


def digest(*parts):
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hmac.new(settings().secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()


def issue(user, minutes):
    return jwt.encode(
        {"sub": user.id, "iss": "nexus-ai", "exp": now() + timedelta(minutes=minutes)},
        settings().secret_key, algorithm="HS256",
    )


def authenticate(request: Request):
    token = request.cookies.get(COOKIE)
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        token = authorization[7:]
    if not token:
        raise HTTPException(401, "Sign in to use the workspace.")
    try:
        claims = jwt.decode(token, settings().secret_key, algorithms=["HS256"], issuer="nexus-ai",
                            options={"require": ["exp", "sub", "iss"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Your session expired. Sign in again.") from None
    with Session() as db:
        user = db.get(User, claims["sub"])
        if user is None:
            raise HTTPException(401, "Session account is unavailable.")
        return user


def verify_password(user, candidate):
    try:
        verified = passwords.verify(user.password_hash if user and not user.demo else dummy_password_hash, candidate)
    except (VerificationError, ValueError):
        verified = False
    return bool(user and not user.demo and verified)


def quota(bucket, subject, limit, seconds):
    epoch = int(now().replace(tzinfo=timezone.utc).timestamp())
    slot = epoch // seconds
    key = digest("quota", bucket, subject, slot)
    insert = postgres_insert if settings().postgres else sqlite_insert
    statement = insert(Quota).values(key=key, count=1, expires_at=now() + timedelta(seconds=seconds))
    statement = statement.on_conflict_do_update(
        index_elements=[Quota.key], set_={"count": Quota.count + 1}, where=Quota.count < limit,
    ).returning(Quota.count)
    with Session.begin() as db:
        if db.execute(statement).scalar_one_or_none() is None:
            raise HTTPException(429, "Usage limit reached. Try again after the current limit window.")
