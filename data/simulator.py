"""Generateur de mesures de qualite de l'air simulees.

Aucune donnee personnelle ni reelle n'est utilisee : les series sont produites
par un modele synthetique parametrable, documente ci-dessous.

Modele par station :
  valeur = niveau_de_fond(station)
         * cycle_journalier(heure)        -> pointes de trafic 7-9 h et 17-20 h
         * cycle_hebdomadaire(jour)       -> week-end plus calme
         + derive_saisonniere(jour)
         + bruit gaussien(sigma)

Trois familles d'evenements peuvent etre injectees :
  * `pic`      : episode de pollution sur plusieurs heures (depassement de seuil) ;
  * `panne`    : capteur bloque sur une valeur constante ou aberrante ;
  * `inversion`: profil temperature/humidite incoherent (anomalie multivariee
                 sans depassement de seuil).

Utilisation :
    python -m data.simulator --jours 14 --sortie data/mesures_simulees.csv
"""
from __future__ import annotations

import argparse
import csv
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

INDICATEURS = ("temperature", "humidite", "pm25", "pm10", "no2", "o3", "co")


@dataclass
class ProfilStation:
    """Niveau de fond et variabilite propres a une station."""

    code: str
    fond: dict[str, float]
    sigma: dict[str, float]
    facteur_trafic: float = 1.0
    graine: int = 0
    evenements: list[dict] = field(default_factory=list)


PROFILS: dict[str, ProfilStation] = {
    "STA-RBT-01": ProfilStation(  # axe routier dense
        code="STA-RBT-01",
        fond={"temperature": 19.0, "humidite": 63.0, "pm25": 16.0, "pm10": 29.0, "no2": 28.0, "o3": 46.0, "co": 0.70},
        sigma={"temperature": 1.4, "humidite": 5.0, "pm25": 2.6, "pm10": 4.4, "no2": 4.6, "o3": 6.0, "co": 0.10},
        facteur_trafic=1.35,
        graine=11,
    ),
    "STA-RBT-02": ProfilStation(  # centre-ville, gare
        code="STA-RBT-02",
        fond={"temperature": 19.5, "humidite": 66.0, "pm25": 13.5, "pm10": 24.0, "no2": 23.0, "o3": 50.0, "co": 0.58},
        sigma={"temperature": 1.3, "humidite": 5.5, "pm25": 2.2, "pm10": 3.8, "no2": 3.9, "o3": 6.5, "co": 0.09},
        facteur_trafic=1.15,
        graine=22,
    ),
    "STA-RBT-03": ProfilStation(  # quartier administratif, plus aere
        code="STA-RBT-03",
        fond={"temperature": 18.2, "humidite": 60.0, "pm25": 9.5, "pm10": 18.0, "no2": 15.0, "o3": 58.0, "co": 0.40},
        sigma={"temperature": 1.5, "humidite": 4.8, "pm25": 1.8, "pm10": 3.0, "no2": 2.8, "o3": 7.0, "co": 0.07},
        facteur_trafic=0.85,
        graine=33,
    ),
    "STA-TMR-01": ProfilStation(  # peripherie
        code="STA-TMR-01",
        fond={"temperature": 17.6, "humidite": 71.0, "pm25": 11.0, "pm10": 21.0, "no2": 12.5, "o3": 61.0, "co": 0.36},
        sigma={"temperature": 1.7, "humidite": 6.0, "pm25": 2.0, "pm10": 3.4, "no2": 2.5, "o3": 7.5, "co": 0.08},
        facteur_trafic=0.7,
        graine=44,
    ),
}

_BORNES = {
    "temperature": (-10.0, 50.0),
    "humidite": (5.0, 100.0),
    "pm25": (0.5, 900.0),
    "pm10": (1.0, 1500.0),
    "no2": (0.5, 900.0),
    "o3": (1.0, 700.0),
    "co": (0.02, 60.0),
}


