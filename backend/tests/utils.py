"""Fonctions utilitaires pour les tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone


def instant(decalage_heures: float = 0.0) -> datetime:
    """Horodatage UTC naif, arrondi a la minute, decale dans le passe."""
    base = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
    return base - timedelta(hours=decalage_heures)


def mesure_nominale(horodatage: datetime | None = None, **remplacements) -> dict:
    """Mesure valide et bien en dessous des seuils d'alerte."""
    charge = {
        "horodatage": (horodatage or instant(1)).isoformat() + "Z",
        "temperature": 18.5,
        "humidite": 61.0,
        "pm25": 9.0,
        "pm10": 17.0,
        "no2": 14.0,
        "o3": 48.0,
        "co": 0.42,
    }
    charge.update(remplacements)
    return charge


def poster_mesure(client, entetes, horodatage=None, **remplacements):
    return client.post(
        "/api/v1/mesures", headers=entetes, json=mesure_nominale(horodatage, **remplacements)
    )
