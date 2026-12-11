"""Journalisation des operations sensibles.

Regle de securite : aucun secret, mot de passe, cle ou jeton n'est enregistre.
Seuls le prefixe d'une cle et des identifiants fonctionnels sont tracas.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import JournalAcces

_INTERDITS = ("password", "secret", "token", "authorization", "api_key", "cle")


def _assainir(detail: str | None) -> str | None:
    if not detail:
        return None
    minuscule = detail.lower()
    if any(mot in minuscule for mot in _INTERDITS):
        return "[détail masqué : contenu potentiellement sensible]"
    return detail[:1000]


def tracer(
    db: Session,
    acteur: str,
    action: str,
    resultat: str,
    ressource: str | None = None,
    detail: str | None = None,
) -> None:
    db.add(
        JournalAcces(
            acteur=acteur[:96],
            action=action[:64],
            resultat=resultat[:32],
            ressource=ressource[:128] if ressource else None,
            detail=_assainir(detail),
        )
    )


def recents(db: Session, limite: int = 100) -> list[JournalAcces]:
    return list(
        db.scalars(select(JournalAcces).order_by(JournalAcces.horodatage.desc()).limit(limite))
    )
