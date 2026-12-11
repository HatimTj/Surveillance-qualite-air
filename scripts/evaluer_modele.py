"""Evaluation du composant intelligent sur donnees etiquetees.

Le generateur de mesures simulees injecte des evenements dont la nature est
connue (`evenement_injecte`). Cette colonne sert de verite terrain : on peut
donc mesurer ce que chaque mecanisme detecte reellement, au lieu de l'affirmer.

Protocole
---------
1. Entrainement du detecteur sur une serie SANS evenement (comportement normal).
2. Evaluation sur une serie AVEC evenements, rejouee dans l'ordre chronologique :
   chaque mesure est evaluee avec le seul historique qui la precede, jamais avec
   le futur. C'est le meme chemin de code que l'ingestion reelle.
3. Trois mecanismes sont mesures separement :
   - regle de seuil metier (certaine) ;
   - modele d'anomalie statistique (estimation) ;
   - union des deux, qui est ce que voit l'operateur.

La fenetre temporelle est ANCREE sur un instant fixe (--fin), et non sur
l'heure courante. Sans cela les chiffres bougeraient d'un jour a l'autre : le
simulateur est graine par station, mais la phase des cycles horaire et
hebdomadaire depend de la date de fin, donc une fenetre glissante change les
donnees. Avec l'ancre, le rapport publie se rejoue a l'identique.

Usage :
    python -m scripts.evaluer_modele --jours 7
    python -m scripts.evaluer_modele --fin maintenant    # fenetre glissante
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone

from backend.ai import thresholds
from backend.ai.anomaly import DetecteurAnomalies
from data.simulator import INDICATEURS, generer


def _matrice(vrais: list[bool], predits: list[bool]) -> dict:
    vp = sum(1 for v, p in zip(vrais, predits, strict=True) if v and p)
    fp = sum(1 for v, p in zip(vrais, predits, strict=True) if not v and p)
    fn = sum(1 for v, p in zip(vrais, predits, strict=True) if v and not p)
    vn = sum(1 for v, p in zip(vrais, predits, strict=True) if not v and not p)
    precision = vp / (vp + fp) if (vp + fp) else 0.0
    rappel = vp / (vp + fn) if (vp + fn) else 0.0
    f1 = 2 * precision * rappel / (precision + rappel) if (precision + rappel) else 0.0
    total = vp + fp + fn + vn
    return {
        "vrais_positifs": vp,
        "faux_positifs": fp,
        "faux_negatifs": fn,
        "vrais_negatifs": vn,
        "precision": round(precision, 4),
        "rappel": round(rappel, 4),
        "f1": round(f1, 4),
        "exactitude": round((vp + vn) / total, 4) if total else 0.0,
        "taux_faux_positifs": round(fp / (fp + vn), 4) if (fp + vn) else 0.0,
    }


#: Instant de reference du rapport publie. Fixe, pour que les chiffres du
#: rapport se reproduisent ; voir la note en tete de module.
FIN_REFERENCE = datetime(2026, 12, 1, 0, 0, 0)


def evaluer(jours: int = 7, fin: datetime | None = FIN_REFERENCE) -> dict:
    # 1. Entrainement sur du comportement normal uniquement.
    propre = generer(jours=jours, avec_evenements=False, fin=fin)
    detecteur = DetecteurAnomalies(contamination=0.02, seuil_z=3.5)
    info = detecteur.entrainer([{cle: float(l[cle]) for cle in INDICATEURS} for l in propre])

    # 2. Serie d'evaluation, etiquetee.
    etiquetee = generer(jours=jours, avec_evenements=True, fin=fin)

    historiques: dict[str, list[dict]] = defaultdict(list)
    verite: list[bool] = []
    predit_modele: list[bool] = []
    predit_regle: list[bool] = []
    predit_union: list[bool] = []
    par_type: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "modele": 0, "regle": 0, "union": 0})

    for ligne in etiquetee:
        valeurs = {cle: float(ligne[cle]) for cle in INDICATEURS}
        code = ligne["station_code"]
        historique = historiques[code]

        resultat = detecteur.evaluer(valeurs, historique)
        depassements = [
            d for d in thresholds.evaluer_seuils(valeurs) if d["severite"] != "information"
        ]

        anormal_attendu = bool(ligne["evenement_injecte"])
        verite.append(anormal_attendu)
        predit_modele.append(resultat.est_anomalie)
        predit_regle.append(bool(depassements))
        predit_union.append(resultat.est_anomalie or bool(depassements))

        if anormal_attendu:
            genre = ligne["evenement_injecte"]
            par_type[genre]["total"] += 1
            par_type[genre]["modele"] += int(resultat.est_anomalie)
            par_type[genre]["regle"] += int(bool(depassements))
            par_type[genre]["union"] += int(resultat.est_anomalie or bool(depassements))

        historique.append(valeurs)

    detail_types = {
        genre: {
            "occurrences": valeurs["total"],
            "rappel_modele": round(valeurs["modele"] / valeurs["total"], 4),
            "rappel_regle_seuil": round(valeurs["regle"] / valeurs["total"], 4),
            "rappel_union": round(valeurs["union"] / valeurs["total"], 4),
        }
        for genre, valeurs in sorted(par_type.items())
    }

    return {
        "genere_le": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "protocole": {
            "entrainement": f"{len(propre)} mesures simulees sans evenement injecte",
            "evaluation": f"{len(etiquetee)} mesures simulees avec evenements injectes",
            "jours": jours,
            "fin_fenetre": fin.isoformat() if fin else "heure courante (non reproductible)",
            "stations": len({l['station_code'] for l in etiquetee}),
            "pas": "horaire",
            "rejeu": "chronologique, historique strictement anterieur a chaque mesure",
            "entrainement_modele": info,
        },
        "verite_terrain": {
            "mesures_sous_evenement": sum(verite),
            "mesures_normales": len(verite) - sum(verite),
            "prevalence_pourcent": round(100 * sum(verite) / len(verite), 2),
        },
        "regle_seuil_metier": _matrice(verite, predit_regle),
        "modele_anomalie": _matrice(verite, predit_modele),
        "union_regle_et_modele": _matrice(verite, predit_union),
        "par_type_evenement": detail_types,
    }


def main() -> None:
    parseur = argparse.ArgumentParser(description="Evaluation du composant intelligent")
    parseur.add_argument("--jours", type=int, default=7)
    parseur.add_argument("--json", action="store_true", help="Sortie brute au format JSON")
    parseur.add_argument(
        "--fin",
        default=FIN_REFERENCE.isoformat(),
        help=(
            "Fin de la fenetre evaluee, au format ISO. Valeur par defaut : l'ancre "
            "du rapport publie. 'maintenant' utilise l'heure courante, et les "
            "chiffres ne sont alors plus reproductibles."
        ),
    )
    arguments = parseur.parse_args()

    if arguments.fin == "maintenant":
        fin = None
    else:
        fin = datetime.fromisoformat(arguments.fin).replace(tzinfo=None)

    rapport = evaluer(arguments.jours, fin=fin)
    if arguments.json:
        print(json.dumps(rapport, indent=2, ensure_ascii=False))
        return

    print("=" * 74)
    print("EVALUATION DU COMPOSANT INTELLIGENT")
    print("=" * 74)
    for cle, valeur in rapport["protocole"].items():
        print(f"  {cle:24s} : {valeur}")
    print()
    verite = rapport["verite_terrain"]
    print(f"  Mesures sous evenement   : {verite['mesures_sous_evenement']}")
    print(f"  Mesures normales         : {verite['mesures_normales']}")
    print(f"  Prevalence               : {verite['prevalence_pourcent']} %")
    print()
    entetes = ("Mecanisme", "VP", "FP", "FN", "VN", "Precision", "Rappel", "F1", "TFP")
    print("  {:<26s}{:>5s}{:>5s}{:>5s}{:>6s}{:>11s}{:>9s}{:>8s}{:>8s}".format(*entetes))
    for nom, cle in (
        ("Regle de seuil metier", "regle_seuil_metier"),
        ("Modele d'anomalie", "modele_anomalie"),
        ("Union (vue operateur)", "union_regle_et_modele"),
    ):
        m = rapport[cle]
        print(
            f"  {nom:<26s}{m['vrais_positifs']:>5d}{m['faux_positifs']:>5d}"
            f"{m['faux_negatifs']:>5d}{m['vrais_negatifs']:>6d}"
            f"{m['precision']:>11.3f}{m['rappel']:>9.3f}{m['f1']:>8.3f}"
            f"{m['taux_faux_positifs']:>8.3f}"
        )
    print()
    print("  Rappel par type d'evenement injecte")
    print("  {:<14s}{:>14s}{:>12s}{:>12s}{:>10s}".format(
        "Type", "Occurrences", "Modele", "Seuil", "Union"))
    for genre, valeurs in rapport["par_type_evenement"].items():
        print(
            f"  {genre:<14s}{valeurs['occurrences']:>14d}"
            f"{valeurs['rappel_modele']:>12.3f}{valeurs['rappel_regle_seuil']:>12.3f}"
            f"{valeurs['rappel_union']:>10.3f}"
        )
    print("=" * 74)


if __name__ == "__main__":
    main()
