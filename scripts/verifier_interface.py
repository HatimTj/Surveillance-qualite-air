"""Verification automatique de l'interface Streamlit, sans navigateur.

L'interface n'est pas couverte par pytest : elle a besoin d'une API en
fonctionnement, et une suite de tests ne doit pas dependre d'un service
externe. Ce script comble ce manque en executant chaque page avec
`streamlit.testing.v1.AppTest`, qui joue le script Streamlit en memoire et
remonte les exceptions.

Il verifie deux choses :
  1. chaque page s'affiche sans exception, pour chaque profil d'acces ;
  2. les branches situees DERRIERE les boutons s'executent (calcul d'une
     prevision, envoi d'une mesure, traitement d'une alerte, emission et
     revocation d'une cle, reentrainement du modele) - c'est la partie du code
     qu'un simple affichage de page ne touche jamais.

Prerequis : l'API doit tourner, et la base contenir le jeu de demonstration.

    uvicorn backend.app.main:app          # dans un autre terminal
    python -m scripts.verifier_interface

Code de sortie 0 si tout passe, 1 sinon : utilisable en integration continue.
"""
from __future__ import annotations

import argparse
import json
import sys

import requests
from streamlit.testing.v1 import AppTest

from backend.app.config import BASE_DIR
from backend.app.security import KEY_PREFIX_LENGTH, hash_sensor_key

FICHIER_CLES = BASE_DIR / "data" / "cles_capteurs.json"

DELAI_PAGE = 240

PAGES = [
    ("frontend/Tableau_de_bord.py", "administrateur"),
    ("frontend/pages/1_Stations.py", "administrateur"),
    ("frontend/pages/2_Mesures.py", "administrateur"),
    ("frontend/pages/3_Alertes.py", "administrateur"),
    ("frontend/pages/4_Prévisions.py", "administrateur"),
    ("frontend/pages/5_Capteur_simulé.py", "administrateur"),
    ("frontend/pages/6_Administration.py", "administrateur"),
    # Garde d'acces : sans session, puis avec un role insuffisant.
    ("frontend/Tableau_de_bord.py", "anonyme"),
    ("frontend/pages/6_Administration.py", "operateur"),
]

# (page, fragment du libelle du bouton, nom du scenario)
ACTIONS = [
    ("frontend/pages/4_Prévisions.py", "Calculer la prévision", "prevision : calculer"),
    ("frontend/pages/5_Capteur_simulé.py", "Transmettre la mesure", "capteur : transmettre"),
    ("frontend/pages/2_Mesures.py", "Afficher la fiche", "mesures : fiche detaillee"),
    ("frontend/pages/3_Alertes.py", "Confirmer", "alertes : acquitter ou cloturer"),
    ("frontend/pages/6_Administration.py", "Émettre une clé", "administration : emettre une cle"),
    ("frontend/pages/6_Administration.py", "Révoquer", "administration : revoquer une cle"),
    ("frontend/pages/6_Administration.py", "Réentraîner", "administration : reentrainer le modele"),
]


def jeton(base_url: str, identifiant: str, mot_de_passe: str) -> dict:
    reponse = requests.post(
        f"{base_url}/api/v1/auth/login",
        json={"username": identifiant, "password": mot_de_passe},
        timeout=20,
    )
    reponse.raise_for_status()
    return reponse.json()["data"]


def ouvrir(chemin: str, session: dict | None) -> AppTest:
    essai = AppTest.from_file(str(BASE_DIR / chemin), default_timeout=DELAI_PAGE)
    if session is not None:
        essai.session_state["jeton"] = session["access_token"]
        essai.session_state["utilisateur"] = session["username"]
        essai.session_state["role"] = session["role"]
    essai.run()
    return essai


