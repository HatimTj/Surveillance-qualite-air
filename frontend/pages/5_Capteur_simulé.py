"""Capteur simule : envoi manuel d'une mesure pour demontrer le contrat d'API.

Cette page appelle `POST /api/v1/mesures` avec une cle capteur, exactement
comme le ferait un equipement sur le terrain. Elle sert aussi a montrer le
comportement des erreurs : hors plage, horodatage invalide, doublon, cle
inconnue, quota depasse.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api, theme
from lib.mise_en_page import afficher_erreur, barre_laterale, configurer, exiger_connexion

configurer("Capteur simule", "🛰️")
barre_laterale()

st.title("Capteur simule")
st.caption(
    "Envoi direct vers l'API avec une clé capteur (en-tête `X-API-Key`). Les comptes humains ne peuvent pas écrire de mesure : la clé capteur est un moyen d'authentification distinct."
)

if not exiger_connexion():
    st.stop()

FICHIER_CLES = Path(__file__).resolve().parents[2] / "data" / "cles_capteurs.json"

try:
    referentiel = {i["indicateur"]: i for i in api.seuils()["indicateurs"]}
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

cles_connues: dict[str, str] = {}
if FICHIER_CLES.exists():
    try:
        cles_connues = json.loads(FICHIER_CLES.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        cles_connues = {}

colonne_cle, colonne_station = st.columns([2, 1])
with colonne_cle:
    if cles_connues:
        source = st.radio(
            "Clé capteur",
            ["Choisir une clé du jeu de démonstration", "Saisir une clé"],
            horizontal=True,
        )
        if source.startswith("Choisir"):
            station_choisie = st.selectbox("Station", list(cles_connues))
            cle = cles_connues[station_choisie]
            st.caption(
                "Clé lue dans `data/cles_capteurs.json` (fichier non versionné). Elle n'est volontairement pas affichée."
            )
        else:
            cle = st.text_input("Clé capteur", type="password")
            station_choisie = None
    else:
        st.info(
            "Aucune clé de démonstration trouvée. Lancez `python -m scripts.seed_demo`, ou émettez une clé depuis la page Administration."
        )
        cle = st.text_input("Clé capteur", type="password")
        station_choisie = None
with colonne_station:
    forcer_station = st.text_input(
        "Forcer un code station (facultatif)",
        help="Utile pour démontrer le refus 403 si la clé n'autorise pas cette station.",
    )

st.divider()
st.subheader("Mesure à transmettre")

colonne_date, colonne_heure = st.columns(2)
maintenant = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
with colonne_date:
    jour = st.date_input("Date (UTC)", value=maintenant.date())
with colonne_heure:
    heure = st.time_input("Heure (UTC)", value=time(maintenant.hour, maintenant.minute))

valeurs: dict[str, float] = {}
colonnes = st.columns(4)
defauts = {
    "temperature": 18.5,
    "humidite": 62.0,
    "pm25": 14.0,
    "pm10": 26.0,
    "no2": 20.0,
    "o3": 52.0,
    "co": 0.55,
}
for index, cle_indicateur in enumerate(defauts):
    definition = referentiel[cle_indicateur]
    with colonnes[index % 4]:
        valeurs[cle_indicateur] = st.number_input(
            f"{definition['libelle']} ({definition['unite']})",
            value=float(defauts[cle_indicateur]),
            step=0.5,
            format="%.2f",
            help=(
                f"Plage plausible : {definition['plage_plausible']['min']} à "
                f"{definition['plage_plausible']['max']} {definition['unite']}. "
                f"Seuil d'alerte : {definition['seuils_metier']['alerte'] or 'sans objet'}."
            ),
        )

st.caption(
    "Rappel : une valeur hors de la plage plausible est refusée (422). Un dépassement de seuil est accepté puis signalé : ce n'est pas une donnée invalide, c'est un épisode de pollution."
)

if st.button("Transmettre la mesure", type="primary"):
    if not cle:
        st.error("Aucune clé capteur fournie : l'API répondrait 401.")
    else:
        charge = {"horodatage": datetime.combine(jour, heure).isoformat() + "Z", **valeurs}
        if forcer_station.strip():
            charge["station_code"] = forcer_station.strip()
        try:
            resultat = api.envoyer_mesure(charge, cle)
        except Exception as erreur:  # noqa: BLE001
            afficher_erreur(erreur)
        else:
            mesure = resultat["mesure"]
            st.success(f"Mesure {mesure['id']} enregistrée pour {mesure['station_code']}.")
            c1, c2, c3 = st.columns(3)
            with c1:
                theme.carte_synthese(
                    "Indice calculé", mesure["aqi"], note=theme.libelle_aqi(mesure["aqi_classe"])
                )
            with c2:
                theme.carte_synthese(
                    "État attribue", theme.ETATS[mesure["statut"]]["libelle"],
                    note=f"score anomalie {mesure['score_anomalie']}",
                )
            with c3:
                theme.carte_synthese(
                    "Alertes ouvertes par cet envoi", len(resultat["alertes_creees"])
                )

            if resultat["depassements"]:
                st.markdown("**Dépassements de seuil (règle)**")
                st.dataframe(
                    pd.DataFrame(resultat["depassements"]),
                    hide_index=True,
                    alt="Dépassements de seuil métier relevés sur cette mesure",
                )
            else:
                st.caption("Aucun dépassement de seuil métier.")

            anomalie = resultat["anomalie"]
            st.markdown(
                f"**Analyse statistique** — méthode `{anomalie['methode']}`, "
                f"score {anomalie['score']}, confiance {anomalie['confiance']}, "
                f"anomalie : {'oui' if anomalie['est_anomalie'] else 'non'}"
            )
            if anomalie.get("indicateurs_suspects"):
                st.dataframe(
                    pd.DataFrame(anomalie["indicateurs_suspects"]),
                    hide_index=True,
                    alt="Indicateurs juges suspects par le modèle, avec leur score",
                )
            for limite in anomalie.get("limites", []):
                st.caption(f"· {limite}")

st.divider()
with st.expander("Scénarios d'erreur à démontrer en soutenance"):
    st.markdown(
        """
        | Scénario | Manipulation | Réponse attendue |
        |---|---|---|
        | Clé absente | Vider le champ de clé | `401 API_KEY_MANQUANTE` |
        | Clé inconnue | Saisir `aqs_test_inconnue` | `401 API_KEY_INVALIDE` |
        | Clé révoquée | Révoquer la clé puis réessayer | `403 API_KEY_REVOQUEE` |
        | Station non autorisée | Forcer un autre code station | `403 STATION_NON_AUTORISEE` |
        | Valeur hors plage | Humidité à 150 % | `422 VALIDATION_ERROR` |
        | Horodatage futur | Date de demain | `422 VALIDATION_ERROR` |
        | Doublon | Retransmettre le même horodatage | `409 MESURE_DUPLIQUEE` |
        | Station inactive | Passer la station à `inactive` | `403 STATION_INACTIVE` |
        | Quota dépassé | Enchaîner les envois rapidement | `429 RATE_LIMIT_EXCEEDED` |
        """
    )