def _cycle_journalier(heure: int, facteur_trafic: float) -> dict[str, float]:
    """Deux pointes de trafic ; l'ozone suit au contraire l'ensoleillement."""
    pointe = math.exp(-((heure - 8) ** 2) / 4.5) + 1.15 * math.exp(-((heure - 18.5) ** 2) / 6.0)
    trafic = 1.0 + 0.55 * facteur_trafic * pointe
    ensoleillement = max(0.0, math.sin(math.pi * (heure - 6) / 13)) if 6 <= heure <= 19 else 0.0
    return {
        "temperature": 1.0,
        "humidite": 1.0,
        "pm25": trafic,
        "pm10": trafic,
        "no2": trafic,
        "o3": 0.55 + 0.95 * ensoleillement,
        "co": trafic,
    }


def _cycle_hebdomadaire(jour_semaine: int) -> float:
    return 0.78 if jour_semaine >= 5 else 1.0


def _profil_meteo(heure: int, jour: int) -> tuple[float, float]:
    """Ecarts de temperature et d'humidite par rapport au niveau de fond."""
    amplitude_jour = -6.2 * math.cos(2 * math.pi * (heure - 3) / 24)
    derive = 2.0 * math.sin(2 * math.pi * jour / 60)
    delta_temperature = amplitude_jour + derive
    delta_humidite = -1.35 * amplitude_jour - 0.8 * derive
    return delta_temperature, delta_humidite


def _borner(cle: str, valeur: float) -> float:
    mini, maxi = _BORNES[cle]
    return round(min(max(valeur, mini), maxi), 3)


def _appliquer_evenements(
    valeurs: dict[str, float], horodatage: datetime, evenements: list[dict]
) -> tuple[dict[str, float], str | None]:
    for evenement in evenements:
        debut: datetime = evenement["debut"]
        fin: datetime = debut + timedelta(hours=evenement["duree_heures"])
        if not (debut <= horodatage < fin):
            continue
        genre = evenement["type"]
        if genre == "pic":
            progression = (horodatage - debut) / (fin - debut)
            intensite = math.sin(math.pi * progression)  # montee puis retour
            for cle, facteur in evenement["facteurs"].items():
                valeurs[cle] = valeurs[cle] * (1 + (facteur - 1) * intensite)
            return valeurs, "pic"
        if genre == "panne":
            for cle, valeur_bloquee in evenement["valeurs"].items():
                valeurs[cle] = valeur_bloquee
            return valeurs, "panne"
        if genre == "inversion":
            valeurs["temperature"] = evenement["temperature"]
            valeurs["humidite"] = evenement["humidite"]
            return valeurs, "inversion"
    return valeurs, None


