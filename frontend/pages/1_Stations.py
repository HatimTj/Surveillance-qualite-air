"""Vue par station : fiche, courbes temporelles, derniere mesure."""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api, graphiques, theme
from lib.mise_en_page import afficher_erreur, barre_laterale, configurer, exiger_connexion

configurer("Stations", "📍")
barre_laterale()

st.title("Stations de mesure")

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

colonne_station, colonne_periode = st.columns([2, 1])
with colonne_station:
    codes = [s["code"] for s in liste_stations]
    choix = st.selectbox(
        "Station",
        codes,
        format_func=lambda c: next(
            f"{s['code']} — {s['nom']} ({s['zone']})" for s in liste_stations if s["code"] == c
        ),
    )
with colonne_periode:
    jours = st.selectbox("Période", [1, 3, 7, 14, 30], index=2, format_func=lambda j: f"{j} jour(s)")

station = next(s for s in liste_stations if s["code"] == choix)
maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
debut = (maintenant - timedelta(days=jours)).isoformat()

try:
    reponse = api.mesures(
        station_code=choix, debut=debut, fin=maintenant.isoformat(), taille_page=500
    )
    agregats = api.indicateurs(station_code=choix, debut=debut, fin=maintenant.isoformat())
    alertes = api.alertes(station_code=choix, statut="ouverte", taille_page=20)
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

# --------------------------------------------------------------------------- #
# Fiche de la station
# --------------------------------------------------------------------------- #
st.subheader(f"{station['code']} — {station['nom']}")
ligne = next(
    (s for s in agregats["par_station"] if s["station_code"] == choix),
    {"nb_mesures": 0, "aqi_moyen": None, "aqi_max": None, "derniere_mesure": None},
)

c1, c2, c3, c4 = st.columns(4)
with c1:
    theme.carte_synthese("État de la station", station["etat"], note=station["zone"])
with c2:
    theme.carte_synthese("Mesures sur la période", ligne["nb_mesures"])
with c3:
    theme.carte_synthese(
        "Indice moyen", ligne["aqi_moyen"], note=f"maximal : {ligne['aqi_max']}"
    )
with c4:
    theme.carte_synthese(
        "Alertes ouvertes",
        alertes["pagination"]["total"],
        note=station["code"],
    )
st.caption(
    f"Coordonnées : {station['latitude']}, {station['longitude']} · "
    f"Dernière mesure reçue : {ligne['derniere_mesure'] or 'aucune'}"
)

mesures = pd.DataFrame(reponse["mesures"])
if mesures.empty:
    st.info("Aucune mesure sur la période sélectionnée.")
    st.stop()

mesures["horodatage"] = pd.to_datetime(mesures["horodatage"])
mesures = mesures.sort_values("horodatage")

# --------------------------------------------------------------------------- #
# Derniere mesure recue
# --------------------------------------------------------------------------- #
st.divider()
st.subheader("Dernière mesure reçue")
derniere = mesures.iloc[-1]
st.markdown(
    f"**{derniere['horodatage']} (UTC)** &nbsp; "
    f"{theme.etiquette_etat_markdown(derniere['statut'])} &nbsp; "
    f"· indice {derniere['aqi']} ({theme.libelle_aqi(derniere['aqi_classe'])})"
)
colonnes = st.columns(7)
for colonne, cle in zip(
    colonnes, ("temperature", "humidite", "pm25", "pm10", "no2", "o3", "co"), strict=True
):
    with colonne:
        theme.carte_synthese(
            referentiel[cle]["libelle"],
            derniere[cle],
            referentiel[cle]["unite"],
            note=(
                f"seuil d'alerte {referentiel[cle]['seuils_metier']['alerte']}"
                if referentiel[cle]["seuils_metier"]["alerte"] is not None
                else "pas de seuil"
            ),
        )

details = derniere.get("details") or {}
if isinstance(details, dict) and details.get("anomalie"):
    anomalie = details["anomalie"]
    with st.expander("Analyse du service intelligent sur cette mesure"):
        st.markdown(
            f"**Méthode** : `{anomalie['methode']}`  \n"
            f"**Score** : {anomalie['score']} · **Confiance** : {anomalie['confiance']}  \n"
            f"**Anomalie signalee** : {'oui' if anomalie['est_anomalie'] else 'non'}"
        )
        if anomalie.get("indicateurs_suspects"):
            st.dataframe(
                pd.DataFrame(anomalie["indicateurs_suspects"]),
                hide_index=True,
                alt="Indicateurs juges suspects par le modèle, avec leur score",
            )
        for limite in anomalie.get("limites", []):
            st.caption(f"· {limite}")

# --------------------------------------------------------------------------- #
# Courbes temporelles
# --------------------------------------------------------------------------- #
st.divider()
st.subheader("Séries temporelles")
indicateurs_choisis = st.multiselect(
    "Indicateurs à afficher (un graphique par indicateur, pour garder un seul axe)",
    ["pm25", "pm10", "no2", "o3", "co", "temperature", "humidite"],
    default=["pm25", "no2"],
    format_func=lambda c: f"{referentiel[c]['libelle']} ({referentiel[c]['unite']})",
)

for cle in indicateurs_choisis:
    unite = referentiel[cle]["unite"]
    figure = graphiques.courbe_temporelle(
        mesures, cle, unite, referentiel.get(cle),
        titre=f"{referentiel[cle]['libelle']} — {station['code']} ({unite})",
    )
    st.plotly_chart(
        figure,
        alt=f"Courbe de {cle} en {unite} pour la station {station['code']}",
    )
    theme.tableau_de_donnees(
        mesures[["horodatage", "station_code", cle, "statut"]].rename(
            columns={cle: f"{cle} ({unite})"}
        ),
        f"Voir les données · {cle}",
    )
