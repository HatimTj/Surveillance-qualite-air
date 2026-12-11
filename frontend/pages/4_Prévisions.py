"""Prevision a court terme d'un indicateur (fonctionnalite optionnelle)."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api, graphiques, theme
from lib.mise_en_page import afficher_erreur, barre_laterale, configurer, exiger_connexion

configurer("Prévisions", "🔮")
barre_laterale()

st.title("Prévision à court terme")
st.caption(
    "Régression ridge sur variables de retard (1, 2, 3 et 24 heures), moyenne glissante et encodage cyclique de l'heure. L'évaluation utilise une séparation chronologique : les 20 % les plus récents servent de jeu de test, jamais un tirage aléatoire."
)

if not exiger_connexion():
    st.stop()

try:
    liste_stations = api.stations()
    referentiel = {i["indicateur"]: i for i in api.seuils()["indicateurs"]}
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

if not liste_stations:
    st.warning("Aucune station enregistrée.")
    st.stop()

f1, f2, f3 = st.columns([1.6, 1.2, 1])
with f1:
    choix = st.selectbox("Station", [s["code"] for s in liste_stations])
with f2:
    indicateur = st.selectbox(
        "Indicateur",
        ["pm25", "pm10", "no2", "o3", "co", "temperature", "humidite"],
        format_func=lambda c: f"{referentiel[c]['libelle']} ({referentiel[c]['unite']})",
    )
with f3:
    horizon = st.slider("Horizon (heures)", min_value=1, max_value=72, value=12)

if not st.button("Calculer la prévision", type="primary"):
    st.info("Choisissez une station, un indicateur et un horizon, puis lancez le calcul.")
    st.stop()

try:
    resultat = api.prevision(choix, indicateur, int(horizon))
    maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
    historique = api.mesures(
        station_code=choix,
        debut=(maintenant - timedelta(days=7)).isoformat(),
        fin=maintenant.isoformat(),
        taille_page=500,
    )
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

unite = resultat["unite"]
c1, c2, c3 = st.columns(3)
metriques = resultat["metriques"]
with c1:
    theme.carte_synthese("Fiabilité estimée", resultat["fiabilite"], note=resultat["methode"][:46])
with c2:
    theme.carte_synthese(
        "Erreur absolue moyenne",
        metriques.get("mae"),
        unite,
        note=metriques.get("separation", "évaluation indisponible"),
    )
with c3:
    theme.carte_synthese(
        "Erreur quadratique (RMSE)",
        metriques.get("rmse"),
        unite,
        note=f"{metriques.get('n_test', 0)} point(s) de test",
    )

donnees_historique = pd.DataFrame(historique["mesures"])
if not donnees_historique.empty:
    donnees_historique["horodatage"] = pd.to_datetime(donnees_historique["horodatage"])
    donnees_historique = donnees_historique.sort_values("horodatage")

previsions = pd.DataFrame(resultat["previsions"])
if not previsions.empty:
    previsions["horodatage"] = pd.to_datetime(previsions["horodatage"])

figure = graphiques.courbe_prevision(donnees_historique, previsions, indicateur, unite)
st.plotly_chart(
    figure,
    alt=(
        f"Courbe de {indicateur} en {unite} : historique observé en trait plein, "
        f"prevision sur {horizon} heures en trait discontinu"
    ),
)
theme.tableau_de_donnees(
    previsions.rename(columns={"valeur_prevue": f"valeur prévue ({unite})"}),
    "Voir les valeurs prévues",
)

st.markdown("**Limites à garder en tête**")
for limite in resultat["limites"]:
    st.caption(f"· {limite}")
st.warning(
    "Une prévision est une estimation, jamais une garantie. L'erreur s'accumule avec l'horizon car la prévision est récursive, et les données d'apprentissage sont simulées."
)
