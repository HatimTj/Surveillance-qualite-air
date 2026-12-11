"""Schemas transverses (enveloppe de reponse, pagination)."""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Enveloppe(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    message: str = "Opération réalisée"


class DetailErreur(BaseModel):
    code: str
    message: str
    details: list[Any] = Field(default_factory=list)


class EnveloppeErreur(BaseModel):
    success: bool = False
    error: DetailErreur


class Pagination(BaseModel):
    page: int
    taille_page: int
    total: int
    total_pages: int
