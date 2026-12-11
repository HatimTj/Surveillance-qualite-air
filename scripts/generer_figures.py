"""Genere les figures du rapport technique et du diaporama.

Pourquoi un script et non des captures d'ecran : les figures livrees doivent
etre **reproductibles** et refletes des donnees reelles du projet. Elles
reutilisent la palette validee de `frontend/lib/theme.py`, donc le rapport, le
diaporama et l'application montrent exactement les memes couleurs.

Regles de lisibilite appliquees (les memes que dans l'application) :
  * une seule echelle par graphique, jamais deux axes des ordonnees ;
  * les couleurs d'etat (conforme / anomalie / depassement) sont reservees et
    toujours accompagnees d'un libelle : la couleur ne porte jamais seule
    l'information ;
  * etiquettes directes plutot que legende quand il n'y a qu'une serie ;
  * grille et axes discrets, marques fines, extremites arrondies ;
  * le titre dit ce que montre la figure, et la reserve eventuelle est ecrite
    sur la figure elle-meme.

Usage :
    python -m scripts.generer_figures                 # tout
    python -m scripts.generer_figures --liste         # noms des figures
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import plotly.graph_objects as go

from backend.ai import thresholds
from backend.ai.forecast import prevoir
from backend.app.config import BASE_DIR
from backend.app.database import SessionLocal
from backend.repositories import mesures as repo_mesures
from backend.repositories import stations as repo_stations
from frontend.lib import theme
from scripts.evaluer_modele import evaluer

SORTIE = BASE_DIR / "livrables" / "figures"

# Dimensions pensees pour une page A4 (rapport) et une diapositive 16/9.
LARGE = (1100, 520)
MOYEN = (1100, 460)
CARRE = (760, 520)
ECHELLE = 2

P = theme.CLAIR
SERIES = P["series"]

#: Les unites du catalogue sont en ASCII (stockage) ; a l'affichage on veut
#: la typographie correcte.
#: Pictogramme accompagnant chaque etat : la couleur ne doit jamais porter
#: seule l'information.
GLYPHES = {"ok": "\u2713", "anomalie": "\u26a0", "depassement": "\u2715"}

#: Les libelles du theme sont sans accent (contrainte du code source) ; le
#: livrable imprime, lui, doit l'etre avec.
LIBELLES_ACCENTUES = {"Depassement": "D\u00e9passement"}

UNITES_AFFICHEES = {"ug/m3": "\u00b5g/m\u00b3", "mg/m3": "mg/m\u00b3", "degC": "\u00b0C", "%": "%"}
POLICE = 'system-ui, -apple-system, "Helvetica Neue", Arial, sans-serif'


# --------------------------------------------------------------------------
# Gabarit commun
# --------------------------------------------------------------------------
def _pourcent(valeur: float, decimales: int = 0) -> str:
    """Pourcentage a la francaise : espace insecable avant le signe."""
    return f"{valeur * 100:.{decimales}f}".replace(".", ",") + "\u202f%"


def _figure(titre: str, sous_titre: str = "") -> go.Figure:
    """Cree une figure au gabarit du projet, titre et sous-titre compris."""
    entete = titre
    if sous_titre:
        entete += f"<br><span style='font-size:13px;color:{P['encre_secondaire']}'>{sous_titre}</span>"
    figure = go.Figure()
    figure.update_layout(
        title=dict(text=entete, font=dict(size=19, color=P["encre"], family=POLICE), x=0, xanchor="left", y=0.95),
        paper_bgcolor=P["surface"],
        plot_bgcolor=P["surface"],
        font=dict(family=POLICE, size=13, color=P["encre"]),
        margin=dict(l=85, r=45, t=90, b=70),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            linecolor=P["axe"],
            linewidth=1,
            ticks="outside",
            tickcolor=P["axe"],
            tickfont=dict(color=P["encre_secondaire"]),
        ),
        yaxis=dict(
            gridcolor=P["grille"],
            gridwidth=1,
            zeroline=False,
            showline=False,
            ticks="",
            tickfont=dict(color=P["encre_secondaire"]),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.0,
            xanchor="right",
            x=1,
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=P["encre_secondaire"], size=12),
        ),
        showlegend=False,
    )
    return figure


def _note(figure: go.Figure, texte: str) -> None:
    """Ecrit une reserve sous la figure : elle doit voyager avec l'image."""
    figure.add_annotation(
        text=texte,
        xref="paper",
        yref="paper",
        x=0,
        y=-0.30,
        xanchor="left",
        showarrow=False,
        font=dict(size=11, color=P["encre_secondaire"], family=POLICE),
        align="left",
    )
    figure.update_layout(margin=dict(l=85, r=45, t=90, b=120))


