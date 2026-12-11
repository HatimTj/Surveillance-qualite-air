"""Recherche des mesures et fiche detaillee."""
from __future__ import annotations

import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api, theme
from lib.mise_en_page import afficher_erreur, barre_laterale, configurer, exiger_connexion

configurer("Mesures", "📈")
barre_laterale()

st.title("Recherche des mesures")

if not exiger_connexion():
    st.stop()

try:
    liste_stations = api.stations()
    referentiel = {i["indicateur"]: i for i in api.seuils()["indicateurs"]}
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

codes = [s["code"] for s in liste_stations]

f1, f2, f3, f4 = st.columns([1.6, 1.4, 1, 1])
with f1:
    choix = st.selectbox("Station", ["(toutes)"] + codes)
    station_code = None if choix == "(toutes)" else choix
with f2:
    aujourdhui = date.today()
    periode = st.date_input(
        "Période",
        value=(aujourdhui - timedelta(days=7), aujourdhui),
        max_value=aujourdhui,
    )
with f3:
    statut = st.selectbox(
        "État",
        ["(tous)", "ok", "anomalie", "depassement"],
        format_func=lambda s: theme.ETATS[s]["libelle"] if s in theme.ETATS else "Tous les états",
    )
with f4:
    taille_page = st.selectbox("Lignes par page", [25, 50, 100, 200], index=1)

page = st.number_input("Page", min_value=1, value=1, step=1)

debut = fin = None
if isinstance(periode, tuple) and len(periode) == 2:
    debut = datetime.combine(periode[0], time.min).isoformat()
    fin = datetime.combine(periode[1], time.max).isoformat()

try:
    reponse = api.mesures(
        station_code=station_code,
        debut=debut,
        fin=fin,
        statut=None if statut == "(tous)" else statut,
        page=int(page),
        taille_page=int(taille_page),
    )
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

pagination = reponse["pagination"]
st.caption(
    f"{pagination['total']} mesure(s) correspondent aux filtres · "
    f"page {pagination['page']} sur {max(pagination['total_pages'], 1)}"
)

mesures = pd.DataFrame(reponse["mesures"])
if mesures.empty:
    st.info("Aucune mesure ne correspond aux filtres.")
    st.stop()

mesures["horodatage"] = pd.to_datetime(mesures["horodatage"])
affichage = mesures[
    ["id", "station_code", "horodatage", "statut", "aqi", "aqi_classe",
     "temperature", "humidite", "pm25", "pm10", "no2", "o3", "co", "score_anomalie"]
].rename(
    columns={
        "id": "Id",
        "station_code": "Station",
        "horodatage": "Horodatage (UTC)",
        "statut": "État",
        "aqi": "Indice",
        "aqi_classe": "Classe",
        "temperature": "Temp. (degC)",
        "humidite": "Humidité (%)",
        "pm25": "PM2.5 (ug/m3)",
        "pm10": "PM10 (ug/m3)",
        "no2": "NO2 (ug/m3)",
        "o3": "O3 (ug/m3)",
        "co": "CO (mg/m3)",
        "score_anomalie": "Score anomalie",
    }
)
st.dataframe(
    affichage,
    hide_index=True,
    alt="Tableau des mesures filtrées : station, horodatage, état, indice et indicateurs",
)

st.divider()
st.subheader("Fiche de mesure")
identifiant = st.number_input(
    "Identifiant de la mesure", min_value=1, value=int(mesures.iloc[0]["id"]), step=1
)
if st.button("Afficher la fiche"):
    try:
        detail = api.mesure(int(identifiant))
    except Exception as erreur:  # noqa: BLE001
        afficher_erreur(erreur)
    else:
        st.markdown(
            f"### Mesure {detail['id']} · {detail['station_code']}  \n"
            f"{detail['horodatage']} (UTC) &nbsp; "
            f"{theme.etiquette_etat_markdown(detail['statut'])}"
        )
        colonnes = st.columns(4)
        for index, cle in enumerate(("pm25", "pm10", "no2", "o3")):
            with colonnes[index]:
                theme.carte_synthese(
                    referentiel[cle]["libelle"], detail[cle], referentiel[cle]["unite"]
                )
        details = detail.get("details") or {}
        if details.get("depassements"):
            st.markdown("**Dépassements de seuil (règle, fait certain)**")
            st.dataframe(
                pd.DataFrame(details["depassements"]),
                hide_index=True,
                alt="Dépassements de seuil métier relevés sur cette mesure",
            )
        else:
            st.caption("Aucun dépassement de seuil métier sur cette mesure.")
        if details.get("anomalie"):
            anomalie = details["anomalie"]
            st.markdown(
                f"**Analyse statistique (estimation)** — méthode `{anomalie['methode']}`, "
                f"score {anomalie['score']}, confiance {anomalie['confiance']}"
            )
            if anomalie.get("indicateurs_suspects"):
                st.dataframe(
                    pd.DataFrame(anomalie["indicateurs_suspects"]),
                    hide_index=True,
                    alt="Indicateurs juges suspects par le modèle, avec leur score",
                )
            for limite in anomalie.get("limites", []):
                st.caption(f"· {limite}")
        if details.get("aqi"):
            st.caption(
                f"Indice {detail['aqi']} ({theme.libelle_aqi(detail['aqi_classe'])}) · "
                f"polluant dominant : {details['aqi'].get('polluant_dominant')} · "
                f"echelle : {details['aqi'].get('echelle')}"
            )
