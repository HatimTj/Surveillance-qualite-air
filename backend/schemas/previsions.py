"""Schemas de prevision."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from backend.ai.thresholds import INDICATEURS


class DemandePrevision(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": {"station_code": "STA-RBT-01", "indicateur": "pm25", "horizon_heures": 12}},
    )

    station_code: str = Field(min_length=1, max_length=32)
    indicateur: str = Field(default="pm25")
    horizon_heures: int = Field(default=12, ge=1, le=72)

    @classmethod
    def indicateurs_autorises(cls) -> tuple[str, ...]:
        return INDICATEURS


class ReponsePrevision(BaseModel):
    station_code: str
    indicateur: str
    unite: str
    horizon_heures: int
    methode: str
    fiabilite: str
    previsions: list[dict[str, Any]]
    metriques: dict[str, Any]
    limites: list[str]