def _ecrire(figure: go.Figure, nom: str, taille: tuple[int, int]) -> Path:
    SORTIE.mkdir(parents=True, exist_ok=True)
    chemin = SORTIE / f"{nom}.png"
    figure.write_image(str(chemin), width=taille[0], height=taille[1], scale=ECHELLE)
    return chemin


# --------------------------------------------------------------------------
# 1. Evaluation du composant intelligent : regle vs modele
# --------------------------------------------------------------------------
def figure_evaluation(rapport: dict) -> go.Figure:
    metriques = ("precision", "rappel", "f1")
    libelles = ("Précision", "Rappel", "F1")
    regle = [rapport["regle_seuil_metier"][m] for m in metriques]
    modele = [rapport["modele_anomalie"][m] for m in metriques]

    figure = _figure(
        "Règle de seuil et détection d'anomalie ne mesurent pas la même chose",
        "Évaluation sur 672 mesures simulées étiquetées · 24 sous événement injecté · rejeu chronologique",
    )
    for nom, valeurs, couleur in (
        ("Règle de seuil métier", regle, SERIES[0]),
        ("Modèle d'anomalie", modele, SERIES[1]),
    ):
        figure.add_trace(
            go.Bar(
                name=nom,
                x=libelles,
                y=valeurs,
                marker=dict(color=couleur, cornerradius=4, line=dict(color=P["surface"], width=2)),
                text=[f"{v:.3f}".replace(".", ",") for v in valeurs],
                textposition="outside",
                textfont=dict(size=12, color=P["encre"]),
                cliponaxis=False,
                width=0.22,
            )
        )
    figure.update_layout(
        showlegend=True,
        barmode="group",
        bargap=0.5,
        bargroupgap=0.08,
        yaxis=dict(
            range=[0, 1.15],
            tickvals=[0, 0.2, 0.4, 0.6, 0.8, 1.0],
            ticktext=["0", "0,2", "0,4", "0,6", "0,8", "1,0"],
            gridcolor=P["grille"],
            tickfont=dict(color=P["encre_secondaire"]),
        ),
    )
    _note(
        figure,
        "La règle ne se trompe jamais quand elle alerte, mais ne voit qu'un peu plus<br>"
        "d'un événement sur deux. Le modèle voit presque tout, au prix de fausses alertes.",
    )
    return figure


# --------------------------------------------------------------------------
# 2. Rappel par type d'evenement : le resultat principal
# --------------------------------------------------------------------------
def figure_rappel_par_evenement(rapport: dict) -> go.Figure:
    detail = rapport["par_type_evenement"]
    ordre = [g for g in ("panne", "inversion", "pic") if g in detail]
    etiquettes = {
        "panne": "Panne de capteur",
        "inversion": "Profil incohérent",
        "pic": "Pic de pollution",
    }
    libelles = [f"{etiquettes[g]}<br><span style='font-size:11px'>{detail[g]['occurrences']} cas</span>" for g in ordre]
    modele = [detail[g]["rappel_modele"] for g in ordre]
    regle = [detail[g]["rappel_regle_seuil"] for g in ordre]

    figure = _figure(
        "Ce que chaque mécanisme détecte, par type de défaut",
        "Part des événements injectés effectivement signalés (rappel)",
    )
    for nom, valeurs, couleur in (
        ("Règle de seuil métier", regle, SERIES[0]),
        ("Modèle d'anomalie", modele, SERIES[1]),
    ):
        figure.add_trace(
            go.Bar(
                name=nom,
                x=libelles,
                y=valeurs,
                marker=dict(color=couleur, cornerradius=4, line=dict(color=P["surface"], width=2)),
                text=[_pourcent(v) for v in valeurs],
                textposition="outside",
                textfont=dict(size=12, color=P["encre"]),
                cliponaxis=False,
                width=0.22,
            )
        )
    figure.update_layout(
        showlegend=True,
        barmode="group",
        bargap=0.5,
        bargroupgap=0.08,
        yaxis=dict(
            range=[0, 1.18],
            tickvals=[0, 0.25, 0.5, 0.75, 1.0],
            ticktext=["0\u202f%", "25\u202f%", "50\u202f%", "75\u202f%", "100\u202f%"],
            gridcolor=P["grille"],
            tickfont=dict(color=P["encre_secondaire"]),
        ),
    )
    _note(
        figure,
        "Une panne de capteur ne dépasse aucun seuil sanitaire : une plateforme qui ne reposerait<br>"
        "que sur des seuils la laisserait passer. C'est la raison d'être du composant intelligent.",
    )
    figure.update_layout(margin=dict(l=85, r=45, t=90, b=145))
    figure.update_annotations(selector=dict(xref="paper"), y=-0.36)
    return figure


