"""Construit le guide de demonstration (HTML puis PDF).

Le troisieme livrable demande par le sujet est une *demonstration de
l'application*. Une video ne peut pas etre produite par un script : ce document
en est le scenario de tournage, minute par minute, avec les captures de
l'interface, les manipulations exactes et les codes HTTP attendus. Il est
construit a partir de `docs/scenario-demo.md`, qui reste la source unique : le
texte n'est pas recopie ici, il est converti.

Le minutage total n'est pas saisi a la main, il est additionne depuis les
durees annoncees dans les titres de sequence.

Prerequis :
  * les captures : voir livrables/README-livrables.md
  * Google Chrome, utilise sans interface pour l'impression PDF.

Usage :
    python -m scripts.generer_demonstration            # HTML + PDF
    python -m scripts.generer_demonstration --html     # HTML seulement
"""
from __future__ import annotations

import argparse
import re
from datetime import date
from html import escape

from backend.app.config import BASE_DIR
from scripts.generer_rapport import (
    CAPTURES,
    LIVRABLES,
    MEMBRES,
    SOURCE,
    TITRE,
    encadre,
    figure,
    imprimer_pdf,
    tableau,
    typographie,
)

SOURCE_MD = BASE_DIR / "docs" / "scenario-demo.md"
SORTIE_HTML = SOURCE / "guide-demonstration.html"
SORTIE_PDF = LIVRABLES / "guide-demonstration.pdf"

# Capture illustrant chaque sequence, par numero de sequence.
ILLUSTRATIONS = {
    "2": ("ui-tableau-de-bord.png", "Page « Tableau de bord » : les quatre chiffres clefs, la série temporelle avec ses seuils, la carte du réseau."),
    "4": ("ui-capteur.png", "Page « Capteur simulé » : le formulaire d'envoi et le tableau des scénarios d'erreur à dérouler devant le jury."),
    "5": ("ui-alertes.png", "Page « Alertes » : l'origine de l'alerte est lisible avant sa sévérité, et chaque ligne porte sa valeur, son seuil et son unité."),
    "6": ("ui-previsions.png", "Page « Prévisions » : le trait discontinu distingue la prévision de l'historique sans recourir à la couleur."),
    "7": ("ui-administration.png", "Page « Administration » : émission et révocation des clés, journal d'accès, état du service intelligent."),
}

PLANCHE = [
    ("ui-connexion.png", "Connexion"),
    ("ui-tableau-de-bord.png", "Tableau de bord"),
    ("ui-stations.png", "Stations"),
    ("ui-mesures.png", "Mesures"),
    ("ui-alertes.png", "Alertes"),
    ("ui-previsions.png", "Prévisions"),
    ("ui-capteur.png", "Capteur simulé"),
    ("ui-administration.png", "Administration"),
]


# ==========================================================================
# Conversion du markdown (le sous-ensemble reellement utilise par le scenario)
# ==========================================================================
def enligne(texte: str) -> str:
    """Gras, italique et code en ligne, sur du texte deja echappe."""
    texte = escape(texte)
    texte = re.sub(r"`([^`]+)`", r"<code>\1</code>", texte)
    texte = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", texte)
    texte = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", texte)
    return texte


def _ligne_tableau(ligne: str) -> list[str]:
    cellules = ligne.strip().strip("|").split("|")
    return [enligne(c.strip()) for c in cellules]