def restaurer_cles(base: str, session: dict) -> list[str]:
    """Redonne une cle active a chaque station et met a jour le fichier de cles.

    Le scenario « revoquer une cle » desactive, par construction, la premiere
    cle active de la station selectionnee - c'est-a-dire une cle du jeu de
    demonstration. Sans cette restauration, le script laisserait la plateforme
    dans un etat degrade apres son passage.
    """
    entetes = {"Authorization": f"Bearer {session['access_token']}"}
    stations = requests.get(f"{base}/api/v1/stations", headers=entetes, timeout=20)
    stations.raise_for_status()

    cles = {}
    if FICHIER_CLES.exists():
        try:
            cles = json.loads(FICHIER_CLES.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            cles = {}

    reemises = []
    for station in stations.json()["data"]:
        code = station["code"]
        listing = requests.get(
            f"{base}/api/v1/stations/{code}/cles", headers=entetes, timeout=20
        )
        listing.raise_for_status()

        # Il ne suffit pas qu'une cle active existe : c'est la cle du FICHIER
        # qui doit l'etre. On retrouve son identifiant public en appliquant la
        # meme derivation que le serveur (12 premiers caracteres du SHA-256),
        # ce qui evite d'avoir a envoyer une mesure pour la tester.
        cle_stockee = cles.get(code)
        encore_valide = False
        if cle_stockee:
            empreinte = hash_sensor_key(cle_stockee)[:KEY_PREFIX_LENGTH]
            encore_valide = any(
                entree["prefixe"] == empreinte and entree["actif"]
                for entree in listing.json()["data"]
            )
        if encore_valide:
            continue
        creation = requests.post(
            f"{base}/api/v1/stations/{code}/cles",
            headers=entetes,
            json={"libelle": f"Capteur principal {code}"},
            timeout=20,
        )
        creation.raise_for_status()
        cles[code] = creation.json()["data"]["cle"]
        reemises.append(code)

    if reemises:
        FICHIER_CLES.parent.mkdir(parents=True, exist_ok=True)
        FICHIER_CLES.write_text(json.dumps(cles, indent=2), encoding="utf-8")
    return reemises


def _rapporter(intitule: str, essai: AppTest) -> bool:
    if essai.exception:
        print(f"  ECHEC  {intitule}")
        for exception in essai.exception:
            for ligne in str(exception.value).splitlines()[:12]:
                print(f"         {ligne}")
        return False
    erreurs = [e.value.splitlines()[0][:110] for e in essai.error]
    detail = f" erreurs affichees={erreurs}" if erreurs else ""
    print(f"  OK     {intitule}{detail}")
    return True


def main() -> int:
    parseur = argparse.ArgumentParser(description="Verification de l'interface Streamlit")
    parseur.add_argument("--base-url", default="http://127.0.0.1:8000")
    parseur.add_argument(
        "--admin", nargs=2, default=["admin", "Admin#2026"], metavar=("IDENT", "MOTDEPASSE")
    )
    parseur.add_argument(
        "--operateur", nargs=2, default=["operateur", "Operateur#2026"],
        metavar=("IDENT", "MOTDEPASSE"),
    )
    arguments = parseur.parse_args()
    base = arguments.base_url.rstrip("/")

    try:
        sessions = {
            "administrateur": jeton(base, *arguments.admin),
            "operateur": jeton(base, *arguments.operateur),
            "anonyme": None,
        }
    except requests.exceptions.RequestException as erreur:
        print(f"API injoignable sur {base} : {erreur}")
        print("Demarrez-la avec : uvicorn backend.app.main:app")
        return 1

    echecs = 0

    print(f"Affichage des pages ({len(PAGES)} verifications)")
    for chemin, profil in PAGES:
        essai = ouvrir(chemin, sessions[profil])
        if not _rapporter(f"{chemin:38s} [{profil}]", essai):
            echecs += 1

    print(f"\nActions derriere les boutons ({len(ACTIONS)} verifications)")
    for chemin, libelle, intitule in ACTIONS:
        essai = ouvrir(chemin, sessions["administrateur"])
        if essai.exception:
            print(f"  ECHEC  {intitule} : la page ne s'affiche pas")
            echecs += 1
            continue
        boutons = [b for b in essai.button if libelle.lower() in b.label.lower()]
        if not boutons:
            print(f"  IGNORE {intitule} : aucun bouton « {libelle} » (etat sans action possible)")
            continue
        boutons[0].click().run()
        if not _rapporter(intitule, essai):
            echecs += 1

    try:
        reemises = restaurer_cles(base, sessions["administrateur"])
    except requests.exceptions.RequestException as erreur:
        print(f"\nRestauration des cles impossible : {erreur}")
        print("Relancez au besoin : python -m scripts.seed_demo")
    else:
        if reemises:
            print(f"\nCles de demonstration reemises pour : {', '.join(reemises)}")
        else:
            print("\nLes cles de demonstration enregistrees sont toutes valides.")

    print("\n" + ("Toutes les verifications passent." if not echecs else f"{echecs} echec(s)."))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
