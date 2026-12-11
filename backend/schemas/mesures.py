"""Schemas de validation des mesures capteur.

La validation est faite cote serveur, en deux temps :
- Pydantic verifie types, bornes plausibles et coherence de l'horodatage (422).
- La couche service verifie l'existence de la station, les doublons (409) et
  declenche l'analyse intelligente.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.app.config import settings
from backend.ai.thresholds import CATALOGUE, POLLUANTS
from backend.schemas.common import Pagination


def _borne(cle: str, extremum: str) -> float:
    definition = CATALOGUE[cle]
    return definition.min_plausible if extremum == "min" else definition.max_plausible


class MesureEntrante(BaseModel):
    """Charge utile transmise par un capteur."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "horodatage": "2026-12-10T08:00:00Z",
                "temperature": 18.4,
                "humidite": 62.0,
                "pm25": 21.5,
                "pm10": 38.0,
                "no2": 27.3,
                "o3": 54.1,
                "co": 0.6,
            }
        },
    )

    station_code: str | None = Field(
        default=None,
        max_length=32,
        description="Optionnel. S'il est fourni, il doit correspondre à la station de la clé capteur.",
    )
    horodatage: datetime = Field(description="Date et heure de la mesure (ISO 8601, UTC recommande).")

    temperature: float | None = Field(default=None, ge=_borne("temperature", "min"), le=_borne("temperature", "max"))
    humidite: float | None = Field(default=None, ge=_borne("humidite", "min"), le=_borne("humidite", "max"))
    pm25: float | None = Field(default=None, ge=_borne("pm25", "min"), le=_borne("pm25", "max"))
    pm10: float | None = Field(default=None, ge=_borne("pm10", "min"), le=_borne("pm10", "max"))
    no2: float | None = Field(default=None, ge=_borne("no2", "min"), le=_borne("no2", "max"))
    o3: float | None = Field(default=None, ge=_borne("o3", "min"), le=_borne("o3", "max"))
    co: float | None = Field(default=None, ge=_borne("co", "min"), le=_borne("co", "max"))

    @field_validator("horodatage")
    @classmethod
    def _valider_horodatage(cls, valeur: datetime) -> datetime:
        if valeur.tzinfo is not None:
            valeur = valeur.astimezone(timezone.utc).replace(tzinfo=None)
        maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
        if valeur > maintenant + timedelta(minutes=settings.max_future_skew_minutes):
            raise ValueError(
                f"horodatage dans le futur (tolerance {settings.max_future_skew_minutes} min)"
            )
        if valeur < maintenant - timedelta(days=settings.max_past_age_days):
            raise ValueError(f"horodatage trop ancien (> {settings.max_past_age_days} jours)")
        return valeur

    @model_validator(mode="after")
    def _au_moins_un_indicateur(self) -> "MesureEntrante":
        indicateurs = ("temperature", "humidite", *POLLUANTS)
        if all(getattr(self, cle) is None for cle in indicateurs):
            raise ValueError(
                "au moins un indicateur doit être renseigne parmi : " + ", ".join(indicateurs)
            )
        if all(getattr(self, cle) is None for cle in POLLUANTS):
            raise ValueError(
                "au moins un indicateur de pollution doit être renseigne parmi : " + ", ".join(POLLUANTS)
            )
        return self

    def indicateurs(self) -> dict[str, float | None]:
        return {
            "temperature": self.temperature,
            "humidite": self.humidite,
            "pm25": self.pm25,
            "pm10": self.pm10,
            "no2": self.no2,
            "o3": self.o3,
            "co": self.co,
        }


class LotMesures(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "mesures": [
                    {
                        "horodatage": "2026-12-10T06:00:00Z",
                        "temperature": 16.2,
                        "humidite": 71.0,
                        "pm25": 12.4,
                        "pm10": 22.8,
                        "no2": 18.5,
                        "o3": 41.0,
                        "co": 0.45,
                    },
                    {
                        "horodatage": "2026-12-10T07:00:00Z",
                        "temperature": 17.1,
                        "humidite": 68.0,
                        "pm25": 19.7,
                        "pm10": 34.2,
                        "no2": 26.9,
                        "o3": 47.5,
                        "co": 0.61,
                    },
                ]
            }
        },
    )

    mesures: list[MesureEntrante] = Field(min_length=1, max_length=settings.max_batch_size)


class MesurePublique(BaseModel):
    id: int
    station_id: int
    station_code: str
    horodatage: datetime
    temperature: float | None
    humidite: float | None
    pm25: float | None
    pm10: float | None
    no2: float | None
    o3: float | None
    co: float | None
    aqi: int | None
    aqi_classe: str | None
    statut: str
    score_anomalie: float | None
    methode_anomalie: str | None
    details: dict[str, Any] | None
    created_at: datetime


class ResultatIngestion(BaseModel):
    mesure: MesurePublique
    depassements: list[dict[str, Any]]
    anomalie: dict[str, Any]
    alertes_creees: list[int]


class LigneRejetee(BaseModel):
    index: int
    horodatage: str
    code: str
    message: str


class ResultatLot(BaseModel):
    soumises: int
    acceptees: int
    rejetees: int
    ids_mesures: list[int]
    alertes_creees: list[int]
    erreurs: list[LigneRejetee]


class PageMesures(BaseModel):
    mesures: list[MesurePublique]
    pagination: Pagination