def convertir(markdown: str) -> str:
    """Rend le scenario en HTML, en ouvrant une section par titre de niveau 2."""
    lignes = markdown.splitlines()
    sortie: list[str] = []
    i = 0
    section_ouverte = False

    def fermer() -> None:
        nonlocal section_ouverte
        if section_ouverte:
            sortie.append("</section>")
            section_ouverte = False

    while i < len(lignes):
        ligne = lignes[i]
        nu = ligne.strip()

        if not nu or nu == "---":
            i += 1
            continue

        # Titres
        if nu.startswith("### "):
            sortie.append(f"<h3>{enligne(nu[4:])}</h3>")
            i += 1
            continue
        if nu.startswith("## "):
            fermer()
            titre = nu[3:]
            numero, _, reste = titre.partition(". ")
            if numero.isdigit():
                etiquette, intitule = numero, reste
            else:
                etiquette, intitule = "", titre
            sortie.append("<section>")
            section_ouverte = True
            sortie.append(
                f'<h2><span class="numero">{escape(etiquette)}</span>{enligne(intitule)}</h2>'
            )
            if etiquette in ILLUSTRATIONS:
                fichier, legende = ILLUSTRATIONS[etiquette]
                sortie.append(figure(fichier, legende, dossier=CAPTURES, classe="capture"))
            i += 1
            continue
        if nu.startswith("# "):
            i += 1
            continue

        # Bloc de code
        if nu.startswith("```"):
            i += 1
            bloc: list[str] = []
            while i < len(lignes) and not lignes[i].strip().startswith("```"):
                bloc.append(lignes[i])
                i += 1
            i += 1
            sortie.append("<pre>" + escape("\n".join(bloc)) + "</pre>")
            continue

        # Tableau
        if nu.startswith("|"):
            entetes = _ligne_tableau(lignes[i])
            i += 2  # la ligne d'alignement
            corps = []
            while i < len(lignes) and lignes[i].strip().startswith("|"):
                corps.append(_ligne_tableau(lignes[i]))
                i += 1
            sortie.append(tableau(entetes, corps, classe="compacte"))
            continue

        # Citation (ce qu'il faut dire)
        if nu.startswith(">"):
            bloc = []
            while i < len(lignes) and lignes[i].strip().startswith(">"):
                bloc.append(lignes[i].strip().lstrip(">").strip())
                i += 1
            texte = " ".join(x for x in bloc if x)
            sortie.append(encadre("À dire", f"<p>{enligne(texte)}</p>", classe="replique"))
            continue

        # Listes
        if re.match(r"^(\d+\.|-)\s", nu):
            ordonnee = bool(re.match(r"^\d+\.\s", nu))
            items: list[str] = []
            while i < len(lignes) and re.match(r"^(\d+\.|-)\s", lignes[i].strip()):
                item = re.sub(r"^(\d+\.|-)\s", "", lignes[i].strip())
                i += 1
                # continuations indentees
                while i < len(lignes) and lignes[i].startswith("   ") and lignes[i].strip():
                    item += " " + lignes[i].strip()
                    i += 1
                items.append(f"<li>{enligne(item)}</li>")
            balise = "ol" if ordonnee else "ul"
            sortie.append(f"<{balise}>{''.join(items)}</{balise}>")
            continue

        # Paragraphe
        bloc = []
        while i < len(lignes) and lignes[i].strip() and not re.match(
            r"^(#{1,3} |\||>|```|\d+\.\s|-\s|---$)", lignes[i].strip()
        ):
            bloc.append(lignes[i].strip())
            i += 1
        sortie.append(f"<p>{enligne(' '.join(bloc))}</p>")

    fermer()
    return "\n".join(sortie)


# ==========================================================================
# Minutage, additionne depuis les titres
# ==========================================================================
def minutage(markdown: str) -> tuple[list[list[str]], int]:
    """Lit les durees annoncees dans les titres et renvoie le tableau et le total."""
    lignes = []
    total = 0
    for titre in re.findall(r"^## (.+)$", markdown, flags=re.M):
        duree = re.search(r"\((\d+)\s*min(?:\s*(\d+))?\)|\((\d+)\s*s\)", titre)
        if not duree:
            continue
        if duree.group(3):
            secondes = int(duree.group(3))
        else:
            secondes = int(duree.group(1)) * 60 + int(duree.group(2) or 0)
        total += secondes
        intitule = re.sub(r"\s*\([^)]*\)", "", titre)
        intitule = re.sub(r"\s*—.*$", "", intitule).strip()
        numero, _, reste = intitule.partition(". ")
        mm, ss = divmod(secondes, 60)
        duree_fr = f"{mm} min {ss:02d}" if ss else f"{mm} min"
        if secondes < 60:
            duree_fr = f"{secondes} s"
        mm, ss = divmod(total - secondes, 60)
        lignes.append(
            [
                f"{mm:02d}:{ss:02d}",
                numero if numero.isdigit() else "",
                escape(reste or intitule),
                duree_fr,
            ]
        )
    return lignes, total


# ==========================================================================
# Pages propres a ce document
# ==========================================================================
def page_de_garde(total: int) -> str:
    mm, ss = divmod(total, 60)
    return f"""
<div class="garde">
  <div class="garde-etab">École Marocaine des Sciences de l'Ingénieur · Rabat</div>
  <div class="garde-matiere">5<sup>e</sup> année IIR · IADATA1 · Pr. Yassine Rhazali</div>
  <div class="garde-bloc">
    <div class="garde-filet"></div>
    <div class="garde-sur">Mini-projet 13 · Démonstration de l'application</div>
    <h1 class="titre-garde">Scénario de démonstration, plan par plan</h1>
    <p class="sous-titre-garde">{escape(TITRE)} — ce qu'il faut montrer, dans quel
    ordre, ce qu'il faut dire, et le code HTTP attendu à chaque manipulation.
    Durée visée : {mm} min {ss:02d}.</p>
  </div>
  <dl class="garde-pied">
      <div><dt>Groupe 5</dt><dd>{escape(MEMBRES)}</dd></div>
      <div><dt>Soutenance</dt><dd>23 décembre 2026</dd></div>
      <div><dt>Version</dt><dd>{date.today():%d/%m/%Y}</dd></div>
  </dl>
</div>
"""


