"""Ajoute les animations au diaporama de soutenance.

pptxgenjs ne sait pas ecrire d'animations : elles sont ajoutees ici, apres
coup, directement dans le XML des diapositives.

Le parti pris est la sobriete, parce qu'une soutenance technique se regarde,
pas un generique :

  * une transition en fondu entre les diapositives ;
  * sur chaque diapositive, les elements apparaissent en fondu les uns apres
    les autres, automatiquement, sans que l'orateur ait a cliquer ;
  * le titre, lui, est present des l'affichage : le jury doit savoir ou il est
    avant que le contenu n'arrive.

Usage :
    python -m scripts.animer_diaporama                     # sur place
    python -m scripts.animer_diaporama --entree a.pptx --sortie b.pptx
"""
from __future__ import annotations

import argparse
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

from backend.app.config import BASE_DIR

DIAPORAMA = BASE_DIR / "livrables" / "presentation-soutenance.pptx"

NS = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'

DUREE_FONDU = 450  # millisecondes
DECALAGE = 120     # millisecondes entre deux elements


def transition() -> etree._Element:
    return etree.fromstring(f'<p:transition {NS} spd="med"><p:fade/></p:transition>')


def _groupe(compteur: list[int], identifiant: int, depart: str, type_noeud: str) -> str:
    """Un element qui apparait en fondu.

    `depart` est la condition de demarrage du groupe ("indefinite" pour attendre
    un clic, un nombre de millisecondes sinon) et `type_noeud` le role que
    PowerPoint lui donne dans le scenario : clickEffect, afterEffect ou
    withEffect. Ce sont exactement les trois valeurs que PowerPoint ecrit
    lui-meme pour « au clic », « apres la precedente » et « avec la
    precedente » ; s'en ecarter expose a une demande de reparation."""

    def suivant() -> int:
        compteur[0] += 1
        return compteur[0]

    a, b, c, d, e = (suivant() for _ in range(5))
    return f"""
<p:par><p:cTn id="{a}" fill="hold">
  <p:stCondLst><p:cond delay="{depart}"/></p:stCondLst>
  <p:childTnLst>
    <p:par><p:cTn id="{b}" fill="hold">
      <p:stCondLst><p:cond delay="0"/></p:stCondLst>
      <p:childTnLst>
        <p:par><p:cTn id="{c}" presetID="10" presetClass="entr" presetSubtype="0"
                      fill="hold" grpId="0" nodeType="{type_noeud}">
          <p:stCondLst><p:cond delay="0"/></p:stCondLst>
          <p:childTnLst>
            <p:set>
              <p:cBhvr>
                <p:cTn id="{d}" dur="1" fill="hold">
                  <p:stCondLst><p:cond delay="0"/></p:stCondLst>
                </p:cTn>
                <p:tgtEl><p:spTgt spid="{identifiant}"/></p:tgtEl>
                <p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst>
              </p:cBhvr>
              <p:to><p:strVal val="visible"/></p:to>
            </p:set>
            <p:animEffect transition="in" filter="fade">
              <p:cBhvr>
                <p:cTn id="{e}" dur="{DUREE_FONDU}"/>
                <p:tgtEl><p:spTgt spid="{identifiant}"/></p:tgtEl>
              </p:cBhvr>
            </p:animEffect>
          </p:childTnLst>
        </p:cTn></p:par>
      </p:childTnLst>
    </p:cTn></p:par>
  </p:childTnLst>
</p:cTn></p:par>"""


def timing(etapes: list[list[int]]) -> etree._Element | None:
    if not etapes:
        return None
    compteur = [2]  # 1 et 2 sont pris par la racine et la sequence principale
    morceaux = []
    for rang, etape in enumerate(etapes):
        for position, identifiant in enumerate(etape):
            if position > 0:
                depart, type_noeud = "0", "withEffect"
            elif rang == 0:
                # le premier bloc attend un clic : l'orateur lance la diapositive
                depart, type_noeud = "indefinite", "clickEffect"
            else:
                depart, type_noeud = str(DECALAGE), "afterEffect"
            morceaux.append(_groupe(compteur, identifiant, depart, type_noeud))
    pas = "".join(morceaux)
    return etree.fromstring(
        f"""<p:timing {NS}>
  <p:tnLst>
    <p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">
      <p:childTnLst>
        <p:seq concurrent="1" nextAc="seek">
          <p:cTn id="2" dur="indefinite" nodeType="mainSeq">
            <p:childTnLst>{pas}</p:childTnLst>
          </p:cTn>
          <p:prevCondLst>
            <p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond>
          </p:prevCondLst>
          <p:nextCondLst>
            <p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond>
          </p:nextCondLst>
        </p:seq>
      </p:childTnLst>
    </p:cTn></p:par>
  </p:tnLst>
</p:timing>"""
    )


