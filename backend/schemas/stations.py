"""Schemas des stations et des cles capteur."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CreationStation(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "code": "STA-RBT-01",
                "nom": "Agdal - Avenue de France",
                "zone": "Rabat / Agdal",
                "latitude": 33.9935,
                "longitude": -6.8498,
                "etat": "active",
            }
        }
    )

    code: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    nom: str = Field(min_length=2, max_length=128)
    zone: str = Field(min_length=2, max_length=128)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    etat: str = Field(default="active", pattern="^(active|maintenance|inactive)$")


class MiseAJourStation(BaseModel):
    nom: str | None = Field(default=None, min_length=2, max_length=128)
    zone: str | None = Field(default=None, min_length=2, max_length=128)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    etat: str | None = Field(default=None, pattern="^(active|maintenance|inactive)$")


class StationPublique(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    nom: str
    zone: str
    latitude: float | None
    longitude: float | None
    etat: str
    created_at: datetime


class CreationCleCapteur(BaseModel):
    libelle: str = Field(min_length=2, max_length=128)


class CleCapteurCreee(BaseModel):
    id: int
    station_code: str
    libelle: str
    prefixe: str
    cle: str = Field(description="Valeur en clair affichée une seule fois : la base ne stocke qu'un hachage SHA-256.")


class CleRevoquee(BaseModel):
    id: int
    actif: bool


class CleCapteurPublique(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    libelle: str
    prefixe: str
    actif: bool
    created_at: datetime
    derniere_utilisation: datetime | None
