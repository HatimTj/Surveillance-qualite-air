"""Charte graphique et gabarit Plotly partages par toutes les pages.

Palette validee avec l'outil de verification de la bibliotheque de
visualisation (bandes de luminosite, plancher de chroma, separation pour les
daltonismes protan/deutan/tritan, plancher en vision normale, contraste) :

  * series categorielles (courbes, barres groupees) : bleu, orange, aqua, jaune
    - pires paires adjacentes : dE CVD 11.8 (clair) / 11.1 (sombre),
      dE vision normale 23.8 (clair) / 21.1 (sombre) ;
  * en mode clair, orange / aqua / jaune passent sous 3:1 face au fond blanc :
    la regle de secours s'applique, chaque courbe porte donc une etiquette
    directe et chaque graphique est double d'un tableau de donnees ;
  * les etats (conforme / anomalie / depassement) utilisent les couleurs d'etat
    de Streamlit, jamais une couleur de serie, et sont toujours accompagnes d'un
    pictogramme et d'un libelle : la couleur ne porte jamais seule l'information.

Les elements d'interface reposent sur les composants natifs de Streamlit
(`st.metric`, `st.badge`) plutot que sur du HTML injecte : le theme, le mode
sombre et l'accessibilite sont alors pris en charge par Streamlit.
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

POLICE = 'system-ui, -apple-system, "Segoe UI", sans-serif'

CLAIR = {
    "surface": "#ffffff",
    "plan": "#f9f9f9",
    "encre": "#191919",
    "encre_secondaire": "#666666",
    "grille": "#e7e7e7",
    "axe": "#c2c2c2",
    "series": ["#257de0", "#f47230", "#00b894", "#f2a600"],
}

SOMBRE = {
    "surface": "#191919",
    "plan": "#0b0b0b",
    "encre": "#efefef",
    "encre_secondaire": "#9c9c9c",
    "grille": "#303030",
    "axe": "#474747",
    "series": ["#338ced", "#e76624", "#00a888", "#d28e05"],
}

# Etats operationnels. `couleur` sert aux marques Plotly, `teinte` au badge
# natif de Streamlit (qui n'accepte que des couleurs nommees).
ETATS = {
    "ok": {
        "libelle": "Conforme",
        "couleur": "#0aac23",
        "teinte": "green",
        "icone": ":material/check_circle:",
    },
    "anomalie": {
        "libelle": "Anomalie",
        "couleur": "#fbb315",
        "teinte": "orange",
        "icone": ":material/warning:",
    },
    "depassement": {
        "libelle": "Dépassement",
        "couleur": "#dc3c3d",
        "teinte": "red",
        "icone": ":material/error:",
    },
}

SEVERITES = {
    "information": {
        "libelle": "Information",
        "couleur": "#fbb315",
        "teinte": "yellow",
        "icone": ":material/info:",
    },
    "alerte": {
        "libelle": "Alerte",
        "couleur": "#f18a59",
        "teinte": "orange",
        "icone": ":material/warning:",
    },
    "critique": {
        "libelle": "Critique",
        "couleur": "#dc3c3d",
        "teinte": "red",
        "icone": ":material/error:",
    },
}

STATUTS_ALERTE = {
    "ouverte": {"libelle": "Ouverte", "teinte": "red", "icone": ":material/notifications_active:"},
    "acquittee": {"libelle": "Acquittee", "teinte": "orange", "icone": ":material/visibility:"},
    "cloturee": {"libelle": "Clôturée", "teinte": "green", "icone": ":material/task_alt:"},
}


#: Les unites sont stockees et transmises en ASCII (valeurs d'API) ; seule
#: l'interface les ecrit avec la typographie correcte.
UNITES_AFFICHEES = {
    "ug/m3": "µg/m³",
    "mg/m3": "mg/m³",
    "degC": "°C",
    "%": "%",
}


#: Indicateurs qui ne figurent pas au referentiel : ils designent une
#: anomalie portant sur la combinaison des variables, pas sur une grandeur.
INDICATEURS_HORS_REFERENTIEL = {"multivarie": "Multivarié (combinaison)"}


def libelle_indicateur(cle: str | None, referentiel: dict) -> str:
    """Libelle affichable d'un indicateur, y compris hors referentiel."""
    if not cle:
        return ""
    if cle in referentiel:
        return referentiel[cle]["libelle"]
    return INDICATEURS_HORS_REFERENTIEL.get(cle, cle)


def unite_affichee(unite: str | None) -> str:
    """Unite telle qu'elle doit etre lue par un humain."""
    if not unite:
        return ""
    return UNITES_AFFICHEES.get(unite, unite)


#: L'API renvoie la classe d'indice sous forme de valeur stable et sans
#: accent ; l'interface est seule responsable de son habillage.
CLASSES_AQI_LIBELLES = {
    "bon": "bon",
    "moyen": "moyen",
    "degrade": "dégradé",
    "mauvais": "mauvais",
    "tres mauvais": "très mauvais",
    "extremement mauvais": "extrêmement mauvais",
}


def libelle_aqi(classe: str | None) -> str:
    """Libelle affichable d'une classe d'indice renvoyee par l'API."""
    if not classe:
        return "indisponible"
    return CLASSES_AQI_LIBELLES.get(classe, classe)