def evenements_demonstration(debut: datetime, jours: int) -> dict[str, list[dict]]:
    """Scenario reproductible, utilise pour le jeu de demonstration et les tests."""
    base = debut + timedelta(days=max(1, jours // 3))
    return {
        "STA-RBT-01": [
            {
                "type": "pic",
                "debut": base + timedelta(hours=7),
                "duree_heures": 9,
                "facteurs": {"pm25": 4.2, "pm10": 3.6, "no2": 2.6, "co": 2.1},
            }
        ],
        "STA-RBT-02": [
            {
                "type": "panne",
                "debut": base + timedelta(days=2, hours=3),
                "duree_heures": 5,
                "valeurs": {"humidite": 99.9, "pm25": 0.5, "pm10": 1.0},
            }
        ],
        "STA-RBT-03": [
            {
                "type": "inversion",
                "debut": base + timedelta(days=3, hours=14),
                "duree_heures": 4,
                "temperature": 1.5,
                "humidite": 97.0,
            }
        ],
        "STA-TMR-01": [
            {
                "type": "pic",
                "debut": base + timedelta(days=4, hours=12),
                "duree_heures": 6,
                "facteurs": {"o3": 3.1, "pm10": 2.0},
            }
        ],
    }


def generer_station(
    profil: ProfilStation,
    debut: datetime,
    jours: int,
    pas_minutes: int = 60,
) -> list[dict]:
    """Produit la serie complete d'une station."""
    alea = random.Random(profil.graine)
    lignes: list[dict] = []
    total_pas = int(jours * 24 * 60 / pas_minutes)
    for index in range(total_pas):
        horodatage = debut + timedelta(minutes=index * pas_minutes)
        heure = horodatage.hour + horodatage.minute / 60
        jour = (horodatage - debut).days
        facteurs = _cycle_journalier(int(round(heure)) % 24, profil.facteur_trafic)
        poids_semaine = _cycle_hebdomadaire(horodatage.weekday())
        delta_temperature, delta_humidite = _profil_meteo(int(heure), jour)

        valeurs: dict[str, float] = {}
        for cle in INDICATEURS:
            fond = profil.fond[cle]
            sigma = profil.sigma[cle]
            if cle == "temperature":
                valeur = fond + delta_temperature + alea.gauss(0, sigma)
            elif cle == "humidite":
                valeur = fond + delta_humidite + alea.gauss(0, sigma)
            else:
                valeur = fond * facteurs[cle] * poids_semaine + alea.gauss(0, sigma)
            valeurs[cle] = valeur

        valeurs, evenement = _appliquer_evenements(valeurs, horodatage, profil.evenements)
        ligne = {"station_code": profil.code, "horodatage": horodatage.replace(tzinfo=timezone.utc).isoformat()}
        ligne.update({cle: _borner(cle, valeurs[cle]) for cle in INDICATEURS})
        ligne["evenement_injecte"] = evenement or ""
        lignes.append(ligne)
    return lignes


def generer(
    jours: int = 14,
    pas_minutes: int = 60,
    fin: datetime | None = None,
    avec_evenements: bool = True,
    codes: list[str] | None = None,
) -> list[dict]:
    """Genere l'historique de toutes les stations demandees, trie chronologiquement."""
    fin = fin or datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0, tzinfo=None)
    debut = fin - timedelta(days=jours)
    scenario = evenements_demonstration(debut, jours) if avec_evenements else {}

    lignes: list[dict] = []
    for code, profil in PROFILS.items():
        if codes and code not in codes:
            continue
        profil.evenements = list(scenario.get(code, []))
        lignes.extend(generer_station(profil, debut, jours, pas_minutes))
    lignes.sort(key=lambda d: (d["horodatage"], d["station_code"]))
    return lignes


def ecrire_csv(lignes: list[dict], chemin: Path) -> Path:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    colonnes = ["station_code", "horodatage", *INDICATEURS, "evenement_injecte"]
    with chemin.open("w", newline="", encoding="utf-8") as fichier:
        writer = csv.DictWriter(fichier, fieldnames=colonnes)
        writer.writeheader()
        writer.writerows(lignes)
    return chemin


def main() -> None:
    parseur = argparse.ArgumentParser(description="Generateur de mesures de qualite de l'air simulees")
    parseur.add_argument("--jours", type=int, default=14, help="Profondeur d'historique en jours")
    parseur.add_argument("--pas-minutes", type=int, default=60, help="Pas d'echantillonnage")
    parseur.add_argument("--sans-evenements", action="store_true", help="Serie sans pic ni panne injectes")
    parseur.add_argument(
        "--sortie",
        type=Path,
        default=Path(__file__).resolve().parent / "mesures_simulees.csv",
        help="Chemin du fichier CSV produit",
    )
    arguments = parseur.parse_args()

    lignes = generer(
        jours=arguments.jours,
        pas_minutes=arguments.pas_minutes,
        avec_evenements=not arguments.sans_evenements,
    )
    chemin = ecrire_csv(lignes, arguments.sortie)
    injectes = sum(1 for l in lignes if l["evenement_injecte"])
    print(f"{len(lignes)} mesures generees ({injectes} sous evenement injecte) -> {chemin}")


if __name__ == "__main__":
    main()