def avertissement() -> str:
    return encadre(
        "Ce que ce document est, et ce qu'il n'est pas",
        """
<p>Le sujet demande une « démonstration de l'application ». Ce document est le
<strong>scénario de tournage</strong> de cette démonstration : il fixe l'ordre des
plans, le minutage, les manipulations exactes, les résultats attendus et le texte
à dire. <strong>L'enregistrement vidéo reste à réaliser par le groupe</strong>, en
suivant ce plan ; il n'est pas joint à ce livrable.</p>
<p>Les captures reproduites ici ont été prises sur l'application en
fonctionnement, par un script, et non retouchées : elles montrent exactement ce
que le jury verra.</p>
""",
        classe="reserve",
    )


def planche() -> str:
    cases = []
    for fichier, legende in PLANCHE:
        chemin = CAPTURES / fichier
        if not chemin.exists():
            continue
        relatif = chemin.relative_to(SOURCE.parent).as_posix()
        cases.append(
            f'<figure class="vignette"><img src="../{relatif}" alt="">'
            f"<figcaption>{escape(legende)}</figcaption></figure>"
        )
    return (
        '<section><h2><span class="numero"></span>Planche de contact — les sept pages</h2>'
        "<p>Les sept pages de l'interface, plus l'écran de connexion, dans l'ordre de la "
        "barre latérale. La démonstration les parcourt toutes.</p>"
        f'<div class="planche">{"".join(cases)}</div></section>'
    )


def page_minutage(lignes: list[list[str]], total: int) -> str:
    mm, ss = divmod(total, 60)
    corps = tableau(
        ["Top", "#", "Séquence", "Durée"],
        lignes,
        classe="compacte",
        legende=f"Minutage de la démonstration — total {mm} min {ss:02d}, "
        "additionné depuis les durées annoncées dans chaque séquence.",
    )
    return (
        "<h3>Minutage d'ensemble</h3>"
        f"{corps}"
        "<p>La colonne « Top » donne l'instant de départ de chaque séquence si l'on "
        "enchaîne sans pause. Les séquences 4 et 5 sont le cœur de la démonstration : "
        "en cas de retard, ce sont les séquences 2, 6 et 8 qu'il faut raccourcir, "
        "jamais celles-là.</p>"
    )


def style() -> str:
    return """
<style>
  figure.capture { page-break-inside: avoid; }
  figure.capture img { border: 1px solid #d7dde5; }
  .planche {
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    gap: 4mm 4mm;
    margin-top: 4mm;
  }
  .planche figure { margin: 0; page-break-inside: avoid; }
  .planche img { width: 100%; border: 1px solid #d7dde5; }
  .planche figcaption { font-size: 8pt; margin-top: 0.8mm; }
  .encadre.replique { border-left-color: #0a7a1c; background: #f0f7f1; }
  .encadre.replique .encadre-titre { color: #0a7a1c; }
  .encadre.replique p { font-style: italic; }
</style>
"""


def construire_html() -> tuple[str, int]:
    markdown = SOURCE_MD.read_text(encoding="utf-8")
    lignes, total = minutage(markdown)
    corps = "\n".join(
        [
            page_de_garde(total),
            "<section>"
            '<h2><span class="numero"></span>Préambule et minutage</h2>'
            f"{avertissement()}"
            "<p>La démonstration suit un fil unique : montrer que la plateforme "
            "<em>distingue</em> trois choses que l'on confond souvent — une donnée "
            "fausse, qu'elle refuse ; un dépassement de seuil, qu'elle affirme ; et "
            "une anomalie statistique, qu'elle signale comme une estimation. Les "
            "séquences 4 et 5 établissent cette distinction en direct, devant le "
            "jury, avec les codes HTTP correspondants.</p>"
            f"{page_minutage(lignes, total)}"
            "</section>",
            planche(),
            convertir(markdown),
        ]
    )
    html = f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Démonstration — {escape(TITRE)}</title>
<link rel="stylesheet" href="rapport.css">
{style()}
</head>
<body>
{corps}
</body>
</html>
"""
    return html, total


def main() -> None:
    parseur = argparse.ArgumentParser(description="Construit le guide de demonstration")
    parseur.add_argument("--html", action="store_true", help="HTML seulement, sans PDF")
    arguments = parseur.parse_args()

    SOURCE.mkdir(parents=True, exist_ok=True)
    html, total = construire_html()
    SORTIE_HTML.write_text(typographie(html), encoding="utf-8")
    mm, ss = divmod(total, 60)
    print(f"  {SORTIE_HTML.relative_to(BASE_DIR)} (minutage total : {mm} min {ss:02d})")

    if arguments.html:
        return

    print("Impression PDF (Chrome sans interface)...")
    imprimer_pdf(SORTIE_HTML, SORTIE_PDF)
    taille = SORTIE_PDF.stat().st_size / 1024
    print(f"  {SORTIE_PDF.relative_to(BASE_DIR)} ({taille:.0f} Ko)")


if __name__ == "__main__":
    main()
