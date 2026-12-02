from datetime import timedelta
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.database import Memory, Session, User, now
from app.rag import embed, tokens
from app.security import contains_secret


def fingerprint(content):
    return sha256(" ".join(content.lower().split()).encode()).hexdigest()


def save(owner, category, content):
    if contains_secret(content):
        raise ValueError("Remove credentials before saving memory.")
    identity = fingerprint(content)
    with Session() as db:
        row = db.scalar(select(Memory).where(Memory.owner_id == owner, Memory.fingerprint == identity))
        if row and row.expires_at > now():
            return row
        user = db.get(User, owner)
        retention = user.preferences.get("retention_days", settings().memory_retention_days)
        if row is None:
            row = Memory(owner_id=owner, fingerprint=identity)
            db.add(row)
        row.category, row.content, row.expires_at = category, content, now() + timedelta(days=retention)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            row = db.scalar(select(Memory).where(Memory.owner_id == owner, Memory.fingerprint == identity))
            if row is None:
                raise
        return row


def serialize(row):
    return {"id": row.id, "category": row.category, "content": row.content, "created_at": row.created_at.isoformat() + "Z",
            "expires_at": row.expires_at.isoformat() + "Z"}


def retrieve(owner, query, limit=6):
    with Session() as db:
        rows = db.scalars(select(Memory).where(Memory.owner_id == owner, Memory.expires_at > now())
                         .order_by(Memory.created_at.desc()).limit(250)).all()
    if not rows:
        return []
    vectors = embed([query] + [row.content for row in rows])
    words = set(tokens(query))
    ranked = []
    for row, vector in zip(rows, vectors[1:], strict=True):
        score = 0.8 * sum(a * b for a, b in zip(vectors[0], vector, strict=True))
        score += 0.2 * len(words.intersection(tokens(row.content))) / max(len(words), 1)
        if score > 0.035:
            ranked.append((score, row))
    return [serialize(row) | {"score": round(score, 4)} for score, row in
            sorted(ranked, key=lambda pair: pair[0], reverse=True)[:limit]]