# --------------------------------------------------------------------------
# 3. Serie temporelle avec seuils visibles
# --------------------------------------------------------------------------
def figure_serie_seuils(db) -> go.Figure:
    station = repo_stations.get_by_code(db, "STA-RBT-01")
    mesures = repo_mesures.historique_station(db, station.id, limite=400)
    mesures = sorted(mesures, key=lambda m: m.horodatage)
    definition = thresholds.CATALOGUE["pm25"]

    instants = [m.horodatage for m in mesures]
    valeurs = [m.pm25 for m in mesures]
    signalees = [(m.horodatage, m.pm25) for m in mesures if str(m.statut) != "ok"]

    figure = _figure(
        f"PM2.5 à {station.nom} sur 14 jours, face aux seuils de l'OMS",
        f"Moyennes horaires en {UNITES_AFFICHEES[definition.unite]} · {len(mesures)} mesures",
    )
    figure.add_trace(
        go.Scatter(
            x=instants,
            y=valeurs,
            mode="lines",
            line=dict(color=SERIES[0], width=2),
            name="PM2.5 mesuré",
            hovertemplate="%{x|%d/%m %Hh} · %{y:.1f} µg/m³<extra></extra>",
        )
    )
    if signalees:
        figure.add_trace(
            go.Scatter(
                x=[s[0] for s in signalees],
                y=[s[1] for s in signalees],
                mode="markers",
                marker=dict(symbol="x-thin", size=9, line=dict(color=theme.ETATS["depassement"]["couleur"], width=2)),
                name="Mesure signalée",
            )
        )
    # Les etiquettes de seuil sont placees HORS du trace, dans la marge de
    # droite : posees dans le trace elles recouvraient la courbe.
    for seuil, nom, couleur in (
        (definition.seuil_information, "Information", theme.SEVERITES["information"]["couleur"]),
        (definition.seuil_alerte, "Alerte", theme.SEVERITES["alerte"]["couleur"]),
        (definition.seuil_critique, "Critique", theme.SEVERITES["critique"]["couleur"]),
    ):
        figure.add_hline(y=seuil, line=dict(color=couleur, width=1, dash="dot"))
        figure.add_annotation(
            xref="paper",
            x=1.01,
            xanchor="left",
            y=seuil,
            yref="y",
            text=f"{nom}<br><span style='font-size:10px'>{seuil:.0f} µg/m³</span>",
            showarrow=False,
            align="left",
            font=dict(size=11, color=couleur),
        )
    figure.update_layout(
        showlegend=True,
        xaxis=dict(showgrid=False, linecolor=P["axe"], tickformat="%d/%m", tickfont=dict(color=P["encre_secondaire"])),
        yaxis=dict(title="µg/m³", gridcolor=P["grille"], rangemode="tozero", tickfont=dict(color=P["encre_secondaire"])),
        margin=dict(l=85, r=130, t=90, b=120),
    )
    _note(
        figure,
        "Les croix marquent les mesures que la plateforme a signalées, par dépassement ou par anomalie.<br>"
        "Données simulées : les niveaux sont plausibles pour une ville comme Rabat, mais ne sont pas des relevés réels.",
    )
    figure.update_layout(margin=dict(l=85, r=130, t=90, b=120))
    return figure


