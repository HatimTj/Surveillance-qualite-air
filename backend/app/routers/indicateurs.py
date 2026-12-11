"""Agregats, seuils, journal et sante du service."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.ai import thresholds
from backend.ai.anomaly import detecteur
from backend.app.config import settings
from backend.app.deps import exiger_administrateur, exiger_operateur, get_db, quota_api
from backend.app.errors import ApiError, ok
from backend.app.models import User
from backend.app.services.indicateurs import construire_indicateurs
from backend.app.services.ingestion import reentrainer_detecteur
from backend.repositories import journal as repo_journal
from backend.repositories import stations as repo_stations

router = APIRouter(prefix="/api/v1", tags=["Indicateurs"])


def _normaliser(valeur: datetime | None) -> datetime | None:
    if valeur is None:
        return None
    return valeur.astimezone(timezone.utc).replace(tzinfo=None) if valeur.tzinfo else valeur


@router.get("/indicateurs", summary="Agrégats du tableau de bord", dependencies=[Depends(quota_api)])
def indicateurs(
    station_code: str | None = Query(default=None, max_length=32),
    debut: datetime | None = Query(default=None),
    fin: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    station_id = None
    if station_code:
        station = repo_stations.get_by_code(db, station_code)
        if station is None:
            raise ApiError(404, "STATION_INCONNUE", f"Aucune station avec le code {station_code}.")
        station_id = station.id

    debut, fin = _normaliser(debut), _normaliser(fin)
    if debut and fin and debut > fin:
        raise ApiError(422, "PERIODE_INVALIDE", "La borne 'debut' est postérieure à la borne 'fin'.")

    return ok(construire_indicateurs(db, station_id, debut, fin), "Indicateurs calculés")


@router.get("/seuils", summary="Plages plausibles, seuils métier et unités")
def seuils() -> dict:
    return ok(
        {
            "indicateurs": thresholds.catalogue_public(),
            "classes_aqi": list(thresholds.CLASSES_AQI),
            "note": (
                "Plage plausible = validité physique de la donnée (rejet 422). Seuil métier = valeur sanitaire/réglementaire (fait certain). Anomalie statistique = écart au comportement habituel (estimation incertaine)."
            ),
        },
        "Référentiel des seuils",
    )


@router.get("/modele", summary="État du composant intelligent", dependencies=[Depends(quota_api)])
def etat_modele(_: User = Depends(exiger_operateur)) -> dict:
    return ok(detecteur.info(), "État du détecteur d'anomalies")


@router.post(
    "/modele/reentrainer",
    summary="Réentraîner le détecteur sur l'historique (administrateur)",
    dependencies=[Depends(quota_api)],
)
def reentrainer(
    db: Session = Depends(get_db),
    administrateur: User = Depends(exiger_administrateur),
) -> dict:
    resultat = reentrainer_detecteur(db)
    repo_journal.tracer(
        db,
        acteur=administrateur.username,
        action="reentrainement_modele",
        resultat="succes",
        detail=f"n={resultat.get('n_echantillons')}",
    )
    db.commit()
    return ok(resultat, "Réentraînement termine")


@router.get("/journal", summary="Journal des opérations sensibles (administrateur)", dependencies=[Depends(quota_api)])
def journal(
    limite: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
    _: User = Depends(exiger_administrateur),
) -> dict:
    entrees = [
        {
            "horodatage": e.horodatage,
            "acteur": e.acteur,
            "action": e.action,
            "ressource": e.ressource,
            "resultat": e.resultat,
            "detail": e.detail,
        }
        for e in repo_journal.recents(db, limite)
    ]
    return ok(entrees, f"{len(entrees)} entree(s)")


@router.get("/sante", summary="Sonde de disponibilité")
def sante(db: Session = Depends(get_db)) -> dict:
    from sqlalchemy import text

    try:
        db.execute(text("SELECT 1"))
        base = "disponible"
    except Exception:  # pragma: no cover
        base = "indisponible"
    return ok(
        {
            "application": settings.app_name,
            "version": settings.app_version,
            "environnement": settings.environment,
            "base_de_donnees": base,
            "service_ia": "disponible" if detecteur.est_entraine else "mode dégradé (repli statistique)",
        },
        "Service opérationnel",
    )
