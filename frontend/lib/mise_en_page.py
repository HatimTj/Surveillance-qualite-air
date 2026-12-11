"""Elements de mise en page communs : barre laterale, connexion, garde d'acces."""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import api  # noqa: E402
from lib import theme  # noqa: E402

TITRE = "Surveillance de la qualité de l'air"


def configurer(sous_titre: str, icone: str = "🌫️") -> None:
    st.set_page_config(page_title=f"{sous_titre} · {TITRE}", page_icon=icone, layout="wide")
    theme.enregistrer_gabarit()


def _formulaire_connexion() -> None:
    st.sidebar.subheader("Connexion")
    with st.sidebar.form("connexion"):
        identifiant = st.text_input("Identifiant", value="", autocomplete="username")
        mot_de_passe = st.text_input("Mot de passe", type="password", autocomplete="current-password")
        valide = st.form_submit_button("Se connecter", width="stretch")
    if valide:
        try:
            api.se_connecter(identifiant, mot_de_passe)
            st.rerun()
        except api.ProblemeApi as erreur:
            st.sidebar.error(erreur.texte())
        except api.ApiIndisponible as erreur:
            st.sidebar.error(str(erreur))


def barre_laterale() -> None:
    """Etat du service, identite connectee et formulaire de connexion."""
    st.sidebar.markdown(f"### {TITRE}")
    st.sidebar.caption("EMSI Rabat · 5IIR IADATA1 · Mini-projet 13")

    try:
        etat = api.sante()
        st.sidebar.success(
            f"API disponible · v{etat['version']}\n\nService IA : {etat['service_ia']}"
        )
    except api.ApiIndisponible as erreur:
        st.sidebar.error(str(erreur))
    except api.ProblemeApi as erreur:
        st.sidebar.warning(erreur.texte())

    st.sidebar.divider()
    if api.est_connecte():
        st.sidebar.markdown(
            f"**{st.session_state['utilisateur']}**  \nRole : `{st.session_state['role']}`"
        )
        if st.sidebar.button("Se deconnecter", width="stretch"):
            api.se_deconnecter()
            st.rerun()
    else:
        _formulaire_connexion()
        st.sidebar.caption(
            "Comptes de démonstration : `opérateur` / `Opérateur#2026` et `admin` / `Admin#2026` (modifiables dans le fichier .env)."
        )


def exiger_connexion() -> bool:
    """Garde d'acces : l'interface ne montre rien tant qu'on n'est pas connecte."""
    if api.est_connecte():
        return True
    st.info(
        "Connectez-vous depuis la barre latérale pour accéder à cette page. Les endpoints de l'API sont protégés : sans jeton, ils répondent 401."
    )
    return False


def exiger_administrateur() -> bool:
    if not exiger_connexion():
        return False
    if not api.est_administrateur():
        st.warning(
            "Cette page est réservée au rôle administrateur. Votre compte est connecte en tant qu'opérateur : l'API refuserait ces opérations avec un code 403."
        )
        return False
    return True


def afficher_erreur(erreur: Exception) -> None:
    if isinstance(erreur, api.ProblemeApi):
        st.error(erreur.texte())
    elif isinstance(erreur, api.ApiIndisponible):
        st.error(str(erreur))
    else:  # pragma: no cover
        st.error(f"Erreur inattendue : {erreur}")


def rappel_limites() -> None:
    """Message affiche partout ou un resultat de modele est presente."""
    st.caption(
        "Les résultats du service intelligent sont des estimations. Un score de confiance n'est pas une certitude : une anomalie signalé un comportement inhabituel à vérifier, pas un risque sanitaire établi. Les données de démonstration sont simulées."
    )


def selecteur_station(stations: list[dict], cle: str, avec_toutes: bool = True) -> str | None:
    """Filtre de station, place en haut de page comme les autres filtres."""
    codes = [s["code"] for s in stations]
    libelles = {s["code"]: f"{s['code']} — {s['nom']} ({s['zone']})" for s in stations}
    options = (["(toutes les stations)"] if avec_toutes else []) + codes
    choix = st.selectbox(
        "Station",
        options,
        key=cle,
        format_func=lambda c: libelles.get(c, c),
    )
    return None if choix == "(toutes les stations)" else choix
