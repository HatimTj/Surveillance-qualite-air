"""Modele de donnees (SQLAlchemy 2.x)."""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Horodatage UTC naif : stockage homogene et comparable sous SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Role(str, enum.Enum):
    OPERATEUR = "operateur"
    ADMINISTRATEUR = "administrateur"


class EtatStation(str, enum.Enum):
    ACTIVE = "active"
    MAINTENANCE = "maintenance"
    INACTIVE = "inactive"


class StatutMesure(str, enum.Enum):
    OK = "ok"
    ANOMALIE = "anomalie"
    DEPASSEMENT = "depassement"


class TypeAlerte(str, enum.Enum):
    SEUIL = "seuil"
    ANOMALIE = "anomalie"


class Severite(str, enum.Enum):
    INFORMATION = "information"
    ALERTE = "alerte"
    CRITIQUE = "critique"


class StatutAlerte(str, enum.Enum):
    OUVERTE = "ouverte"
    ACQUITTEE = "acquittee"
    CLOTUREE = "cloturee"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=Role.OPERATEUR.value)
    actif: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    nom: Mapped[str] = mapped_column(String(128), nullable=False)
    zone: Mapped[str] = mapped_column(String(128), nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    etat: Mapped[str] = mapped_column(String(32), nullable=False, default=EtatStation.ACTIVE.value)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    mesures: Mapped[list["Mesure"]] = relationship(back_populates="station", cascade="all, delete-orphan")
    cles: Mapped[list["SensorKey"]] = relationship(back_populates="station", cascade="all, delete-orphan")


class SensorKey(Base):
    """Cle d'authentification propre a un capteur (distincte des comptes humains)."""

    __tablename__ = "sensor_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), nullable=False)
    libelle: Mapped[str] = mapped_column(String(128), nullable=False)
    prefixe: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    cle_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    actif: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    derniere_utilisation: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    station: Mapped[Station] = relationship(back_populates="cles")


class Mesure(Base):
    __tablename__ = "mesures"
    __table_args__ = (
        UniqueConstraint("station_id", "horodatage", name="uq_mesure_station_horodatage"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), nullable=False, index=True)
    horodatage: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

    temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidite: Mapped[float | None] = mapped_column(Float, nullable=True)
    pm25: Mapped[float | None] = mapped_column(Float, nullable=True)
    pm10: Mapped[float | None] = mapped_column(Float, nullable=True)
    no2: Mapped[float | None] = mapped_column(Float, nullable=True)
    o3: Mapped[float | None] = mapped_column(Float, nullable=True)
    co: Mapped[float | None] = mapped_column(Float, nullable=True)

    aqi: Mapped[int | None] = mapped_column(Integer, nullable=True)
    aqi_classe: Mapped[str | None] = mapped_column(String(32), nullable=True)
    statut: Mapped[str] = mapped_column(String(32), nullable=False, default=StatutMesure.OK.value, index=True)
    score_anomalie: Mapped[float | None] = mapped_column(Float, nullable=True)
    methode_anomalie: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON serialise
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    station: Mapped[Station] = relationship(back_populates="mesures")


class Alerte(Base):
    __tablename__ = "alertes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("stations.id", ondelete="CASCADE"), nullable=False, index=True)
    mesure_id: Mapped[int | None] = mapped_column(ForeignKey("mesures.id", ondelete="SET NULL"), nullable=True)

    type: Mapped[str] = mapped_column(String(32), nullable=False)
    severite: Mapped[str] = mapped_column(String(32), nullable=False)
    indicateur: Mapped[str] = mapped_column(String(32), nullable=False)
    valeur: Mapped[float | None] = mapped_column(Float, nullable=True)
    seuil: Mapped[float | None] = mapped_column(Float, nullable=True)
    unite: Mapped[str | None] = mapped_column(String(16), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    statut: Mapped[str] = mapped_column(String(32), nullable=False, default=StatutAlerte.OUVERTE.value, index=True)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, index=True)
    derniere_occurrence: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    acquittee_par: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acquittee_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cloturee_par: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cloturee_le: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    commentaire: Mapped[str | None] = mapped_column(Text, nullable=True)

    station: Mapped[Station] = relationship()


class JournalAcces(Base):
    """Journalisation des operations sensibles (sans secret ni jeton en clair)."""

    __tablename__ = "journal_acces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horodatage: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, index=True)
    acteur: Mapped[str] = mapped_column(String(96), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    ressource: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resultat: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
