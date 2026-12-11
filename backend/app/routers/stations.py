"""Gestion des stations et de leurs cles capteur."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.deps import exiger_administrateur, exiger_operateur, get_db, quota_api
from backend.app.errors import ApiError, ok
from backend.app.models import User
from backend.repositories import journal as repo_journal
from backend.repositories import stations as repo_stations
from backend.schemas.common import Enveloppe
from backend.schemas.stations import (
    CleCapteurCreee,
    CleCapteurPublique,
    CleRevoquee,
    CreationCleCapteur,
    CreationStation,
    MiseAJourStation,
    StationPublique,
)

router = APIRouter(prefix="/api/v1/stations", tags=["Stations"], dependencies=[Depends(quota_api)])


def _public(station) -> dict:
    return {
        "id": station.id,
        "code": station.code,
        "nom": station.nom,
        "zone": station.zone,
        "latitude": station.latitude,
        "longitude": station.longitude,
        "etat": station.etat,
        "created_at": station.created_at,
    }


@router.get("", summary="Lister les stations", response_model=Enveloppe[list[StationPublique]])
def lister(
    etat: str | None = Query(default=None, pattern="^(active|maintenance|inactive)$"),
    zone: str | None = Query(default=None, max_length=128),
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    stations = [_public(s) for s in repo_stations.lister(db, etat, zone)]
    return ok(stations, f"{len(stations)} station(s)")


@router.get("/{code}", summary="Consulter une station", response_model=Enveloppe[StationPublique])
def consulter(
    code: str,
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    station = repo_stations.get_by_code(db, code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {code}.")
    return ok(_public(station), "Station récupérée")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Créer une station (administrateur)",
    response_model=Enveloppe[StationPublique],
)
def creer(
    donnees: CreationStation,
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    if repo_stations.get_by_code(db, donnees.code) is not None:
        raise ApiError(409, "STATION_EXISTANTE", f"La station {donnees.code} existe déjà.")
    station = repo_stations.creer(db, donnees.model_dump())
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="creation_station",
        resultat="succes",
        ressource=f"station:{station.code}",
    )
    db.commit()
    return ok(_public(station), "Station créée")


@router.patch(
    "/{code}",
    summary="Modifier une station (administrateur)",
    response_model=Enveloppe[StationPublique],
)
def modifier(
    code: str,
    donnees: MiseAJourStation,
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    station = repo_stations.get_by_code(db, code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {code}.")
    champs = donnees.model_dump(exclude_unset=True, exclude_none=True)
    if not champs:
        raise ApiError(422, "AUCUNE_MODIFICATION", "Aucun champ modifiable n'a été fourni.")
    for cle, valeur in champs.items():
        setattr(station, cle, valeur)
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="modification_station",
        resultat="succes",
        ressource=f"station:{station.code}",
        detail=",".join(sorted(champs)),
    )
    db.commit()
    return ok(_public(station), "Station mise à jour")


# --------------------------------------------------------------------------- #
# Cles capteur
# --------------------------------------------------------------------------- #
@router.post(
    "/{code}/cles",
    status_code=status.HTTP_201_CREATED,
    summary="Émettre une clé capteur (administrateur)",
    response_model=Enveloppe[CleCapteurCreee],
)
def creer_cle(
    code: str,
    donnees: CreationCleCapteur,
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    station = repo_stations.get_by_code(db, code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {code}.")
    cle, cle_claire = repo_stations.creer_cle(db, station, donnees.libelle)
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="emission_cle_capteur",
        resultat="succes",
        ressource=f"station:{station.code}",
        detail=f"prefixe={cle.prefixe}",
    )
    db.commit()
    return ok(
        {
            "id": cle.id,
            "station_code": station.code,
            "libelle": cle.libelle,
            "prefixe": cle.prefixe,
            "cle": cle_claire,
        },
        "Clé créée. Conservez-la : seule son empreinte SHA-256 est stockée.",
    )


@router.get(
    "/{code}/cles",
    summary="Lister les clés d'une station (administrateur)",
    response_model=Enveloppe[list[CleCapteurPublique]],
)
def lister_cles(
    code: str,
    db: Session = Depends(get_db),
    _: User = Depends(exiger_administrateur),
) -> dict:
    station = repo_stations.get_by_code(db, code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {code}.")
    cles = [
        {
            "id": c.id,
            "libelle": c.libelle,
            "prefixe": c.prefixe,
            "actif": c.actif,
            "created_at": c.created_at,
            "derniere_utilisation": c.derniere_utilisation,
        }
        for c in repo_stations.lister_cles(db, station)
    ]
    return ok(cles, f"{len(cles)} clé(s)")


@router.delete(
    "/{code}/cles/{cle_id}",
    summary="Révoquer une clé capteur (administrateur)",
    response_model=Enveloppe[CleRevoquee],
)
def revoquer_cle(
    code: str,
    cle_id: int,
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    station = repo_stations.get_by_code(db, code)
    if station is None:
        raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {code}.")
    cible = next((c for c in repo_stations.lister_cles(db, station) if c.id == cle_id), None)
    if cible is None:
        raise ApiError(404, "CLE_INCONNUE", "Cette clé n'existe pas pour cette station.")
    if not cible.actif:
        raise ApiError(409, "CLE_DEJA_REVOQUEE", "Cette clé est déjà révoquée.")
    cible.actif = False
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="revocation_cle_capteur",
        resultat="succes",
        ressource=f"station:{station.code}",
        detail=f"prefixe={cible.prefixe}",
    )
    db.commit()
    return ok({"id": cible.id, "actif": cible.actif}, "Clé révoquée")