# --------------------------------------------------------------------------
# 4. Comparaison des stations
# --------------------------------------------------------------------------
def figure_stations(db) -> go.Figure:
    agregats = repo_mesures.agregats_par_station(db)
    agregats = sorted(agregats, key=lambda a: a["pm25_moyen"] or 0, reverse=True)
    noms = [f"{a['nom'].split(' - ')[0]}<br><span style='font-size:11px'>{a['station_code']}</span>" for a in agregats]
    moyennes = [a["pm25_moyen"] or 0 for a in agregats]

    figure = _figure(
        "PM2.5 moyen par station sur 14 jours",
        "Le trafic de l'axe Agdal explique l'écart avec la zone administrative de Hay Riad",
    )
    figure.add_trace(
        go.Bar(
            x=noms,
            y=moyennes,
            marker=dict(color=SERIES[0], cornerradius=4, line=dict(color=P["surface"], width=2)),
            text=[f"{v:.1f}".replace(".", ",") for v in moyennes],
            textposition="outside",
            textfont=dict(size=13, color=P["encre"]),
            cliponaxis=False,
            width=0.3,
        )
    )
    figure.add_hline(y=15.0, line=dict(color=theme.SEVERITES["information"]["couleur"], width=1, dash="dot"))
    figure.add_annotation(
        xref="paper",
        x=1.01,
        xanchor="left",
        y=15.0,
        yref="y",
        text="Seuil OMS<br><span style='font-size:10px'>15 µg/m³</span>",
        showarrow=False,
        align="left",
        font=dict(size=11, color=theme.SEVERITES["information"]["couleur"]),
    )
    figure.update_layout(
        bargap=0.6,
        margin=dict(l=85, r=120, t=90, b=120),
        yaxis=dict(title="µg/m³", gridcolor=P["grille"], rangemode="tozero", tickfont=dict(color=P["encre_secondaire"])),
    )
    _note(figure, "Moyenne sur l'ensemble de la période, seuil journalier de l'OMS donné comme repère.")
    figure.update_layout(margin=dict(l=85, r=120, t=90, b=135))
    figure.update_annotations(selector=dict(xref="paper", yref="paper"), y=-0.34)
    return figure


# --------------------------------------------------------------------------
# 5. Repartition des statuts de mesure
# --------------------------------------------------------------------------
def figure_statuts(db) -> go.Figure:
    repartition = repo_mesures.repartition_statuts(db)
    ordre = ("ok", "anomalie", "depassement")
    total = sum(repartition.get(s, 0) for s in ordre) or 1

    libelles = []
    valeurs = []
    couleurs = []
    for statut in ordre:
        etat = theme.ETATS[statut]
        valeurs.append(repartition.get(statut, 0))
        couleurs.append(etat["couleur"])
        libelle = LIBELLES_ACCENTUES.get(etat["libelle"], etat["libelle"])
        libelles.append(f"{GLYPHES[statut]}  {libelle}")

    figure = _figure(
        "Comment la plateforme a qualifié les 1 344 mesures reçues",
        "Un dépassement est un constat ; une anomalie est une estimation à vérifier",
    )
    figure.add_trace(
        go.Bar(
            x=valeurs,
            y=libelles,
            orientation="h",
            marker=dict(color=couleurs, cornerradius=4, line=dict(color=P["surface"], width=2)),
            text=[f"  {v} mesures · {_pourcent(v / total, 1)}" for v in valeurs],
            textposition="outside",
            textfont=dict(size=13, color=P["encre"]),
            cliponaxis=False,
            width=0.32,
        )
    )
    figure.update_layout(
        bargap=0.55,
        xaxis=dict(visible=False, range=[0, max(valeurs) * 1.35]),
        yaxis=dict(autorange="reversed", showgrid=False, tickfont=dict(size=14, color=P["encre"])),
        margin=dict(l=215, r=45, t=90, b=120),
    )
    _note(
        figure,
        "Les trois états portent un libellé en plus de la couleur, et les mêmes couleurs sont utilisées dans l'application.<br>"
        "Un dépassement de niveau « information » est consigné sans ouvrir d'alerte, pour ne pas noyer l'opérateur.",
    )
    figure.update_layout(margin=dict(l=215, r=45, t=90, b=120))
    return figure


