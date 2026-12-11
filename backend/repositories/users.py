"""Acces aux comptes utilisateurs."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Role, User
from backend.app.security import hash_password


def get_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == username))


def create(db: Session, username: str, password: str, role: str = Role.OPERATEUR.value) -> User:
    user = User(username=username, password_hash=hash_password(password), role=role, actif=True)
    db.add(user)
    db.flush()
    return user


def list_all(db: Session) -> list[User]:
    return list(db.scalars(select(User).order_by(User.username)))
