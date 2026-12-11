"""Capteurs simules qui transmettent leurs mesures a l'API par HTTP.

    python -m scripts.simulate_sensors --intervalle 2 --iterations 20

Chaque station utilise sa propre cle (data/cles_capteurs.json), ce qui permet
de demontrer l'authentification par cle, les quotas et la detection d'anomalies
en conditions proches du reel.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

from backend.app.config import BASE_DIR
from data.simulator import PROFILS, INDICATEURS, generer_station

FICHIER_CLES = BASE_DIR / "data" / "cles_capteurs.json"


def charger_cles() -> dict[str, str]:
    if not FICHIER_CLES.exists():
        sys.exit(
            f"Fichier de cles introuvable : {FICHIER_CLES}\n"
            "Executez d'abord : python -m scripts.seed_demo"
        )
    return json.loads(FICHIER_CLES.read_text(encoding="utf-8"))


def envoyer(base_url: str, cle: str, charge: dict, timeout: float = 10.0) -> tuple[int, dict]:
    reponse = requests.post(
        f"{base_url.rstrip('/')}/api/v1/mesures",
        json=charge,
        headers={"X-API-Key": cle},
        timeout=timeout,
    )
    try:
        return reponse.status_code, reponse.json()
    except ValueError:
        return reponse.status_code, {"message": reponse.text[:200]}


def main() -> None:
    parseur = argparse.ArgumentParser(description="Capteurs simules -> API REST")
    parseur.add_argument("--base-url", default="http://127.0.0.1:8000")
    parseur.add_argument("--intervalle", type=float, default=2.0, help="Secondes entre deux cycles")
    parseur.add_argument("--iterations", type=int, default=10, help="Nombre de cycles (0 = infini)")
    parseur.add_argument(
        "--anomalies",
        type=float,
        default=0.15,
        help="Probabilite d'injecter une valeur aberrante (0 a 1)",
    )
    arguments = parseur.parse_args()

    cles = charger_cles()
    alea = random.Random()
    # Les secondes sont conservees : deux executions lancees dans la meme minute
    # ne produisent donc pas de doublons (409).
    courant = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
    cycle = 0

    # Chaque station parcourt une serie generee une seule fois : les valeurs
    # evoluent d'un cycle au suivant au lieu de repeter le meme premier point.
    total_points = max(arguments.iterations, 1) if arguments.iterations else 24 * 7
    jours_necessaires = max(1, -(-total_points // 24))
    series: dict[str, list[dict]] = {}
    for code in cles:
        profil = PROFILS.get(code)
        if profil is None:
            continue
        profil.evenements = []
        series[code] = generer_station(profil, courant, jours=jours_necessaires, pas_minutes=60)

    print(f"{len(cles)} capteur(s) simule(s) vers {arguments.base_url}")
    while arguments.iterations == 0 or cycle < arguments.iterations:
        cycle += 1
        courant += timedelta(minutes=1)
        for code, cle in cles.items():
            serie = series.get(code)
            if not serie:
                continue
            ligne = serie[(cycle - 1) % len(serie)]
            charge = {"station_code": code, "horodatage": courant.isoformat() + "Z"}
            charge.update({indicateur: ligne[indicateur] for indicateur in INDICATEURS})

            if alea.random() < arguments.anomalies:
                charge["pm25"] = round(charge["pm25"] * alea.uniform(3.0, 6.0), 2)
                charge["pm10"] = round(charge["pm10"] * alea.uniform(2.5, 4.5), 2)

            code_http, corps = envoyer(arguments.base_url, cle, charge)
            if code_http == 201:
                mesure = corps["data"]["mesure"]
                nb_alertes = len(corps["data"]["alertes_creees"])
                print(
                    f"[{cycle:03d}] {code} -> 201 | statut={mesure['statut']:11s} "
                    f"AQI={mesure['aqi']} pm25={mesure['pm25']} alertes={nb_alertes}"
                )
            else:
                erreur = corps.get("error", {})
                print(f"[{cycle:03d}] {code} -> {code_http} | {erreur.get('code')} : {erreur.get('message')}")
        if arguments.iterations == 0 or cycle < arguments.iterations:
            time.sleep(arguments.intervalle)


if __name__ == "__main__":
    main()
