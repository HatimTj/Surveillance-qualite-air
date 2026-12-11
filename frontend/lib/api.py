"""Client HTTP de l'API, partage par toutes les pages Streamlit.

L'interface ne parle jamais directement a la base de donnees : tout passe par
l'API REST, exactement comme le ferait un client tiers. Le jeton JWT est
conserve dans l'etat de session Streamlit et n'est jamais affiche.
"""
from __future__ import annotations

import os
from typing import Any

import requests
import streamlit as st

from lib import theme

URL_API = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DELAI = float(os.environ.get("API_TIMEOUT", "20"))


class ProblemeApi(Exception):
    """Erreur renvoyee par l'API, telle qu'elle doit etre montree a l'utilisateur."""

    def __init__(self, statut: int, code: str, message: str, details: list | None = None) -> None:
        super().__init__(message)
        self.statut = statut
        self.code = code
        self.message = message
        self.details = details or []

    def texte(self) -> str:
        base = f"{self.message} (HTTP {self.statut} · {self.code})"
        if not self.details:
            return base
        lignes = []
        for detail in self.details[:6]:
            if isinstance(detail, dict):
                champ = detail.get("champ") or detail.get("indicateur") or ""
                lignes.append(f"- {champ} : {detail.get('message', detail)}".strip())
            else:
                lignes.append(f"- {detail}")
        return base + "\n" + "\n".join(lignes)


class ApiIndisponible(Exception):
    """L'API ne repond pas : il faut le dire clairement, pas echouer en silence."""


def _entetes(authentifie: bool, cle_capteur: str | None) -> dict[str, str]:
    entetes: dict[str, str] = {"Accept": "application/json"}
    if cle_capteur:
        entetes["X-API-Key"] = cle_capteur
    elif authentifie:
        jeton = st.session_state.get("jeton")
        if jeton:
            entetes["Authorization"] = f"Bearer {jeton}"
    return entetes


def appeler(
    methode: str,
    chemin: str,
    *,
    params: dict | None = None,
    corps: dict | None = None,
    authentifie: bool = True,
    cle_capteur: str | None = None,
) -> Any:
    """Envoie la requete et retourne le contenu du champ `data` de l'enveloppe."""
    url = f"{URL_API}{chemin}"
    try:
        reponse = requests.request(
            methode.upper(),
            url,
            params=params,
            json=corps,
            headers=_entetes(authentifie, cle_capteur),
            timeout=DELAI,
        )
    except requests.exceptions.RequestException as erreur:
        raise ApiIndisponible(
            f"Impossible de joindre l'API sur {URL_API}. "
            "Verifiez qu'elle est demarree (uvicorn backend.app.main:app)."
        ) from erreur

    try:
        charge = reponse.json()
    except ValueError as erreur:
        raise ProblemeApi(
            reponse.status_code, "REPONSE_NON_JSON", reponse.text[:300]
        ) from erreur

    if reponse.status_code >= 400 or not charge.get("success", False):
        erreur = charge.get("error", {})
        raise ProblemeApi(
            reponse.status_code,
            erreur.get("code", "ERREUR"),
            erreur.get("message", "Erreur inattendue."),
            erreur.get("details", []),
        )
    return charge.get("data")


# --------------------------------------------------------------------------- #
# Authentification
# --------------------------------------------------------------------------- #
def se_connecter(identifiant: str, mot_de_passe: str) -> dict:
    donnees = appeler(
        "POST",
        "/api/v1/auth/login",
        corps={"username": identifiant, "password": mot_de_passe},
        authentifie=False,
    )
    st.session_state["jeton"] = donnees["access_token"]
    st.session_state["utilisateur"] = donnees["username"]
    st.session_state["role"] = donnees["role"]
    return donnees


def se_deconnecter() -> None:
    for cle in ("jeton", "utilisateur", "role"):
        st.session_state.pop(cle, None)


def est_connecte() -> bool:
    return bool(st.session_state.get("jeton"))


def est_administrateur() -> bool:
    return st.session_state.get("role") == "administrateur"


# --------------------------------------------------------------------------- #
# Ressources
# --------------------------------------------------------------------------- #
def sante() -> dict:
    return appeler("GET", "/api/v1/sante", authentifie=False)


@st.cache_data(ttl=300, show_spinner=False)
def seuils() -> dict:
    """Referentiel des indicateurs, unites mises en forme pour l'affichage.

    L'API renvoie les unites en ASCII (`ug/m3`) parce que ce sont des valeurs
    de contrat ; l'habillage typographique appartient a l'interface, et se
    fait ici une seule fois plutot qu'a chaque endroit qui affiche une unite.
    """
    donnees = appeler("GET", "/api/v1/seuils", authentifie=False)
    for indicateur in donnees.get("indicateurs", []):
        indicateur["unite"] = theme.unite_affichee(indicateur.get("unite"))
    return donnees


def stations(etat: str | None = None) -> list[dict]:
    return appeler("GET", "/api/v1/stations", params={"etat": etat} if etat else None)


def station(code: str) -> dict:
    return appeler("GET", f"/api/v1/stations/{code}")


def creer_station(corps: dict) -> dict:
    return appeler("POST", "/api/v1/stations", corps=corps)


def modifier_station(code: str, corps: dict) -> dict:
    return appeler("PATCH", f"/api/v1/stations/{code}", corps=corps)


def cles_station(code: str) -> list[dict]:
    return appeler("GET", f"/api/v1/stations/{code}/cles")


def creer_cle(code: str, libelle: str) -> dict:
    return appeler("POST", f"/api/v1/stations/{code}/cles", corps={"libelle": libelle})


def revoquer_cle(code: str, identifiant: int) -> dict:
    return appeler("DELETE", f"/api/v1/stations/{code}/cles/{identifiant}")


def mesures(**params) -> dict:
    return appeler("GET", "/api/v1/mesures", params={k: v for k, v in params.items() if v is not None})


def mesure(identifiant: int) -> dict:
    return appeler("GET", f"/api/v1/mesures/{identifiant}")


def envoyer_mesure(corps: dict, cle_capteur: str) -> dict:
    return appeler("POST", "/api/v1/mesures", corps=corps, cle_capteur=cle_capteur)


def alertes(**params) -> dict:
    return appeler("GET", "/api/v1/alertes", params={k: v for k, v in params.items() if v is not None})


def traiter_alerte(identifiant: int, action: str, commentaire: str | None = None) -> dict:
    corps: dict[str, Any] = {"action": action}
    if commentaire:
        corps["commentaire"] = commentaire
    return appeler("PATCH", f"/api/v1/alertes/{identifiant}", corps=corps)


def indicateurs(**params) -> dict:
    return appeler(
        "GET", "/api/v1/indicateurs", params={k: v for k, v in params.items() if v is not None}
    )


def prevision(station_code: str, indicateur: str, horizon_heures: int) -> dict:
    return appeler(
        "POST",
        "/api/v1/previsions",
        corps={
            "station_code": station_code,
            "indicateur": indicateur,
            "horizon_heures": horizon_heures,
        },
    )


def etat_modele() -> dict:
    return appeler("GET", "/api/v1/modele")


def reentrainer_modele() -> dict:
    return appeler("POST", "/api/v1/modele/reentrainer")


def journal(limite: int = 100) -> list[dict]:
    return appeler("GET", "/api/v1/journal", params={"limite": limite})


def utilisateurs() -> list[dict]:
    return appeler("GET", "/api/v1/auth/utilisateurs")


def creer_utilisateur(corps: dict) -> dict:
    return appeler("POST", "/api/v1/auth/utilisateurs", corps=corps)
