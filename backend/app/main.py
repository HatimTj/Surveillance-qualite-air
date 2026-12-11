"""Point d'entree de l'API REST.

Lancement : uvicorn backend.app.main:app --reload
Documentation interactive : http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.config import settings
from backend.app.errors import ok, register_exception_handlers
from backend.app.routers import alertes, auth, indicateurs, mesures, previsions, stations
from backend.app.services.bootstrap import initialiser
from backend.schemas.common import EnveloppeErreur

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("airquality")

DESCRIPTION = """
Plateforme de collecte, validation, analyse et visualisation de mesures de
qualité de l'air provenant de capteurs simulés.

**Authentification**
* Comptes humains (opérateur / administrateur) : `POST /api/v1/auth/login` puis en-tête `Authorization: Bearer <jeton>`.
* Capteurs : en-tête `X-API-Key` contenant une clé propre à la station.

**Lecture des résultats du service intelligent**

Le système distingue trois notions :
1. *plage plausible* - validité physique de la donnée (rejet en 422) ;
2. *seuil métier* - dépassement réglementaire ou sanitaire, calcule par règle (fait certain) ;
3. *anomalie statistique* - écart au comportement habituel de la station, estime par un modèle
   (résultat incertain, accompagne d'un score, d'un niveau de confiance et de ses limites).

Un score de confiance n'est jamais une certitude : les alertes d'anomalie demandent une vérification humaine.
"""


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initialisation de la plateforme (%s)...", settings.environment)
    initialiser()
    yield
    logger.info("Arrêt de la plateforme.")


# Toute erreur suit la meme enveloppe : on la declare une fois pour que la
# documentation OpenAPI montre sa forme sur chaque endpoint.
REPONSES_ERREUR = {
    code: {"model": EnveloppeErreur, "description": description}
    for code, description in {
        400: "Requête mal formée",
        401: "Authentification absente, invalide ou expirée",
        403: "Authentifié mais non autorise",
        404: "Ressource inexistante",
        409: "Conflit : doublon, code déjà pris ou transition interdite",
        422: "Données non conformes aux règles de validation",
        429: "Quota ou limite de débit dépassé",
        500: "Erreur interne",
    }.items()
}

app = FastAPI(
    title=settings.app_name,
    description=DESCRIPTION,
    version=settings.app_version,
    lifespan=lifespan,
    responses=REPONSES_ERREUR,
    contact={"name": "Groupe 5 - Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui"},
    license_info={"name": "Usage pédagogique - EMSI Rabat"},
    openapi_tags=[
        {"name": "Authentification", "description": "Jetons JWT et gestion des comptes."},
        {"name": "Stations", "description": "Stations de mesure et clés capteur."},
        {"name": "Mesures", "description": "Collecte, validation et consultation des mesures."},
        {"name": "Alertes", "description": "Cycle de vie des alertes de seuil et d'anomalie."},
        {"name": "Prévisions", "description": "Prévision à court terme d'un indicateur."},
        {"name": "Indicateurs", "description": "Agrégats, référentiel de seuils, journal et santé."},
    ],
)

# L'interface Streamlit s'execute sur un autre port : CORS restreint au local.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8501",
        "http://127.0.0.1:8501",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)

register_exception_handlers(app)

app.include_router(auth.router)
app.include_router(stations.router)
app.include_router(mesures.router)
app.include_router(alertes.router)
app.include_router(previsions.router)
app.include_router(indicateurs.router)


@app.get("/", tags=["Indicateurs"], summary="Racine de l'API")
def racine() -> dict:
    return ok(
        {
            "application": settings.app_name,
            "version": settings.app_version,
            "documentation": "/docs",
            "openapi": "/openapi.json",
            "sante": "/api/v1/sante",
        },
        "API opérationnelle",
    )
