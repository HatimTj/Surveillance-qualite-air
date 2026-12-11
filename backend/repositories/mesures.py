"""Acces aux mesures."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Mesure, Station


def existe(db: Session, station_id: int, horodatage: datetime) -> Mesure | None:
    return db.scalar(
        select(Mesure).where(Mesure.station_id == station_id, Mesure.horodatage == horodatage)
    )


def creer(db: Session, mesure: Mesure) -> Mesure:
    db.add(mesure)
    db.flush()
    return mesure


def _filtrer(
    requete,
    station_id: int | None,
    debut: datetime | None,
    fin: datetime | None,
    statut: str | None,
):
    if station_id is not None:
        requete = requete.where(Mesure.station_id == station_id)
    if debut is not None:
        requete = requete.where(Mesure.horodatage >= debut)
    if fin is not None:
        requete = requete.where(Mesure.horodatage <= fin)
    if statut:
        requete = requete.where(Mesure.statut == statut)
    return requete


def rechercher(
    db: Session,
    station_id: int | None = None,
    debut: datetime | None = None,
    fin: datetime | None = None,
    statut: str | None = None,
    page: int = 1,
    taille_page: int = 50,
) -> tuple[list[Mesure], int]:
    base = _filtrer(select(Mesure), station_id, debut, fin, statut)
    total = db.scalar(_filtrer(select(func.count(Mesure.id)), station_id, debut, fin, statut)) or 0
    lignes = list(
        db.scalars(
            base.order_by(Mesure.horodatage.desc(), Mesure.id.desc())
            .offset((page - 1) * taille_page)
            .limit(taille_page)
        )
    )
    return lignes, int(total)


def get_by_id(db: Session, mesure_id: int) -> Mesure | None:
    return db.get(Mesure, mesure_id)


def historique_station(db: Session, station_id: int, limite: int = 2000) -> list[Mesure]:
    return list(
        db.scalars(
            select(Mesure)
            .where(Mesure.station_id == station_id)
            .order_by(Mesure.horodatage.desc())
            .limit(limite)
        )
    )


def serie_indicateur(
    db: Session, station_id: int, indicateur: str, limite: int = 3000
) -> list[tuple[datetime, float]]:
    colonne = getattr(Mesure, indicateur)
    lignes = db.execute(
        select(Mesure.horodatage, colonne)
        .where(Mesure.station_id == station_id, colonne.is_not(None))
        .order_by(Mesure.horodatage.asc())
        .limit(limite)
    ).all()
    return [(ligne[0], float(ligne[1])) for ligne in lignes]


def toutes_pour_entrainement(db: Session, limite: int = 20000) -> list[Mesure]:
    return list(db.scalars(select(Mesure).order_by(Mesure.id.desc()).limit(limite)))


def agregats_par_station(
    db: Session, debut: datetime | None = None, fin: datetime | None = None
) -> list[dict]:
    requete = select(
        Station.id,
        Station.code,
        Station.nom,
        Station.zone,
        Station.etat,
        func.count(Mesure.id),
        func.avg(Mesure.pm25),
        func.max(Mesure.pm25),
        func.avg(Mesure.pm10),
        func.avg(Mesure.no2),
        func.avg(Mesure.o3),
        func.avg(Mesure.co),
        func.avg(Mesure.temperature),
        func.avg(Mesure.humidite),
        func.avg(Mesure.aqi),
        func.max(Mesure.aqi),
        func.max(Mesure.horodatage),
    ).outerjoin(Mesure, Mesure.station_id == Station.id)
    if debut is not None:
        requete = requete.where((Mesure.horodatage >= debut) | (Mesure.id.is_(None)))
    if fin is not None:
        requete = requete.where((Mesure.horodatage <= fin) | (Mesure.id.is_(None)))
    requete = requete.group_by(Station.id).order_by(Station.code)

    resultats = []
    for ligne in db.execute(requete).all():
        arrondir = lambda v: round(float(v), 2) if v is not None else None  # noqa: E731
        resultats.append(
            {
                "station_id": ligne[0],
                "station_code": ligne[1],
                "nom": ligne[2],
                "zone": ligne[3],
                "etat": ligne[4],
                "nb_mesures": int(ligne[5] or 0),
                "pm25_moyen": arrondir(ligne[6]),
                "pm25_max": arrondir(ligne[7]),
                "pm10_moyen": arrondir(ligne[8]),
                "no2_moyen": arrondir(ligne[9]),
                "o3_moyen": arrondir(ligne[10]),
                "co_moyen": arrondir(ligne[11]),
                "temperature_moyenne": arrondir(ligne[12]),
                "humidite_moyenne": arrondir(ligne[13]),
                "aqi_moyen": arrondir(ligne[14]),
                "aqi_max": int(ligne[15]) if ligne[15] is not None else None,
                "derniere_mesure": ligne[16].isoformat() if ligne[16] else None,
            }
        )
    return resultats


def repartition_statuts(
    db: Session,
    station_id: int | None = None,
    debut: datetime | None = None,
    fin: datetime | None = None,
) -> dict[str, int]:
    requete = select(Mesure.statut, func.count(Mesure.id)).group_by(Mesure.statut)
    if station_id is not None:
        requete = requete.where(Mesure.station_id == station_id)
    if debut is not None:
        requete = requete.where(Mesure.horodatage >= debut)
    if fin is not None:
        requete = requete.where(Mesure.horodatage <= fin)
    return {statut: int(total) for statut, total in db.execute(requete).all()}


def serie_horaire_globale(
    db: Session, station_id: int | None = None, debut: datetime | None = None, fin: datetime | None = None
) -> list[dict]:
    """Moyennes horaires, pour les courbes du tableau de bord."""
    heure = func.strftime("%Y-%m-%dT%H:00:00", Mesure.horodatage)
    requete = select(
        heure,
        func.avg(Mesure.pm25),
        func.avg(Mesure.pm10),
        func.avg(Mesure.no2),
        func.avg(Mesure.o3),
        func.avg(Mesure.aqi),
        func.count(Mesure.id),
    )
    if station_id is not None:
        requete = requete.where(Mesure.station_id == station_id)
    if debut is not None:
        requete = requete.where(Mesure.horodatage >= debut)
    if fin is not None:
        requete = requete.where(Mesure.horodatage <= fin)
    requete = requete.group_by(heure).order_by(heure)

    arrondir = lambda v: round(float(v), 2) if v is not None else None  # noqa: E731
    return [
        {
            "heure": ligne[0],
            "pm25": arrondir(ligne[1]),
            "pm10": arrondir(ligne[2]),
            "no2": arrondir(ligne[3]),
            "o3": arrondir(ligne[4]),
            "aqi": arrondir(ligne[5]),
            "nb_mesures": int(ligne[6]),
        }
        for ligne in db.execute(requete).all()
    ]