# --------------------------------------------------------------------------
# 6. Prevision a court terme
# --------------------------------------------------------------------------
def figure_prevision(db) -> go.Figure:
    station = repo_stations.get_by_code(db, "STA-RBT-01")
    serie = repo_mesures.serie_indicateur(db, station.id, "pm25")
    definition = thresholds.CATALOGUE["pm25"]
    resultat = prevoir(serie, 12, borne_min=definition.min_plausible, borne_max=definition.max_plausible)

    historique = sorted(serie, key=lambda p: p[0])[-72:]
    instants = [p[0] for p in historique]
    valeurs = [p[1] for p in historique]
    futurs = [p["horodatage"] for p in resultat["previsions"]]
    predits = [p["valeur_prevue"] for p in resultat["previsions"]]
    if isinstance(futurs[0], str):
        from datetime import datetime

        futurs = [datetime.fromisoformat(f) for f in futurs]

    metriques = resultat["metriques"]
    figure = _figure(
        "Prévision du PM2.5 à 12 heures, station Agdal",
        f"Régression ridge · séparation chronologique · MAE {metriques['mae']:.2f} µg/m³ sur {metriques['n_test']} points de test".replace(
            ".", ","
        ),
    )
    figure.add_trace(
        go.Scatter(
            x=instants,
            y=valeurs,
            mode="lines",
            line=dict(color=SERIES[0], width=2),
            name="Historique observé",
        )
    )
    figure.add_trace(
        go.Scatter(
            x=[instants[-1], *futurs],
            y=[valeurs[-1], *predits],
            mode="lines+markers",
            line=dict(color=SERIES[1], width=2, dash="dash"),
            marker=dict(size=7, color=SERIES[1]),
            name="Prévision",
        )
    )
    figure.add_vline(
        x=instants[-1],
        line=dict(color=P["axe"], width=1),
        annotation_text="dernière mesure  ",
        annotation_position="bottom left",
        annotation_font=dict(size=11, color=P["encre_secondaire"]),
    )
    figure.update_layout(
        showlegend=True,
        xaxis=dict(showgrid=False, linecolor=P["axe"], tickformat="%d/%m %Hh", tickfont=dict(color=P["encre_secondaire"])),
        yaxis=dict(title="µg/m³", gridcolor=P["grille"], rangemode="tozero", tickfont=dict(color=P["encre_secondaire"])),
    )
    _note(
        figure,
        "La prévision est récursive : l'erreur s'accumule avec l'horizon, et aucune variable extérieure<br>"
        "(météo prévue, trafic) n'est utilisée. Les données étant simulées, ces chiffres ne sont pas transposables.",
    )
    return figure


