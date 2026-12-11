"""Cycle de vie des alertes : ouverte -> acquittee -> cloturee."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.deps import exiger_operateur, get_db, quota_api
from backend.app.errors import ApiError, ok
from backend.app.models import StatutAlerte, User, utcnow
from backend.app.services.ingestion import alerte_publique
from backend.repositories import alertes as repo_alertes
from backend.repositories import journal as repo_journal
from backend.repositories import stations as repo_stations
from backend.schemas.alertes import ActionAlerte, AlertePublique, PageAlertes
from backend.schemas.common import Enveloppe

router = APIRouter(prefix="/api/v1/alertes", tags=["Alertes"], dependencies=[Depends(quota_api)])

# Transitions autorisees : toute autre combinaison renvoie 409.
TRANSITIONS = {
    StatutAlerte.OUVERTE.value: {"acquitter", "cloturer"},
    StatutAlerte.ACQUITTEE.value: {"cloturer"},
    StatutAlerte.CLOTUREE.value: set(),
}


def _normaliser(valeur: datetime | None) -> datetime | None:
    if valeur is None:
        return None
    return valeur.astimezone(timezone.utc).replace(tzinfo=None) if valeur.tzinfo else valeur


@router.get("", summary="Lister les alertes", response_model=Enveloppe[PageAlertes])
def lister(
    station_code: str | None = Query(default=None, max_length=32),
    statut: str | None = Query(default=None, pattern="^(ouverte|acquittee|cloturee)$"),
    severite: str | None = Query(default=None, pattern="^(information|alerte|critique)$"),
    type_alerte: str | None = Query(default=None, alias="type", pattern="^(seuil|anomalie)$"),
    debut: datetime | None = Query(default=None),
    fin: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    taille_page: int = Query(default=50, ge=1, le=500),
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

    lignes, total = repo_alertes.rechercher(
        db, station_id, statut, severite, type_alerte, debut, fin, page, taille_page
    )
    return ok(
        {
            "alertes": [alerte_publique(a) for a in lignes],
            "pagination": {
                "page": page,
                "taille_page": taille_page,
                "total": total,
                "total_pages": (total + taille_page - 1) // taille_page if total else 0,
            },
        },
        f"{len(lignes)} alerte(s) sur {total}",
    )


@router.get(
    "/{alerte_id}", summary="Consulter une alerte", response_model=Enveloppe[AlertePublique]
)
def consulter(
    alerte_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(exiger_operateur),
) -> dict:
    alerte = repo_alertes.get_by_id(db, alerte_id)
    if alerte is None:
        raise ApiError(404, "ALERTE_INCONNUE", f"Aucune alerte avec l'identifiant {alerte_id}.")
    return ok(alerte_publique(alerte), "Alerte récupérée")


@router.patch(
    "/{alerte_id}",
    summary="Acquitter ou clôturer une alerte",
    response_model=Enveloppe[AlertePublique],
)
def traiter(
    alerte_id: int,
    action: ActionAlerte,
    db: Session = Depends(get_db),
    utilisateur: User = Depends(exiger_operateur),
) -> dict:
    alerte = repo_alertes.get_by_id(db, alerte_id)
    if alerte is None:
        raise ApiError(404, "ALERTE_INCONNUE", f"Aucune alerte avec l'identifiant {alerte_id}.")

    if action.action not in TRANSITIONS[alerte.statut]:
        raise ApiError(
            409,
            "TRANSITION_INTERDITE",
            f"Action '{action.action}' impossible sur une alerte au statut '{alerte.statut}'.",
            [{"statut_actuel": alerte.statut, "actions_possibles": sorted(TRANSITIONS[alerte.statut])}],
        )

    maintenant = utcnow()
    if action.action == "acquitter":
        alerte.statut = StatutAlerte.ACQUITTEE.value
        alerte.acquittee_par = utilisateur.username
        alerte.acquittee_le = maintenant
    else:
        alerte.statut = StatutAlerte.CLOTUREE.value
        alerte.cloturee_par = utilisateur.username
        alerte.cloturee_le = maintenant
        if alerte.acquittee_par is None:
            alerte.acquittee_par = utilisateur.username
            alerte.acquittee_le = maintenant
    if action.commentaire:
        alerte.commentaire = action.commentaire

    repo_journal.tracer(
        db,
        acteur=utilisateur.username,
        action=f"alerte_{action.action}",
        resultat="succes",
        ressource=f"alerte:{alerte.id}",
    )
    db.commit()
    return ok(alerte_publique(alerte), f"Alerte {alerte.statut}")
