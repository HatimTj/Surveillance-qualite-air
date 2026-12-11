"""Authentification, hachage, roles et cles capteur.

- Comptes humains : JWT (operateur / administrateur).
- Capteurs        : cle d'API dediee (header X-API-Key), stockee hachee.
Les mots de passe sont haches avec PBKDF2-HMAC-SHA256 (jamais en clair).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from backend.app.config import settings

_PBKDF2_ROUNDS = 240_000
_PBKDF2_ALGO = "pbkdf2_sha256"


# --------------------------------------------------------------------------- #
# Mots de passe
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), _PBKDF2_ROUNDS)
    return f"{_PBKDF2_ALGO}${_PBKDF2_ROUNDS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt, expected = stored.split("$")
        if algo != _PBKDF2_ALGO:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), expected)


# --------------------------------------------------------------------------- #
# Jetons JWT
# --------------------------------------------------------------------------- #
def create_access_token(subject: str, role: str, expires_minutes: int | None = None) -> tuple[str, int]:
    minutes = expires_minutes or settings.access_token_expire_minutes
    expire = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    payload = {
        "sub": subject,
        "role": role,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "typ": "access",
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, minutes * 60


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None
    if payload.get("typ") != "access" or not payload.get("sub"):
        return None
    return payload


# --------------------------------------------------------------------------- #
# Cles capteur
# --------------------------------------------------------------------------- #
KEY_PREFIX_LENGTH = 12


def generate_sensor_key(station_code: str) -> tuple[str, str, str]:
    """Retourne (cle_en_clair, identifiant_public, hash).

    La cle en clair n'est jamais stockee. L'identifiant public ("prefixe") est
    derive du HACHAGE, et non d'une tranche de la cle : la base ne contient
    donc aucun fragment du secret, meme partiel. Il sert uniquement a designer
    la cle dans les journaux et les compteurs de quota.
    """
    secret = secrets.token_urlsafe(32)
    raw = f"aqs_{station_code.lower()}_{secret}"
    empreinte = hash_sensor_key(raw)
    return raw, empreinte[:KEY_PREFIX_LENGTH], empreinte


def hash_sensor_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)
