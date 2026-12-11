"""Acces aux alertes."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Alerte, StatutAlerte, utcnow

FENETRE_REGROUPEMENT_MINUTES = 60


def ouverte_similaire(
    db: Session,
    station_id: int,
    type_alerte: str,
    indicateur: str,
    instant: datetime | None = None,
) -> Alerte | None:
    """Alerte ouverte de meme nature et recente : evite les doublons en rafale.

    La fenetre est calculee sur le temps de l'EVENEMENT (horodatage de la
    mesure) et non sur l'heure d'ingestion : un historique rejoue produit ainsi
    la meme chronologie d'alertes qu'une collecte en temps reel.
    """
    reference = instant or utcnow()
    limite = reference - timedelta(minutes=FENETRE_REGROUPEMENT_MINUTES)
    return db.scalar(
        select(Alerte)
        .where(
            Alerte.station_id == station_id,
            Alerte.type == type_alerte,
            Alerte.indicateur == indicateur,
            Alerte.statut == StatutAlerte.OUVERTE.value,
            Alerte.derniere_occurrence >= limite,
            Alerte.derniere_occurrence <= reference,
        )
        .order_by(Alerte.derniere_occurrence.desc())
    )


def creer(db: Session, alerte: Alerte) -> Alerte:
    db.add(alerte)
    db.flush()
    return alerte


def get_by_id(db: Session, alerte_id: int) -> Alerte | None:
    return db.get(Alerte, alerte_id)


def _filtrer(requete, station_id, statut, severite, type_alerte, debut, fin):
    if station_id is not None:
        requete = requete.where(Alerte.station_id == station_id)
    if statut:
        requete = requete.where(Alerte.statut == statut)
    if severite:
        requete = requete.where(Alerte.severite == severite)
    if type_alerte:
        requete = requete.where(Alerte.type == type_alerte)
    if debut is not None:
        requete = requete.where(Alerte.created_at >= debut)
    if fin is not None:
        requete = requete.where(Alerte.created_at <= fin)
    return requete


def rechercher(
    db: Session,
    station_id: int | None = None,
    statut: str | None = None,
    severite: str | None = None,
    type_alerte: str | None = None,
    debut: datetime | None = None,
    fin: datetime | None = None,
    page: int = 1,
    taille_page: int = 50,
) -> tuple[list[Alerte], int]:
    base = _filtrer(select(Alerte), station_id, statut, severite, type_alerte, debut, fin)
    total = db.scalar(
        _filtrer(select(func.count(Alerte.id)), station_id, statut, severite, type_alerte, debut, fin)
    ) or 0
    lignes = list(
        db.scalars(
            base.order_by(Alerte.created_at.desc(), Alerte.id.desc())
            .offset((page - 1) * taille_page)
            .limit(taille_page)
        )
    )
    return lignes, int(total)


def compter_par_statut(db: Session) -> dict[str, int]:
    return {
        statut: int(total)
        for statut, total in db.execute(
            select(Alerte.statut, func.count(Alerte.id)).group_by(Alerte.statut)
        ).all()
    }


def compter_par_severite(db: Session, statut: str | None = None) -> dict[str, int]:
    requete = select(Alerte.severite, func.count(Alerte.id)).group_by(Alerte.severite)
    if statut:
        requete = requete.where(Alerte.statut == statut)
    return {severite: int(total) for severite, total in db.execute(requete).all()}
