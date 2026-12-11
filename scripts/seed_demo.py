"""Initialise la base de demonstration : comptes, stations, cles, historique.

    python -m scripts.seed_demo --jours 14

Le script est idempotent sur les comptes et les stations. Avec --reinitialiser,
la base est recreee a vide avant le remplissage.
Les cles capteur generees sont ecrites dans data/cles_capteurs.json (ignore par
Git) : c'est le seul endroit ou elles apparaissent en clair.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.ai.anomaly import detecteur
from backend.app.config import BASE_DIR
from backend.app.database import SessionLocal, engine
from backend.app.errors import ApiError
from backend.app.models import Base
from backend.app.services.bootstrap import creer_schema, initialiser
from backend.app.services.ingestion import ingerer_mesure, reentrainer_detecteur
from backend.repositories import stations as repo_stations
from data.simulator import INDICATEURS, generer

FICHIER_CLES = BASE_DIR / "data" / "cles_capteurs.json"


def _emettre_cles(db) -> dict[str, str]:
    cles: dict[str, str] = {}
    for station in repo_stations.lister(db):
        existantes = repo_stations.lister_cles(db, station)
        if any(c.actif for c in existantes):
            continue
        _, cle_claire = repo_stations.creer_cle(db, station, f"Capteur principal {station.code}")
        cles[station.code] = cle_claire
    return cles


def _charger_historique(db, lignes: list[dict]) -> dict[str, int]:
    stations = {s.code: s for s in repo_stations.lister(db)}
    compteurs = {"inserees": 0, "ignorees": 0, "stations_inconnues": 0}
    for ligne in lignes:
        station = stations.get(ligne["station_code"])
        if station is None:
            compteurs["stations_inconnues"] += 1
            continue
        horodatage = datetime.fromisoformat(ligne["horodatage"])
        if horodatage.tzinfo is not None:
            horodatage = horodatage.astimezone(timezone.utc).replace(tzinfo=None)
        indicateurs = {cle: float(ligne[cle]) for cle in INDICATEURS}
        try:
            with db.begin_nested():
                ingerer_mesure(db, station, indicateurs, horodatage, limite_historique=240)
            compteurs["inserees"] += 1
        except ApiError:
            compteurs["ignorees"] += 1
    return compteurs


def main() -> None:
    parseur = argparse.ArgumentParser(description="Jeu de donnees de demonstration")
    parseur.add_argument("--jours", type=int, default=14, help="Profondeur d'historique")
    parseur.add_argument("--pas-minutes", type=int, default=60)
    parseur.add_argument(
        "--reinitialiser", action="store_true", help="Supprime et recree toutes les tables"
    )
    arguments = parseur.parse_args()

    if arguments.reinitialiser:
        print("Suppression des tables existantes...")
        Base.metadata.drop_all(bind=engine)
        if FICHIER_CLES.exists():
            FICHIER_CLES.unlink()

    creer_schema()
    initialiser(seed=True)

    depart = time.perf_counter()
    lignes = generer(jours=arguments.jours, pas_minutes=arguments.pas_minutes)
    print(f"{len(lignes)} mesures simulees generees.")

    # Le detecteur est entraine sur la serie synthetique AVANT l'ingestion,
    # afin que le score multivarie soit disponible des la premiere mesure.
    echantillon = [{cle: float(l[cle]) for cle in INDICATEURS} for l in lignes]
    print("Entrainement initial du detecteur :", detecteur.entrainer(echantillon))

    with SessionLocal() as db:
        cles = _emettre_cles(db)
        db.commit()
        compteurs = _charger_historique(db, lignes)
        db.commit()
        print("Reentrainement sur l'historique reel :", reentrainer_detecteur(db))

    if cles:
        FICHIER_CLES.parent.mkdir(parents=True, exist_ok=True)
        FICHIER_CLES.write_text(json.dumps(cles, indent=2), encoding="utf-8")
        print(f"{len(cles)} cle(s) capteur ecrite(s) dans {FICHIER_CLES}")
    else:
        print("Cles capteur deja presentes : aucune nouvelle cle emise.")

    duree = time.perf_counter() - depart
    print(
        f"Historique charge : {compteurs['inserees']} inserees, "
        f"{compteurs['ignorees']} ignorees (doublons/invalides) en {duree:.1f}s"
    )
    csv = Path(BASE_DIR / "data" / "mesures_simulees.csv")
    from data.simulator import ecrire_csv

    ecrire_csv(lignes, csv)
    print(f"Jeu de donnees exporte -> {csv}")


if __name__ == "__main__":
    main()