# --------------------------------------------------------------------------
# 7. Temps de reponse mesures
# --------------------------------------------------------------------------
def _relever_performance() -> list[tuple[str, float, float]]:
    """Execute la suite de performance et lit ses relevees.

    Les temps de reponse dependent de la machine et varient d'une execution a
    l'autre : les ecrire en dur dans la figure reviendrait a publier un chiffre
    invente. La figure mesure donc au moment ou elle est produite, par le meme
    code que les tests, sur une base temporaire.
    """
    resultat = subprocess.run(
        [sys.executable, "-m", "pytest", "backend/tests/test_performance.py", "-s", "-q"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if resultat.returncode != 0:
        raise SystemExit("La suite de performance a echoue :\n" + resultat.stdout[-2000:])

    motif = re.compile(r"^(GET|POST) (/api/v1/\S+) -> (\{.*\})$", re.MULTILINE)
    etiquettes = {
        "/api/v1/mesures": None,  # distingue plus bas par la methode
        "/api/v1/indicateurs": "GET /indicateurs",
    }
    releves: list[tuple[str, float, float]] = []
    for methode, chemin, brut in motif.findall(resultat.stdout):
        stats = ast.literal_eval(brut)
        nom = etiquettes.get(chemin) or f"{methode} {chemin.replace('/api/v1', '')}"
        releves.append((nom, stats["moyenne_ms"], stats["p95_ms"]))
    if not releves:
        raise SystemExit("Aucun releve de performance trouve dans la sortie des tests.")
    return releves


def figure_performance() -> go.Figure:
    releves = _relever_performance()
    noms = [r[0] for r in releves]
    moyennes = [r[1] for r in releves]
    p95 = [r[2] for r in releves]
    plafond = max(max(moyennes), max(p95)) * 1.3

    figure = _figure(
        "Temps de réponse mesurés, moyenne et percentile 95",
        f"Relevé du {date.today():%d/%m/%Y} par la suite de tests · base temporaire · machine de développement",
    )
    for nom, valeurs, couleur in (("Moyenne", moyennes, SERIES[0]), ("Percentile 95", p95, SERIES[1])):
        figure.add_trace(
            go.Bar(
                name=nom,
                x=noms,
                y=valeurs,
                marker=dict(color=couleur, cornerradius=4, line=dict(color=P["surface"], width=2)),
                text=[f"{v:.1f}".replace(".", ",") for v in valeurs],
                textposition="outside",
                textfont=dict(size=12, color=P["encre"]),
                cliponaxis=False,
                width=0.22,
            )
        )
    figure.update_layout(
        showlegend=True,
        barmode="group",
        bargap=0.5,
        bargroupgap=0.08,
        yaxis=dict(
            title="millisecondes",
            gridcolor=P["grille"],
            rangemode="tozero",
            range=[0, plafond],
            tickfont=dict(color=P["encre_secondaire"]),
        ),
    )
    texte = (
        "Mesures unitaires séquentielles : ce n'est pas un test de charge. Le comportement<br>"
        "à plusieurs centaines de requêtes simultanées n'a pas été éprouvé."
    )
    if any(p < m for _, m, p in releves):
        # Cas contre-intuitif mais reel : il merite d'etre explique sur la figure
        # plutot que laisse au lecteur.
        texte += (
            "<br>Là où le percentile 95 passe sous la moyenne, c'est le premier appel qui coûte "
            "(chargement initial) :<br>sur une quinzaine de répétitions, ce seul point tire la moyenne vers le haut."
        )
    _note(figure, texte)
    return figure


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
FIGURES = (
    "evaluation",
    "rappel-par-evenement",
    "serie-seuils",
    "stations",
    "statuts",
    "prevision",
    "performance",
)


TAILLES = {
    "evaluation": MOYEN,
    "rappel-par-evenement": MOYEN,
    "serie-seuils": LARGE,
    "stations": MOYEN,
    "statuts": (1100, 400),
    "prevision": LARGE,
    "performance": MOYEN,
}

#: Figures qui ont besoin du rapport d'evaluation du modele.
BESOIN_EVALUATION = ("evaluation", "rappel-par-evenement")


def construire(nom: str, rapport: dict | None) -> go.Figure:
    """Construit une figure par son nom."""
    if nom == "performance":
        return figure_performance()
    if nom == "evaluation":
        return figure_evaluation(rapport)
    if nom == "rappel-par-evenement":
        return figure_rappel_par_evenement(rapport)

    with SessionLocal() as db:
        if not repo_stations.lister(db):
            print(
                "Aucune station en base. Lancez d'abord :\n"
                "  python -m scripts.seed_demo --jours 14 --reinitialiser",
                file=sys.stderr,
            )
            raise SystemExit(1)
        if nom == "serie-seuils":
            return figure_serie_seuils(db)
        if nom == "stations":
            return figure_stations(db)
        if nom == "statuts":
            return figure_statuts(db)
        if nom == "prevision":
            return figure_prevision(db)
    raise SystemExit(f"Figure inconnue : {nom}")


def main() -> None:
    parseur = argparse.ArgumentParser(description="Genere les figures des livrables")
    parseur.add_argument("--liste", action="store_true", help="Affiche les noms des figures et sort")
    parseur.add_argument(
        "--figure",
        choices=FIGURES,
        help="Ne genere qu'une figure. Utilise en interne : chaque figure est "
        "exportee dans son propre processus, le moteur d'export devenant "
        "instable quand plusieurs images s'enchainent.",
    )
    parseur.add_argument("--cache", help="Fichier JSON du rapport d'evaluation deja calcule")
    arguments = parseur.parse_args()

    if arguments.liste:
        for nom in FIGURES:
            print(nom)
        return

    # --- Mode « une seule figure » : le travail reel. ---
    if arguments.figure:
        rapport = None
        if arguments.figure in BESOIN_EVALUATION:
            if arguments.cache:
                rapport = json.loads(Path(arguments.cache).read_text(encoding="utf-8"))
            else:
                rapport = evaluer(jours=7)
        _ecrire(construire(arguments.figure, rapport), arguments.figure, TAILLES[arguments.figure])
        return

    # --- Mode orchestration : un sous-processus par figure. ---
    print("Evaluation du composant intelligent (fenetre ancree)...")
    rapport = evaluer(jours=7)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fichier:
        json.dump(rapport, fichier)
        cache = fichier.name

    echecs = []
    try:
        for nom in FIGURES:
            commande = [sys.executable, "-m", "scripts.generer_figures", "--figure", nom, "--cache", cache]
            resultat = subprocess.run(commande, cwd=BASE_DIR, capture_output=True, text=True, timeout=180)
            if resultat.returncode == 0 and (SORTIE / f"{nom}.png").exists():
                print(f"  OK  livrables/figures/{nom}.png")
            else:
                echecs.append(nom)
                print(f"  ECHEC  {nom}", file=sys.stderr)
                print((resultat.stderr or "").strip()[-600:], file=sys.stderr)
    finally:
        Path(cache).unlink(missing_ok=True)

    if echecs:
        print(f"\n{len(echecs)} figure(s) en echec : {', '.join(echecs)}", file=sys.stderr)
        raise SystemExit(1)
    print(f"\n{len(FIGURES)} figures ecrites dans {SORTIE.relative_to(BASE_DIR)}")


if __name__ == "__main__":
    main()
