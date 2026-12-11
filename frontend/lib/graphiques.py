"""Graphiques du tableau de bord.

Regles appliquees a tous les graphiques :
  * un seul axe des ordonnees - jamais deux echelles superposees ;
  * la couleur suit l'entite (une station garde sa couleur quand on filtre) ;
  * au plus quatre series ; au-dela, on compare par petits graphiques separes ;
  * marques fines (traits 2 px, points >= 8 px), grille discrete, pas de valeur
    sur chaque point : seules des etiquettes directes en fin de courbe ;
  * unites et seuils toujours visibles sur le graphique ;
  * couche de survol active, et chaque graphique double d'un tableau.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from lib import theme

LARGEUR_TRAIT = 2
TAILLE_POINT = 8


def _couleurs_stations(codes: list[str]) -> dict[str, str]:
    """Couleur stable par station : elle ne change pas quand on filtre."""
    series = theme.palette()["series"]
    return {code: series[index % len(series)] for index, code in enumerate(sorted(codes))}


def _annoter_seuils(figure: go.Figure, definition: dict | None, unite: str) -> None:
    if not definition:
        return
    couleurs = theme.palette()
    for cle, libelle in (("alerte", "Seuil d'alerte"), ("critique", "Seuil critique")):
        valeur = (definition.get("seuils_metier") or {}).get(cle)
        if valeur is None:
            continue
        figure.add_hline(
            y=valeur,
            line=dict(
                color=theme.SEVERITES["critique" if cle == "critique" else "alerte"]["couleur"],
                width=1,
                dash="dot",
            ),
            annotation_text=f"{libelle} · {valeur} {unite}",
            annotation_position="top left",
            annotation_font=dict(size=11, color=couleurs["encre_secondaire"]),
        )


def courbe_temporelle(
    donnees: pd.DataFrame,
    indicateur: str,
    unite: str,
    definition_seuils: dict | None = None,
    titre: str | None = None,
    colonne_statut: str | None = "statut",
) -> go.Figure:
    """Evolution d'un indicateur, une courbe par station (4 au maximum)."""
    couleurs = theme.palette()
    figure = go.Figure()
    if donnees.empty:
        return figure_vide("Aucune mesure sur la période sélectionnée.")

    codes = list(dict.fromkeys(donnees["station_code"]))[:4]
    correspondance = _couleurs_stations(codes)

    for code in codes:
        serie = donnees[donnees["station_code"] == code].sort_values("horodatage")
        figure.add_trace(
            go.Scatter(
                x=serie["horodatage"],
                y=serie[indicateur],
                name=code,
                mode="lines",
                line=dict(color=correspondance[code], width=LARGEUR_TRAIT, shape="linear"),
                hovertemplate=f"%{{y:.1f}} {unite}<extra>{code}</extra>",
            )
        )
        # Etiquette directe en fin de courbe : l'identite ne depend pas de la couleur.
        if not serie.empty:
            dernier = serie.iloc[-1]
            figure.add_annotation(
                x=dernier["horodatage"],
                y=dernier[indicateur],
                text=f" {code}",
                showarrow=False,
                xanchor="left",
                font=dict(size=11, color=correspondance[code]),
            )

    # Marques des mesures signalees : le symbole porte l'information, pas la couleur.
    if colonne_statut and colonne_statut in donnees.columns:
        signalees = donnees[donnees[colonne_statut].isin(["anomalie", "depassement"])]
        if not signalees.empty:
            figure.add_trace(
                go.Scatter(
                    x=signalees["horodatage"],
                    y=signalees[indicateur],
                    name="▲ Mesure signalée",
                    mode="markers",
                    marker=dict(
                        symbol="x-thin",
                        size=TAILLE_POINT + 2,
                        line=dict(color=theme.ETATS["anomalie"]["couleur"], width=2),
                    ),
                    hovertemplate=f"Signalee · %{{y:.1f}} {unite}<extra></extra>",
                )
            )

    _annoter_seuils(figure, definition_seuils, unite)
    figure.update_layout(
        title=titre or f"{indicateur.upper()} par station au cours du temps",
        yaxis_title=f"{indicateur.upper()} ({unite})",
        xaxis_title="Horodatage (UTC)",
        hovermode="x unified",
        showlegend=len(codes) >= 2,
        margin=dict(l=56, r=86, t=56, b=48),
        height=420,
        plot_bgcolor=couleurs["surface"],
    )
    figure.update_xaxes(showspikes=True, spikemode="across", spikethickness=1,
                        spikecolor=couleurs["axe"], spikedash="dot")
    return figure


