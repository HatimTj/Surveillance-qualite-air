"""Interface Streamlit - page d'accueil et tableau de bord du reseau.

Lancement : streamlit run frontend/Tableau_de_bord.py
L'API doit etre demarree au prealable (uvicorn backend.app.main:app).
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd
import streamlit as st

from lib import api, graphiques, theme
from lib.mise_en_page import (
    afficher_erreur,
    barre_laterale,
    configurer,
    exiger_connexion,
    rappel_limites,
)

configurer("Tableau de bord")
barre_laterale()

st.title("Tableau de bord du réseau")
st.caption(
    "Mini-projet 13 · Plateforme intelligente de surveillance de la qualité de l'air · Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui"
)

if not exiger_connexion():
    st.markdown(
        """
        ### Ce que fait la plateforme

        | Étape | Rôle |
        |---|---|
        | Collecte | Les capteurs transmettent leurs mesures à `POST /api/v1/mesures`, authentifiés par une clé propre à leur station. |
        | Validation | Plages physiques, horodatage et doublons sont vérifiés côté serveur. Une mesure invalide est refusée avec un code explicite. |
        | Analyse | Un seuil métier est un fait calculé par règle ; une anomalie statistique est une estimation d'un modèle, accompagnée de son score et de ses limites. |
        | Alertes | Les dépassements et anomalies ouvrent des alertes qu'un opérateur acquitte puis clôture. |
        | Visualisation | Agrégats, courbes, carte du réseau et prévision à court terme. |

        La documentation interactive de l'API est disponible sur `/docs`.
        """
    )
    st.stop()

# --------------------------------------------------------------------------- #
# Filtres (une seule ligne, au-dessus des graphiques)
# --------------------------------------------------------------------------- #
PERIODES = {
    "Dernières 24 heures": 1,
    "7 derniers jours": 7,
    "30 derniers jours": 30,
    "Tout l'historique": None,
}

try:
    liste_stations = api.stations()
    referentiel = {i["indicateur"]: i for i in api.seuils()["indicateurs"]}
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

if not liste_stations:
    st.warning(
        "Aucune station enregistrée. Lancez `python -m scripts.seed_demo` pour créer le jeu de démonstration, ou ajoutez une station depuis la page Administration."
    )
    st.stop()

colonne_station, colonne_periode, colonne_indicateur = st.columns([2, 1.3, 1.2])
with colonne_station:
    codes = [s["code"] for s in liste_stations]
    libelles = {s["code"]: f"{s['code']} — {s['nom']}" for s in liste_stations}
    choix_station = st.selectbox(
        "Station",
        ["(toutes les stations)"] + codes,
        format_func=lambda c: libelles.get(c, c),
    )
    station_code = None if choix_station == "(toutes les stations)" else choix_station
with colonne_periode:
    libelle_periode = st.selectbox("Période", list(PERIODES), index=1)
with colonne_indicateur:
    indicateur = st.selectbox(
        "Indicateur suivi",
        ["pm25", "pm10", "no2", "o3", "co", "temperature", "humidite"],
        format_func=lambda c: f"{referentiel[c]['libelle']} ({referentiel[c]['unite']})",
    )

jours = PERIODES[libelle_periode]
maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
debut = (maintenant - timedelta(days=jours)).isoformat() if jours else None
fin = maintenant.isoformat()
unite = referentiel[indicateur]["unite"]

try:
    donnees = api.indicateurs(station_code=station_code, debut=debut, fin=fin)
    reponse_mesures = api.mesures(
        station_code=station_code, debut=debut, fin=fin, taille_page=500
    )
    alertes_ouvertes = api.alertes(statut="ouverte", station_code=station_code, taille_page=100)
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

synthese = donnees["synthese"]

# --------------------------------------------------------------------------- #
# Chiffres clefs
# --------------------------------------------------------------------------- #
st.subheader("Synthèse")
c1, c2, c3, c4 = st.columns(4)
with c1:
    theme.carte_synthese(
        "Mesures collectees",
        f"{synthese['nb_mesures']:,}".replace(",", " "),
        note=f"{synthese['nb_stations']} station(s), dont {synthese['nb_stations_actives']} active(s)",
    )
with c2:
    theme.carte_synthese(
        "Indice moyen du réseau",
        synthese["aqi_moyen_reseau"],
        note="Échelle EAQI simplifiée 0-200 · plus bas = meilleur",
    )
with c3:
    pire = synthese["station_la_plus_degradee"]
    theme.carte_synthese(
        "Station la plus dégradée",
        pire["station_code"] if pire else None,
        note=f"indice maximal {pire['aqi_max']}" if pire else "aucune mesure",
    )
with c4:
    theme.carte_synthese(
        "Alertes ouvertes",
        alertes_ouvertes["pagination"]["total"],
        note=" · ".join(
            f"{theme.SEVERITES[s]['libelle']} : {n}"
            for s, n in donnees["alertes"]["par_severite_ouvertes"].items()
        )
        or "aucune alerte ouverte",
    )

st.markdown("")
etats = synthese["mesures_par_statut"]
e1, e2, e3 = st.columns(3)
for colonne, cle in zip((e1, e2, e3), ("ok", "anomalie", "depassement"), strict=True):
    with colonne:
        st.markdown(
            f"{theme.etiquette_etat_markdown(cle)} &nbsp; "
            f"**{etats.get(cle, 0)}** mesure(s)"
        )
st.caption(
    f"Taux d'anomalie statistique sur la période : {synthese['taux_anomalie_pourcent']} %. "
    "Un dépassement est un fait calculé par règle ; une anomalie est une estimation du modèle."
)

st.divider()

# --------------------------------------------------------------------------- #
# Courbe temporelle
# --------------------------------------------------------------------------- #
mesures = pd.DataFrame(reponse_mesures["mesures"])
if not mesures.empty:
    mesures["horodatage"] = pd.to_datetime(mesures["horodatage"])
    mesures = mesures.sort_values("horodatage")

st.subheader("Évolution temporelle")
if mesures.empty or indicateur not in mesures.columns:
    st.plotly_chart(
        graphiques.figure_vide("Aucune mesure sur la période sélectionnée."),
        alt="Graphique vide : aucune mesure sur la période sélectionnée",
    )
else:
    figure = graphiques.courbe_temporelle(
        mesures, indicateur, unite, referentiel.get(indicateur)
    )
    st.plotly_chart(
        figure,
        alt=(
            f"Courbe de {indicateur} en {unite} au cours du temps, une série par station, "
            "avec les seuils métier en pointillés et les mesures signalées marquées"
        ),
    )
    colonnes = ["horodatage", "station_code", indicateur, "statut", "aqi", "aqi_classe"]
    theme.tableau_de_donnees(
        mesures[colonnes].rename(columns={indicateur: f"{indicateur} ({unite})"}),
        description=f"Mesures de {indicateur} par station et par horodatage",
    )
    st.caption(
        f"Unité : {unite}. Les seuils métier affichés proviennent du référentiel "
        f"`GET /api/v1/seuils` (source : {referentiel[indicateur].get('source') or 'non applicable'})."
    )

st.divider()

# --------------------------------------------------------------------------- #
# Comparaison des stations et carte
# --------------------------------------------------------------------------- #
par_station = pd.DataFrame(donnees["par_station"])
colonne_gauche, colonne_droite = st.columns([1, 1])

with colonne_gauche:
    st.subheader("Comparaison des stations")
    colonne_moyenne = f"{indicateur}_moyen" if f"{indicateur}_moyen" in par_station.columns else None
    if colonne_moyenne is None:
        st.info(
            f"La comparaison entre stations est disponible pour : PM2.5, PM10, NO2, O3, CO, "
            f"température et humidité. Indicateur sélectionné : {indicateur}."
        )
    else:
        avec_donnees = par_station[par_station["nb_mesures"] > 0]
        figure = graphiques.barres_comparaison(
            avec_donnees,
            colonne_moyenne,
            unite,
            f"{referentiel[indicateur]['libelle']} moyen par station ({unite})",
            referentiel.get(indicateur),
        )
        st.plotly_chart(
            figure,
            alt=f"Barres horizontales du {indicateur} moyen en {unite} par station",
        )
        theme.tableau_de_donnees(
            avec_donnees[
                ["station_code", "nom", "zone", "nb_mesures", colonne_moyenne, "aqi_moyen"]
            ],
            description="Moyennes par station sur la période",
        )

with colonne_droite:
    st.subheader("Répartition par état")
    st.plotly_chart(
        graphiques.barres_etats(etats, "Mesures par état sur la période"),
        alt="Barres du nombre de mesures par état : conforme, anomalie, dépassement",
    )
    rappel_limites()

st.divider()

# --------------------------------------------------------------------------- #
# Carte du reseau
# --------------------------------------------------------------------------- #
st.subheader("Carte du réseau")
if par_station.empty:
    st.info("Aucune station à cartographier.")
else:
    details = {s["code"]: s for s in liste_stations}
    lignes = []
    for ligne in donnees["par_station"]:
        station = details.get(ligne["station_code"], {})
        if ligne["nb_mesures"] == 0:
            etat_mesure = "ok"
        elif (ligne["aqi_max"] or 0) >= 100:
            etat_mesure = "depassement"
        elif (ligne["aqi_max"] or 0) >= 75:
            etat_mesure = "anomalie"
        else:
            etat_mesure = "ok"
        lignes.append(
            {
                "station_code": ligne["station_code"],
                "latitude": station.get("latitude"),
                "longitude": station.get("longitude"),
                "aqi_moyen": ligne["aqi_moyen"],
                "etat_mesure": etat_mesure,
                "etiquette": (
                    f"<b>{ligne['station_code']}</b> — {ligne['nom']}<br>"
                    f"Zone : {ligne['zone']}<br>"
                    f"État station : {ligne['etat']}<br>"
                    f"Mesures : {ligne['nb_mesures']}<br>"
                    f"Indice moyen : {ligne['aqi_moyen']} · maximal : {ligne['aqi_max']}<br>"
                    f"PM2.5 moyen : {ligne['pm25_moyen']} ug/m3"
                ),
            }
        )
    carte = pd.DataFrame(lignes)
    st.plotly_chart(
        graphiques.carte_stations(carte),
        alt=(
            "Carte des stations du réseau : la couleur indique l'état observé, la taille l'indice moyen de qualité de l'air"
        ),
    )
    st.caption(
        "Coordonnées fictives ou publiques, à usage de démonstration. La couleur indique l'état observé (pictogramme et libellé dans la légende) et la taille l'indice moyen : deux canaux indépendants."
    )
    theme.tableau_de_donnees(
        carte[["station_code", "latitude", "longitude", "aqi_moyen", "etat_mesure"]],
        "Voir les données de la carte",
    )
