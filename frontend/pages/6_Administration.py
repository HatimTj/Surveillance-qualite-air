"""Administration : stations, cles capteur, comptes, modele, journal."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api
from lib.mise_en_page import (
    afficher_erreur,
    barre_laterale,
    configurer,
    exiger_administrateur,
)

configurer("Administration", "⚙️")
barre_laterale()

st.title("Administration")

if not exiger_administrateur():
    st.stop()

onglet_stations, onglet_cles, onglet_comptes, onglet_modele, onglet_journal = st.tabs(
    ["Stations", "Clés capteur", "Comptes", "Service intelligent", "Journal"]
)

# --------------------------------------------------------------------------- #
with onglet_stations:
    st.subheader("Stations enregistrées")
    try:
        liste_stations = api.stations()
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
        liste_stations = []

    if liste_stations:
        st.dataframe(
            pd.DataFrame(liste_stations),
            hide_index=True,
            alt="Tableau des stations enregistrées",
        )

    st.markdown("**Créer une station**")
    with st.form("creer_station"):
        c1, c2 = st.columns(2)
        with c1:
            code = st.text_input("Code", max_chars=32, help="Lettres, chiffres, tiret, souligné.")
            nom = st.text_input("Nom", max_chars=128)
            zone = st.text_input("Zone", max_chars=128)
        with c2:
            latitude = st.number_input("Latitude", value=34.0, min_value=-90.0, max_value=90.0)
            longitude = st.number_input("Longitude", value=-6.84, min_value=-180.0, max_value=180.0)
            etat = st.selectbox("État", ["active", "maintenance", "inactive"])
        if st.form_submit_button("Créer", type="primary"):
            try:
                resultat = api.creer_station(
                    {
                        "code": code,
                        "nom": nom,
                        "zone": zone,
                        "latitude": latitude,
                        "longitude": longitude,
                        "etat": etat,
                    }
                )
            except Exception as erreur:  # noqa: BLE001
                afficher_erreur(erreur)
            else:
                st.success(f"Station {resultat['code']} créée.")
                st.rerun()

    if liste_stations:
        st.markdown("**Modifier l'état d'une station**")
        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            cible = st.selectbox("Station à modifier", [s["code"] for s in liste_stations])
        with c2:
            nouvel_etat = st.selectbox("Nouvel état", ["active", "maintenance", "inactive"])
        with c3:
            st.write("")
            if st.button("Appliquer"):
                try:
                    api.modifier_station(cible, {"etat": nouvel_etat})
                except Exception as erreur:  # noqa: BLE001
                    afficher_erreur(erreur)
                else:
                    st.success(f"{cible} : état mis à jour.")
                    st.rerun()

# --------------------------------------------------------------------------- #
with onglet_cles:
    st.subheader("Clés capteur")
    st.caption(
        "La base ne stocke qu'une empreinte SHA-256 de la clé, et un identifiant public dérivé de cette empreinte. La valeur en clair est affichée une seule fois, à la création : elle ne peut pas être retrouvée ensuite."
    )
    try:
        liste_stations = api.stations()
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
        liste_stations = []

    if liste_stations:
        station_cible = st.selectbox(
            "Station", [s["code"] for s in liste_stations], key="cles_station"
        )
        try:
            cles = api.cles_station(station_cible)
        except Exception as erreur:  # noqa: BLE001
            afficher_erreur(erreur)
            cles = []

        if cles:
            st.dataframe(
                pd.DataFrame(cles),
                hide_index=True,
                alt="Tableau des clés capteur de la station, sans leur valeur en clair",
            )
        else:
            st.info("Aucune clé pour cette station.")

        c1, c2 = st.columns(2)
        with c1:
            libelle = st.text_input("Libellé de la nouvelle clé", value="Capteur principal")
            if st.button("Émettre une clé", type="primary"):
                try:
                    resultat = api.creer_cle(station_cible, libelle)
                except Exception as erreur:  # noqa: BLE001
                    afficher_erreur(erreur)
                else:
                    st.success("Clé créée. Copiez-la maintenant, elle ne sera plus affichée.")
                    st.code(resultat["cle"], language="text")
        with c2:
            if cles:
                actives = [c for c in cles if c["actif"]]
                if actives:
                    a_revoquer = st.selectbox(
                        "Clé à révoquer",
                        actives,
                        format_func=lambda c: f"#{c['id']} · {c['libelle']} · {c['prefixe']}",
                    )
                    if st.button("Révoquer"):
                        try:
                            api.revoquer_cle(station_cible, a_revoquer["id"])
                        except Exception as erreur:  # noqa: BLE001
                            afficher_erreur(erreur)
                        else:
                            st.success("Clé révoquée : les prochains envois recevront 403.")
                            st.rerun()
                else:
                    st.info("Aucune clé active à révoquer.")

# --------------------------------------------------------------------------- #
with onglet_comptes:
    st.subheader("Comptes")
    try:
        comptes = api.utilisateurs()
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
        comptes = []
    if comptes:
        st.dataframe(
            pd.DataFrame(comptes),
            hide_index=True,
            alt="Tableau des comptes utilisateurs et de leurs rôles",
        )

    st.markdown("**Créer un compte**")
    with st.form("creer_compte"):
        c1, c2, c3 = st.columns(3)
        with c1:
            identifiant = st.text_input("Identifiant", max_chars=64)
        with c2:
            mot_de_passe = st.text_input("Mot de passe", type="password")
        with c3:
            role = st.selectbox("Rôle", ["operateur", "administrateur"])
        st.caption("Au moins 8 caractères. Le mot de passe est hache (PBKDF2-HMAC-SHA256).")
        if st.form_submit_button("Créer le compte", type="primary"):
            try:
                api.creer_utilisateur(
                    {"username": identifiant, "password": mot_de_passe, "role": role}
                )
            except Exception as erreur:  # noqa: BLE001
                afficher_erreur(erreur)
            else:
                st.success(f"Compte {identifiant} créé avec le rôle {role}.")
                st.rerun()

# --------------------------------------------------------------------------- #
with onglet_modele:
    st.subheader("Service intelligent")
    try:
        etat_modele = api.etat_modele()
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
        etat_modele = {}

    if etat_modele:
        st.json(etat_modele)
    st.caption(
        "Le réentraînement reconstruit le modèle de détection d'anomalies sur l'historique de mesures disponible. Il est réserve au rôle administrateur."
    )
    if st.button("Réentraîner le détecteur", type="primary"):
        with st.spinner("Réentraînement en cours..."):
            try:
                resultat = api.reentrainer_modele()
            except Exception as erreur:  # noqa: BLE001
                afficher_erreur(erreur)
            else:
                st.success("Réentraînement termine.")
                st.json(resultat)

# --------------------------------------------------------------------------- #
with onglet_journal:
    st.subheader("Journal des opérations sensibles")
    st.caption(
        "Connexions, créations de comptes et de stations, émission et révocation de clés, ingestion de mesures, réentraînement. Aucun secret, mot de passe ni jeton n'y figure."
    )
    limite = st.slider("Nombre d'entrees", min_value=20, max_value=500, value=100, step=20)
    try:
        entrees = api.journal(limite)
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
        entrees = []
    if entrees:
        st.dataframe(
            pd.DataFrame(entrees),
            hide_index=True,
            alt="Journal des opérations sensibles : horodatage, acteur, action et résultat",
        )
    else:
        st.info("Journal vide.")