def palette() -> dict:
    """Jeu de couleurs correspondant au theme actif de Streamlit."""
    try:
        base = st.get_option("theme.base") or "light"
    except Exception:  # pragma: no cover - depend de la version de Streamlit
        base = "light"
    return SOMBRE if str(base).lower() == "dark" else CLAIR


def enregistrer_gabarit() -> str:
    """Declare le gabarit Plotly et le rend actif. Retourne son nom."""
    couleurs = palette()
    gabarit = go.layout.Template(
        layout=go.Layout(
            font=dict(family=POLICE, size=13, color=couleurs["encre"]),
            paper_bgcolor=couleurs["surface"],
            plot_bgcolor=couleurs["surface"],
            colorway=couleurs["series"],
            margin=dict(l=56, r=24, t=56, b=48),
            title=dict(font=dict(size=15, color=couleurs["encre"]), x=0, xanchor="left"),
            hoverlabel=dict(
                bgcolor=couleurs["surface"],
                bordercolor=couleurs["axe"],
                font=dict(family=POLICE, size=12, color=couleurs["encre"]),
            ),
            hovermode="x unified",
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="left",
                x=0,
                font=dict(size=12, color=couleurs["encre_secondaire"]),
                bgcolor="rgba(0,0,0,0)",
            ),
            xaxis=dict(
                showgrid=False,
                zeroline=False,
                linecolor=couleurs["axe"],
                linewidth=1,
                ticks="outside",
                tickcolor=couleurs["axe"],
                ticklen=4,
                tickfont=dict(size=11, color=couleurs["encre_secondaire"]),
                title=dict(font=dict(size=12, color=couleurs["encre_secondaire"])),
            ),
            yaxis=dict(
                showgrid=True,
                gridcolor=couleurs["grille"],
                gridwidth=1,
                zeroline=False,
                showline=False,
                ticks="",
                tickfont=dict(size=11, color=couleurs["encre_secondaire"]),
                title=dict(font=dict(size=12, color=couleurs["encre_secondaire"])),
            ),
            bargap=0.35,
        )
    )
    pio.templates["qualite_air"] = gabarit
    pio.templates.default = "qualite_air"
    return "qualite_air"


def carte_synthese(
    intitule: str,
    valeur,
    unite: str = "",
    note: str = "",
    icone: str | None = None,
) -> None:
    """Chiffre clef. Un nombre se lit mieux qu'un graphique a une seule valeur.

    Repose sur `st.metric`, qui gere le theme, le mode sombre et les lecteurs
    d'ecran, plutot que sur une carte en HTML injecte.
    """
    if valeur is None:
        affichage = "—"
    elif unite:
        affichage = f"{valeur} {unite}"
    else:
        affichage = str(valeur)
    st.metric(
        label=intitule,
        value=affichage,
        help=note or None,
        border=True,
        icon=icone,
    )
    if note:
        st.caption(note)


def badge_etat(statut: str) -> None:
    """Badge d'etat natif : pictogramme + libelle + couleur d'etat."""
    etat = ETATS.get(statut)
    if etat is None:
        st.badge(statut, color="gray")
        return
    st.badge(etat["libelle"], icon=etat["icone"], color=etat["teinte"])


def badge_severite(severite: str) -> None:
    niveau = SEVERITES.get(severite)
    if niveau is None:
        st.badge(severite, color="gray")
        return
    st.badge(niveau["libelle"], icon=niveau["icone"], color=niveau["teinte"])


def badge_statut_alerte(statut: str) -> None:
    etat = STATUTS_ALERTE.get(statut)
    if etat is None:
        st.badge(statut, color="gray")
        return
    st.badge(etat["libelle"], icon=etat["icone"], color=etat["teinte"])


def etiquette_etat_markdown(statut: str) -> str:
    """Badge d'etat utilisable a l'interieur d'une chaine Markdown.

    Utilise la directive `:couleur-badge[...]` de Streamlit : meme rendu que
    `st.badge`, mais composable dans une phrase.
    """
    etat = ETATS.get(statut)
    if etat is None:
        return f":gray-badge[{statut}]"
    return f":{etat['teinte']}-badge[{etat['icone']} {etat['libelle']}]"


def etiquette_severite_markdown(severite: str) -> str:
    niveau = SEVERITES.get(severite)
    if niveau is None:
        return f":gray-badge[{severite}]"
    return f":{niveau['teinte']}-badge[{niveau['icone']} {niveau['libelle']}]"


def etiquette_statut_alerte_markdown(statut: str) -> str:
    etat = STATUTS_ALERTE.get(statut)
    if etat is None:
        return f":gray-badge[{statut}]"
    return f":{etat['teinte']}-badge[{etat['icone']} {etat['libelle']}]"


def tableau_de_donnees(
    dataframe,
    titre: str = "Voir les données du graphique",
    description: str = "Tableau des données du graphique",
) -> None:
    """Chaque graphique est double d'un tableau : lecture sans dependre des couleurs."""
    with st.expander(titre):
        st.dataframe(dataframe, hide_index=True, alt=description)
