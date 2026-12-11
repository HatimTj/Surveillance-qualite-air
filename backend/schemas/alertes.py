"""Schemas des alertes."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.common import Pagination


class AlertePublique(BaseModel):
    id: int
    station_id: int
    station_code: str
    mesure_id: int | None
    type: str
    severite: str
    indicateur: str
    valeur: float | None
    seuil: float | None
    unite: str | None
    message: str
    statut: str
    occurrences: int
    created_at: datetime
    derniere_occurrence: datetime
    acquittee_par: str | None
    acquittee_le: datetime | None
    cloturee_par: str | None
    cloturee_le: datetime | None
    commentaire: str | None


class PageAlertes(BaseModel):
    alertes: list[AlertePublique]
    pagination: Pagination


class ActionAlerte(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": {"action": "acquitter", "commentaire": "Vérification capteur planifiee"}},
    )

    action: Literal["acquitter", "cloturer"]
    commentaire: str | None = Field(default=None, max_length=1000)
