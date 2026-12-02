import json

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.config import settings
from app.database import Integration, Session

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
SCOPES = "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/calendar.events.owned"


def google_available():
    cfg = settings()
    return bool(cfg.google_client_id and cfg.google_client_secret and cfg.integration_key)


def get_grant(owner):
    if not google_available():
        return {}
    with Session() as db:
        row = db.scalar(select(Integration).where(Integration.owner_id == owner, Integration.provider == "google"))
        return json.loads(Fernet(settings().integration_key.encode()).decrypt(row.encrypted.encode())) if row else {}


def put_grant(owner, grant):
    encrypted = Fernet(settings().integration_key.encode()).encrypt(json.dumps(grant).encode()).decode()
    with Session.begin() as db:
        row = db.scalar(select(Integration).where(Integration.owner_id == owner, Integration.provider == "google"))
        if row is None:
            db.add(Integration(owner_id=owner, provider="google", encrypted=encrypted))
        else:
            row.encrypted = encrypted


async def google_exchange(parameters):
    cfg = settings()
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(GOOGLE_TOKEN, data={
            "client_id": cfg.google_client_id, "client_secret": cfg.google_client_secret, **parameters,
        })
        response.raise_for_status()
        return response.json()


async def google_token(owner, scope):
    grant = get_grant(owner)
    if not grant.get("refresh_token") or not any(item.endswith(scope) for item in grant.get("scope", "").split()):
        raise ValueError("Connect a Google account and grant the required permission in Settings.")
    token = await google_exchange({"grant_type": "refresh_token", "refresh_token": grant["refresh_token"]})
    return token["access_token"]
