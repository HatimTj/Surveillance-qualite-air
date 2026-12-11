"""Initialisation : schema, comptes de demonstration, stations, jeu simule."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import SessionLocal, engine
from backend.app.models import Base, Role, Station
from backend.app.services.ingestion import reentrainer_detecteur
from backend.repositories import stations as repo_stations
from backend.repositories import users as repo_users

logger = logging.getLogger("airquality.bootstrap")

STATIONS_DEMO = [
    {
        "code": "STA-RBT-01",
        "nom": "Agdal - Avenue de France",
        "zone": "Rabat / Agdal",
        "latitude": 33.9935,
        "longitude": -6.8498,
        "etat": "active",
    },
    {
        "code": "STA-RBT-02",
        "nom": "Hassan - Gare ville",
        "zone": "Rabat / Hassan",
        "latitude": 34.0169,
        "longitude": -6.8355,
        "etat": "active",
    },
    {
        "code": "STA-RBT-03",
        "nom": "Hay Riad - Zone administrative",
        "zone": "Rabat / Hay Riad",
        "latitude": 33.9612,
        "longitude": -6.8679,
        "etat": "active",
    },
    {
        "code": "STA-TMR-01",
        "nom": "Témara - Périphérie sud",
        "zone": "Témara",
        "latitude": 33.9287,
        "longitude": -6.9063,
        "etat": "maintenance",
    },
]


def creer_schema() -> None:
    Base.metadata.create_all(bind=engine)


def _assurer_comptes(db: Session) -> None:
    if repo_users.get_by_username(db, settings.bootstrap_admin_username) is None:
        repo_users.create(
            db,
            settings.bootstrap_admin_username,
            settings.bootstrap_admin_password,
            Role.ADMINISTRATEUR.value,
        )
        logger.info("Compte administrateur de démonstration créé.")
    if repo_users.get_by_username(db, settings.bootstrap_operator_username) is None:
        repo_users.create(
            db,
            settings.bootstrap_operator_username,
            settings.bootstrap_operator_password,
            Role.OPERATEUR.value,
        )
        logger.info("Compte opérateur de démonstration créé.")


def _assurer_stations(db: Session) -> list[Station]:
    creees = []
    for donnees in STATIONS_DEMO:
        if repo_stations.get_by_code(db, donnees["code"]) is None:
            creees.append(repo_stations.creer(db, dict(donnees)))
    return creees


def initialiser(seed: bool | None = None) -> None:
    """Appelee au demarrage de l'API : idempotente."""
    creer_schema()
    doit_seed = settings.seed_demo_data if seed is None else seed
    with SessionLocal() as db:
        _assurer_comptes(db)
        if doit_seed:
            _assurer_stations(db)
        db.commit()
        info = reentrainer_detecteur(db)
        logger.info("Détecteur d'anomalies : %s", info)