def barres_comparaison(
    donnees: pd.DataFrame,
    colonne_valeur: str,
    unite: str,
    titre: str,
    definition_seuils: dict | None = None,
) -> go.Figure:
    """Comparaison de stations sur une seule grandeur : une serie, une couleur."""
    if donnees.empty:
        return figure_vide("Aucune station à comparer.")

    couleurs = theme.palette()
    serie = donnees.sort_values(colonne_valeur, ascending=True)
    figure = go.Figure(
        go.Bar(
            x=serie[colonne_valeur],
            y=serie["station_code"],
            orientation="h",
            marker=dict(color=couleurs["series"][0], cornerradius=4),
            # Etiquette directe : une seule serie, pas de legende.
            text=[f"{v:.1f}" if pd.notna(v) else "—" for v in serie[colonne_valeur]],
            textposition="outside",
            textfont=dict(size=11, color=couleurs["encre_secondaire"]),
            hovertemplate=f"%{{y}} · %{{x:.1f}} {unite}<extra></extra>",
        )
    )
    if definition_seuils:
        seuil = (definition_seuils.get("seuils_metier") or {}).get("alerte")
        if seuil is not None:
            figure.add_vline(
                x=seuil,
                line=dict(color=theme.SEVERITES["alerte"]["couleur"], width=1, dash="dot"),
                annotation_text=f"Seuil d'alerte · {seuil} {unite}",
                annotation_position="top right",
                annotation_font=dict(size=11, color=couleurs["encre_secondaire"]),
            )
    figure.update_layout(
        title=titre,
        xaxis_title=f"{unite}",
        yaxis_title=None,
        hovermode="closest",
        showlegend=False,
        bargap=0.35,
        height=90 + 44 * max(1, len(serie)),
        margin=dict(l=110, r=70, t=56, b=40),
    )
    figure.update_yaxes(showgrid=False)
    figure.update_xaxes(showgrid=True, gridcolor=couleurs["grille"], showline=False, ticks="")
    return figure


def carte_stations(donnees: pd.DataFrame) -> go.Figure:
    """Carte des stations. L'etat porte la couleur (palette d'etat reservee),
    la taille porte l'indice de qualite de l'air : deux canaux distincts."""
    couleurs = theme.palette()
    localisables = donnees.dropna(subset=["latitude", "longitude"])
    if localisables.empty:
        return figure_vide("Aucune station ne porte de coordonnées.")

    figure = go.Figure()
    for statut, style in theme.ETATS.items():
        groupe = localisables[localisables["etat_mesure"] == statut]
        if groupe.empty:
            continue
        figure.add_trace(
            go.Scattermap(
                lat=groupe["latitude"],
                lon=groupe["longitude"],
                name=f"{style['icone']} {style['libelle']}",
                mode="markers",
                marker=dict(
                    size=[max(12, min(34, (aqi or 25) / 6)) for aqi in groupe["aqi_moyen"]],
                    color=style["couleur"],
                    opacity=0.85,
                ),
                text=groupe["etiquette"],
                hovertemplate="%{text}<extra></extra>",
            )
        )

    centre_lat = float(localisables["latitude"].mean())
    centre_lon = float(localisables["longitude"].mean())
    figure.update_layout(
        map=dict(style="carto-positron", center=dict(lat=centre_lat, lon=centre_lon), zoom=10.2),
        title="Stations du réseau · couleur = état, taille = indice moyen",
        margin=dict(l=0, r=0, t=56, b=0),
        height=430,
        legend=dict(
            orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0,
            font=dict(size=12, color=couleurs["encre_secondaire"]),
        ),
    )
    return figure


