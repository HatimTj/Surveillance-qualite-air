"""Schemas d'authentification."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DemandeConnexion(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"username": "operateur", "password": "Opérateur#2026"}})

    username: str = Field(min_length=1, max_length=64)
    # Aucune contrainte de longueur a la connexion : la politique de mot de passe
    # ne s'applique qu'a la creation. Sinon un mot de passe court renverrait 422
    # (donnee invalide) au lieu de 401 (identifiants incorrects), ce qui
    # renseignerait un attaquant sur la politique en place.
    password: str = Field(min_length=1, max_length=256)


class Jeton(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    username: str


class Profil(BaseModel):
    username: str
    role: str
    actif: bool
    # Renseigne uniquement par le listing des comptes (administrateur).
    created_at: datetime | None = None


class CreationUtilisateur(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    password: str = Field(min_length=8, max_length=256)
    role: str = Field(pattern="^(operateur|administrateur)$")
