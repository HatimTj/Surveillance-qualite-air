"""Acces aux stations et aux cles capteur."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import SensorKey, Station, utcnow
from backend.app.security import generate_sensor_key, hash_sensor_key


def get_by_code(db: Session, code: str) -> Station | None:
    return db.scalar(select(Station).where(Station.code == code))


def get_by_id(db: Session, station_id: int) -> Station | None:
    return db.get(Station, station_id)


def lister(db: Session, etat: str | None = None, zone: str | None = None) -> list[Station]:
    requete = select(Station)
    if etat:
        requete = requete.where(Station.etat == etat)
    if zone:
        requete = requete.where(Station.zone.ilike(f"%{zone}%"))
    return list(db.scalars(requete.order_by(Station.code)))


def creer(db: Session, donnees: dict) -> Station:
    station = Station(**donnees)
    db.add(station)
    db.flush()
    return station


def creer_cle(db: Session, station: Station, libelle: str) -> tuple[SensorKey, str]:
    cle_claire, prefixe, empreinte = generate_sensor_key(station.code)
    cle = SensorKey(
        station_id=station.id,
        libelle=libelle,
        prefixe=prefixe,
        cle_hash=empreinte,
        actif=True,
    )
    db.add(cle)
    db.flush()
    return cle, cle_claire


def resoudre_cle(db: Session, cle_claire: str) -> SensorKey | None:
    """Recherche par hachage : la cle en clair n'existe nulle part en base."""
    return db.scalar(select(SensorKey).where(SensorKey.cle_hash == hash_sensor_key(cle_claire)))


def marquer_utilisation(db: Session, cle: SensorKey) -> None:
    cle.derniere_utilisation = utcnow()


def lister_cles(db: Session, station: Station) -> list[SensorKey]:
    return list(
        db.scalars(
            select(SensorKey).where(SensorKey.station_id == station.id).order_by(SensorKey.id)
        )
    )