def courbe_prevision(
    historique: pd.DataFrame, previsions: pd.DataFrame, indicateur: str, unite: str
) -> go.Figure:
    """Historique observe et prevision, sur le meme axe. Le trait discontinu
    distingue la prevision independamment de la couleur."""
    couleurs = theme.palette()
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=historique["horodatage"],
            y=historique[indicateur],
            name="Observé",
            mode="lines",
            line=dict(color=couleurs["series"][0], width=LARGEUR_TRAIT),
            hovertemplate=f"Observe · %{{y:.1f}} {unite}<extra></extra>",
        )
    )
    if not previsions.empty:
        # Raccord visuel entre la derniere observation et la prevision.
        raccord_x, raccord_y = [], []
        if not historique.empty:
            raccord_x = [historique["horodatage"].iloc[-1]]
            raccord_y = [historique[indicateur].iloc[-1]]
        figure.add_trace(
            go.Scatter(
                x=raccord_x + list(previsions["horodatage"]),
                y=raccord_y + list(previsions["valeur_prevue"]),
                name="Prévu",
                mode="lines+markers",
                line=dict(color=couleurs["series"][1], width=LARGEUR_TRAIT, dash="dash"),
                marker=dict(size=TAILLE_POINT, line=dict(color=couleurs["surface"], width=2)),
                hovertemplate=f"Prevu · %{{y:.1f}} {unite}<extra></extra>",
            )
        )
        dernier = previsions.iloc[-1]
        figure.add_annotation(
            x=dernier["horodatage"],
            y=dernier["valeur_prevue"],
            text=" Prévu",
            showarrow=False,
            xanchor="left",
            font=dict(size=11, color=couleurs["series"][1]),
        )
    if not historique.empty:
        figure.add_annotation(
            x=historique["horodatage"].iloc[-1],
            y=historique[indicateur].iloc[-1],
            text="Observé ",
            showarrow=False,
            xanchor="right",
            yanchor="bottom",
            font=dict(size=11, color=couleurs["series"][0]),
        )
    figure.update_layout(
        title=f"{indicateur.upper()} observé puis prévu",
        yaxis_title=f"{indicateur.upper()} ({unite})",
        xaxis_title="Horodatage (UTC)",
        hovermode="x unified",
        height=400,
        margin=dict(l=56, r=86, t=56, b=48),
    )
    return figure


def barres_etats(repartition: dict[str, int], titre: str) -> go.Figure:
    """Repartition des mesures par etat : palette d'etat + pictogramme + libelle."""
    cles = [cle for cle in theme.ETATS if repartition.get(cle)]
    if not cles:
        return figure_vide("Aucune mesure sur la période.")
    couleurs = theme.palette()
    figure = go.Figure(
        go.Bar(
            x=[repartition[cle] for cle in cles],
            y=[f"{theme.ETATS[cle]['icone']} {theme.ETATS[cle]['libelle']}" for cle in cles],
            orientation="h",
            marker=dict(color=[theme.ETATS[cle]["couleur"] for cle in cles], cornerradius=4),
            text=[f"{repartition[cle]}" for cle in cles],
            textposition="outside",
            textfont=dict(size=11, color=couleurs["encre_secondaire"]),
            hovertemplate="%{y} · %{x} mesure(s)<extra></extra>",
        )
    )
    figure.update_layout(
        title=titre,
        xaxis_title="Nombre de mesures",
        hovermode="closest",
        showlegend=False,
        height=110 + 44 * len(cles),
        margin=dict(l=150, r=60, t=56, b=40),
        bargap=0.35,
    )
    figure.update_yaxes(showgrid=False)
    return figure


def figure_vide(message: str) -> go.Figure:
    couleurs = theme.palette()
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        showarrow=False,
        font=dict(size=13, color=couleurs["encre_secondaire"]),
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
    )
    figure.update_layout(
        height=220,
        xaxis=dict(visible=False),
        yaxis=dict(visible=False),
        margin=dict(l=24, r=24, t=24, b=24),
    )
    return figure
