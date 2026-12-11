"""Traitement des alertes : consultation, acquittement, cloture."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd
import streamlit as st

from lib import api, theme
from lib.mise_en_page import (
    afficher_erreur,
    barre_laterale,
    configurer,
    exiger_connexion,
    rappel_limites,
)

configurer("Alertes", "🔔")
barre_laterale()

st.title("Alertes")

if not exiger_connexion():
    st.stop()

try:
    liste_stations = api.stations()
    referentiel = {i["indicateur"]: i for i in api.seuils()["indicateurs"]}
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

codes = [s["code"] for s in liste_stations]

f1, f2, f3, f4 = st.columns(4)
with f1:
    choix = st.selectbox("Station", ["(toutes)"] + codes)
    station_code = None if choix == "(toutes)" else choix
with f2:
    statut = st.selectbox(
        "Statut",
        ["ouverte", "acquittee", "cloturee", "(tous)"],
        format_func=lambda s: theme.STATUTS_ALERTE[s]["libelle"] if s in theme.STATUTS_ALERTE else "Tous",
    )
with f3:
    severite = st.selectbox(
        "Sévérité",
        ["(toutes)", "critique", "alerte", "information"],
        format_func=lambda s: theme.SEVERITES[s]["libelle"] if s in theme.SEVERITES else "Toutes",
    )
with f4:
    type_alerte = st.selectbox(
        "Origine",
        ["(toutes)", "seuil", "anomalie"],
        format_func=lambda t: {
            "seuil": "Dépassement de seuil (règle)",
            "anomalie": "Anomalie statistique (modèle)",
        }.get(t, "Toutes origines"),
    )

try:
    reponse = api.alertes(
        station_code=station_code,
        statut=None if statut == "(tous)" else statut,
        severite=None if severite == "(toutes)" else severite,
        type=None if type_alerte == "(toutes)" else type_alerte,
        taille_page=200,
    )
except Exception as erreur:  # noqa: BLE001
    afficher_erreur(erreur)
    st.stop()

alertes = reponse["alertes"]
st.caption(f"{reponse['pagination']['total']} alerte(s) correspondent aux filtres.")

if not alertes:
    st.success("Aucune alerte ne correspond aux filtres.")
    st.stop()

brut = pd.DataFrame(alertes)
# Les colonnes « indicateur » et « unite » portent des valeurs d'API ; on les
# habille pour la lecture, sans toucher aux donnees elles-memes.
brut["indicateur"] = brut["indicateur"].map(
    lambda cle: theme.libelle_indicateur(cle, referentiel)
)
brut["unite"] = brut["unite"].map(theme.unite_affichee)
tableau = brut[
    ["id", "station_code", "type", "severite", "indicateur", "valeur", "seuil", "unite",
     "statut", "occurrences", "created_at", "derniere_occurrence"]
].rename(
    columns={
        "id": "Id",
        "station_code": "Station",
        "type": "Origine",
        "severite": "Sévérité",
        "indicateur": "Indicateur",
        "valeur": "Valeur",
        "seuil": "Seuil",
        "unite": "Unité",
        "statut": "Statut",
        "occurrences": "Occurrences",
        "created_at": "Ouverte le (UTC)",
        "derniere_occurrence": "Dernière occurrence (UTC)",
    }
)
st.dataframe(
    tableau,
    hide_index=True,
    alt="Tableau des alertes : station, origine, sévérité, valeur, seuil et statut",
)

st.divider()
st.subheader("Traiter une alerte")

ouvertes = [a for a in alertes if a["statut"] in {"ouverte", "acquittee"}]
if not ouvertes:
    st.info("Toutes les alertes affichées sont clôturées : aucune action possible.")
else:
    choix_alerte = st.selectbox(
        "Alerte",
        ouvertes,
        format_func=lambda a: (
            f"#{a['id']} · {a['station_code']} · {a['indicateur']} · "
            f"{a['severite']} · {a['statut']}"
        ),
    )

    st.markdown(
        f"{theme.etiquette_severite_markdown(choix_alerte['severite'])} &nbsp; "
        f"{theme.etiquette_statut_alerte_markdown(choix_alerte['statut'])}"
    )
    st.markdown(f"> {choix_alerte['message']}")
    st.caption(
        f"Origine : {choix_alerte['type']} · indicateur {choix_alerte['indicateur']} · "
        f"valeur {choix_alerte['valeur']} {choix_alerte['unite'] or ''} · "
        f"seuil {choix_alerte['seuil'] if choix_alerte['seuil'] is not None else 'non applicable'} · "
        f"{choix_alerte['occurrences']} occurrence(s)"
    )
    if choix_alerte["type"] == "anomalie":
        rappel_limites()

    actions = ["acquitter", "cloturer"] if choix_alerte["statut"] == "ouverte" else ["cloturer"]
    colonne_action, colonne_commentaire = st.columns([1, 2])
    with colonne_action:
        action = st.radio("Action", actions, horizontal=True)
    with colonne_commentaire:
        commentaire = st.text_input("Commentaire (facultatif)", max_chars=1000)

    if st.button(f"Confirmer : {action}", type="primary"):
        try:
            resultat = api.traiter_alerte(choix_alerte["id"], action, commentaire or None)
        except Exception as erreur:  # noqa: BLE001
            afficher_erreur(erreur)
        else:
            st.success(
                f"Alerte #{resultat['id']} · nouveau statut : {resultat['statut']} "
                f"(par {resultat['acquittee_par'] or resultat['cloturee_par']})"
            )
            st.rerun()

st.divider()
with st.expander("Comment lire ces alertes"):
    st.markdown(
        """
        | Origine | Nature du résultat | Lecture |
        |---|---|---|
        | **Dépassement de seuil** | Fait calculé par règle à partir du référentiel de seuils | La valeur mesurée dépasse un seuil sanitaire : le constat est certain (sous réserve de la fiabilité du capteur). |
        | **Anomalie statistique** | Estimation d'un modèle (IsolationForest + score z robuste) | La valeur est inhabituelle pour cette station. Cela peut signaler un épisode réel, une dérive de capteur ou un simple cas rare : une vérification humaine est requise. |

        Le cycle de vie d'une alerte est **ouverte → acquittee → clôturée**.
        Toute autre transition est refusée par l'API avec un code `409 TRANSITION_INTERDITE`,
        et l'historique complet est conserve.
        """
    )