def est_titre(forme) -> bool:
    if not forme.is_placeholder:
        return False
    try:
        return forme.placeholder_format.idx == 0 or "TITLE" in str(forme.placeholder_format.type)
    except (AttributeError, ValueError):
        return False


TOLERANCE = 137160  # 0,15 pouce en EMU : deux elements plus proches que cela
                    # appartiennent visiblement au meme bloc


def _boite(forme) -> tuple[int, int, int, int]:
    return (
        forme.left or 0,
        forme.top or 0,
        (forme.left or 0) + (forme.width or 0),
        (forme.top or 0) + (forme.height or 0),
    )


def _voisines(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return (
        a[0] - TOLERANCE < b[2]
        and b[0] - TOLERANCE < a[2]
        and a[1] - TOLERANCE < b[3]
        and b[1] - TOLERANCE < a[3]
    )


def etapes_de(diapositive) -> list[list[int]]:
    """Regroupe les formes en blocs visuels : une carte et son texte apparaissent
    ensemble, pas l'une apres l'autre."""
    formes = [
        forme
        for forme in diapositive.shapes
        if not est_titre(forme) and forme.left is not None
    ]
    blocs: list[dict] = []
    for forme in formes:
        boite = _boite(forme)
        fusion = [b for b in blocs if _voisines(b["boite"], boite)]
        if fusion:
            garde = fusion[0]
            for autre in fusion[1:]:
                garde["ids"] += autre["ids"]
                garde["boite"] = (
                    min(garde["boite"][0], autre["boite"][0]),
                    min(garde["boite"][1], autre["boite"][1]),
                    max(garde["boite"][2], autre["boite"][2]),
                    max(garde["boite"][3], autre["boite"][3]),
                )
                blocs.remove(autre)
            garde["ids"].append(forme.shape_id)
            garde["boite"] = (
                min(garde["boite"][0], boite[0]),
                min(garde["boite"][1], boite[1]),
                max(garde["boite"][2], boite[2]),
                max(garde["boite"][3], boite[3]),
            )
        else:
            blocs.append({"ids": [forme.shape_id], "boite": boite})
    # ordre de lecture : de haut en bas, puis de gauche a droite
    blocs.sort(key=lambda b: (round(b["boite"][1] / 457200), b["boite"][0]))
    return [bloc["ids"] for bloc in blocs]


def animer(entree: Path, sortie: Path) -> tuple[int, int]:
    presentation = Presentation(str(entree))
    total = 0
    for diapositive in presentation.slides:
        etapes = etapes_de(diapositive)
        element = diapositive._element
        for balise in ("p:transition", "p:timing"):
            for ancien in element.findall(qn(balise)):
                element.remove(ancien)
        element.append(transition())
        bloc = timing(etapes)
        if bloc is not None:
            element.append(bloc)
        total += len(etapes)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    presentation.save(str(sortie))
    return len(presentation.slides._sldIdLst), total


def main() -> None:
    parseur = argparse.ArgumentParser(description="Ajoute les animations au diaporama")
    parseur.add_argument("--entree", default=str(DIAPORAMA))
    parseur.add_argument("--sortie", default=None)
    arguments = parseur.parse_args()

    entree = Path(arguments.entree)
    sortie = Path(arguments.sortie) if arguments.sortie else entree
    diapositives, animations = animer(entree, sortie)
    print(f"  {sortie.name} : {diapositives} diapositives, {animations} apparitions en fondu")
    print(f"  soit {animations / diapositives:.1f} etape(s) par diapositive")


if __name__ == "__main__":
    main()
