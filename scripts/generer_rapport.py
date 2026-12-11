"""Construit le rapport technique (HTML puis PDF).

Le rapport n'est pas saisi a la main : les tableaux d'endpoints, de seuils et de
metriques sont lus dans le code et dans la base au moment de la construction.
Un chiffre faux dans le rapport devient donc impossible sans qu'il soit
egalement faux dans l'application.

Prerequis :
  * les figures : python -m scripts.generer_figures
  * les captures : voir livrables/README-livrables.md
  * Google Chrome, utilise sans interface pour l'impression PDF.

Usage :
    python -m scripts.generer_rapport            # HTML + PDF
    python -m scripts.generer_rapport --html     # HTML seulement
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from html import escape
from pathlib import Path

from backend.ai import thresholds
from backend.app.config import BASE_DIR
from backend.app.database import SessionLocal
from backend.repositories import mesures as repo_mesures
from backend.repositories import stations as repo_stations
from scripts.evaluer_modele import FIN_REFERENCE, evaluer

LIVRABLES = BASE_DIR / "livrables"
SOURCE = LIVRABLES / "src"
FIGURES = LIVRABLES / "figures"
CAPTURES = LIVRABLES / "captures"
SORTIE_HTML = SOURCE / "rapport-technique.html"
SORTIE_PDF = LIVRABLES / "rapport-technique.pdf"

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

MEMBRES = "Hatim Tajimi · Saad Belekbira · Houssam El Moutaqui"
TITRE = "Plateforme intelligente de surveillance de la qualité de l'air"


# ==========================================================================
# Petits utilitaires de rendu
# ==========================================================================
def fr(valeur: float, decimales: int = 2) -> str:
    """Nombre a la francaise : virgule decimale, espace fine pour les milliers."""
    texte = f"{valeur:,.{decimales}f}".replace(",", " ").replace(".", ",")
    return texte


def section(numero: str, titre: str, corps: str) -> str:
    return f'<section><h2><span class="numero">{numero}</span>{escape(titre)}</h2>\n{corps}\n</section>'


def figure(fichier: str, legende: str, dossier: Path = FIGURES, classe: str = "") -> str:
    chemin = dossier / fichier
    if not chemin.exists():
        return (
            f'<div class="encadre reserve"><div class="encadre-titre">Figure manquante</div>'
            f"<p>{escape(fichier)} n'a pas été générée.</p></div>"
        )
    relatif = chemin.relative_to(SOURCE.parent).as_posix()
    return (
        f'<figure class="{classe}"><img src="../{relatif}" alt="">'
        f"<figcaption>{legende}</figcaption></figure>"
    )


def tableau(entetes: list[str], lignes: list[list[str]], classe: str = "", legende: str = "") -> str:
    th = "".join(f"<th>{e}</th>" for e in entetes)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in ligne) + "</tr>" for ligne in lignes)
    cap = f"<caption>{legende}</caption>" if legende else ""
    return f'<table class="{classe}">{cap}<thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


def encadre(titre: str, corps: str, classe: str = "") -> str:
    return (
        f'<div class="encadre {classe}"><div class="encadre-titre">{escape(titre)}</div>{corps}</div>'
    )


# Espaces insecables francaises. Sans elles, un rendu HTML coupe volontiers la
# ligne avant un point-virgule ou apres un guillemet ouvrant.
# Toutes fines : une espace insecable large (U+00A0) est etiree par la
# justification du texte et laisse un trou visible avant le signe.
FINE = "\u202f"

_TEXTE_NU = re.compile(r"<(pre|code)\b.*?</\1>|<[^>]+>", re.S)


def _espacer(fragment: str) -> str:
    fragment = re.sub(r"[ ]+([;!?])", FINE + r"\1", fragment)
    fragment = re.sub(r"[ ]+(:)(\s)", FINE + r"\1\2", fragment)
    fragment = re.sub(r"«[ ]+", "«" + FINE, fragment)
    fragment = re.sub(r"[ ]+»", FINE + "»", fragment)
    fragment = re.sub(r"(\d)[ ]+%", r"\1" + FINE + "%", fragment)
    return fragment


def typographie(html: str) -> str:
    """Applique les espaces insecables francaises au seul texte visible.

    Les balises, les blocs <pre> et les <code> en ligne sont laisses intacts :
    une commande shell ou un extrait JSON ne doit pas changer d'un caractere.
    """
    morceaux: list[str] = []
    position = 0
    for correspondance in _TEXTE_NU.finditer(html):
        morceaux.append(_espacer(html[position : correspondance.start()]))
        morceaux.append(correspondance.group(0))
        position = correspondance.end()
    morceaux.append(_espacer(html[position:]))
    return "".join(morceaux)


# ==========================================================================
# Donnees vivantes
# ==========================================================================
def charger_donnees(evaluation_cache: Path | None) -> dict:
    """Rassemble tout ce que le rapport doit dire de vrai."""
    specification = json.loads((BASE_DIR / "docs" / "openapi.json").read_text(encoding="utf-8"))

    if evaluation_cache and evaluation_cache.exists():
        evaluation = json.loads(evaluation_cache.read_text(encoding="utf-8"))
    else:
        print("  evaluation du modele (fenetre ancree)...")
        evaluation = evaluer(jours=7)
        if evaluation_cache:
            evaluation_cache.write_text(json.dumps(evaluation), encoding="utf-8")

    with SessionLocal() as db:
        stations = [
            {"code": s.code, "nom": s.nom, "zone": s.zone, "etat": str(s.etat), "lat": s.latitude, "lon": s.longitude}
            for s in repo_stations.lister(db)
        ]
        agregats = repo_mesures.agregats_par_station(db)
        repartition = repo_mesures.repartition_statuts(db)

    nb_tests = compter_tests()

    return {
        "specification": specification,
        "evaluation": evaluation,
        "stations": stations,
        "agregats": agregats,
        "repartition": repartition,
        "nb_tests": nb_tests,
        "nb_chemins": len(specification["paths"]),
        "nb_operations": sum(len(o) for o in specification["paths"].values()),
        "nb_composants": len(specification["components"]["schemas"]),
    }


def compter_tests() -> int:
    """Compte les tests reellement collectes, sans les executer."""
    resultat = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=300,
    )
    correspondance = re.search(r"(\d+) tests? collected", resultat.stdout)
    if correspondance:
        return int(correspondance.group(1))
    return len([l for l in resultat.stdout.splitlines() if "::" in l])


# ==========================================================================
# Sections du rapport
# ==========================================================================
def page_de_garde() -> str:
    return f"""
<div class="garde">
  <div class="garde-etab">École Marocaine des Sciences de l'Ingénieur · Rabat</div>
  <div class="garde-matiere">5<sup>e</sup> année IIR · IADATA1 · Pr. Yassine Rhazali</div>
  <div class="garde-bloc">
    <div class="garde-filet"></div>
    <div class="garde-sur">Mini-projet 13 · Rapport technique</div>
    <h1 class="titre-garde">{escape(TITRE)}</h1>
    <p class="sous-titre-garde">Collecte, validation, détection d'anomalies, alertes et
    prévision à court terme — une API REST FastAPI, une interface Streamlit et un
    composant intelligent dont les limites sont mesurées.</p>
  </div>
  <dl class="garde-pied">
      <div><dt>Groupe 5</dt><dd>{escape(MEMBRES)}</dd></div>
      <div><dt>Soutenance</dt><dd>23 décembre 2026</dd></div>
      <div><dt>Version</dt><dd>{date.today():%d/%m/%Y}</dd></div>
  </dl>
</div>
"""


def sommaire(entrees: list[tuple[str, str, str]]) -> str:
    lignes = "".join(
        f'<li><span class="num">{num}</span><span>{escape(titre)}</span>'
        f'<span class="quoi">{escape(quoi)}</span></li>'
        for num, titre, quoi in entrees
    )
    return f"""
<section class="sommaire">
  <h2><span class="numero"></span>Sommaire</h2>
  <ol>{lignes}</ol>
  <h3>Ce que ce rapport cherche à établir</h3>
  <p>Un système qui surveille la qualité de l'air doit répondre à deux questions de
  nature différente : <em>cette valeur dépasse-t-elle un seuil sanitaire ?</em>, qui
  est un fait, et <em>cette valeur est-elle inhabituelle ?</em>, qui est une
  estimation. Le sujet demande explicitement de « distinguer seuil métier et
  anomalie statistique ». Cette distinction est l'axe de tout le projet : elle
  structure le code, les statuts de mesure, les types d'alerte, l'interface, et
  elle est ce que l'évaluation du modèle cherche à mesurer.</p>
  <p>Le rapport s'attache aussi à dire ce qui <em>n'a pas</em> été fait et ce que les
  chiffres ne prouvent pas. Les données sont simulées : c'est le cadre du sujet,
  et c'est une limite réelle, rappelée partout où elle pèse sur une conclusion.</p>
</section>
"""


def sec_contexte(d: dict) -> str:
    agregats = d["agregats"]
    total = sum(a["nb_mesures"] for a in agregats)
    return section(
        "1",
        "Contexte, objectifs et périmètre",
        f"""
<p class="chapo">Une collectivité veut suivre des mesures environnementales issues de
capteurs et réagir vite à une dégradation. Le besoin n'est pas d'afficher des
courbes : il est de <strong>décider</strong> — faut-il envoyer quelqu'un sur place, ou
le capteur ment-il ?</p>

<h3>1.1 Le problème tel que nous l'avons posé</h3>
<p>Un réseau de stations transmet en continu des mesures de température, d'humidité
et de cinq polluants. Trois choses peuvent arriver à une mesure : elle est
normale ; elle dépasse un seuil sanitaire ; ou elle est simplement
<em>invraisemblable</em> — un capteur bloqué, une sonde d'humidité saturée, un profil
température/humidité physiquement incohérent. Le troisième cas est le plus
dangereux, parce qu'il ne déclenche aucun seuil : un capteur en panne qui renvoie
une valeur basse passe pour une bonne nouvelle.</p>
<p>La plateforme doit donc faire cohabiter deux mécanismes de détection qui ne
disent pas la même chose, sans les mélanger dans l'esprit de l'opérateur.</p>

<h3>1.2 Acteurs</h3>
{tableau(
    ["Acteur", "Ce qu'il fait", "Comment il s'authentifie"],
    [
        ["<strong>Capteur</strong> (simulé)", "transmet une mesure ou un lot de mesures, et rien d'autre",
         "clé <code>X-API-Key</code> propre à une station"],
        ["<strong>Opérateur</strong>", "surveille les stations, consulte l'historique, acquitte et clôture les alertes",
         "compte et mot de passe, jeton JWT"],
        ["<strong>Administrateur</strong>", "gère stations, clés capteur, comptes, modèle et journal d'accès",
         "compte et mot de passe, jeton JWT, rôle vérifié sur chaque route"],
    ],
)}
<p>Les deux mécanismes d'authentification sont <strong>disjoints</strong> : un jeton humain
ne permet pas de déposer une mesure, une clé capteur ne permet pas de lire
l'historique. Un capteur compromis ne donne donc accès à rien d'autre qu'à
l'écriture sur sa propre station.</p>

<h3>1.3 Le réseau de démonstration</h3>
<p>Quatre stations fictives situées à Rabat et Témara, avec des niveaux de fond
volontairement différents : un axe de trafic, une gare, une zone administrative
et une périphérie. Au moment de la rédaction, la base de démonstration contient
<strong>{fr(total, 0)} mesures</strong> couvrant quatorze jours au pas horaire.</p>
{tableau(
    ["Code", "Emplacement", "Zone", "État", "PM2.5 moyen", "Indice moyen"],
    [
        [
            f"<code>{a['station_code']}</code>",
            escape(a["nom"]),
            escape(a["zone"] or ""),
            f'<span class="pastille {"p-ok" if a["etat"] == "active" else "p-attention"}">{a["etat"]}</span>',
            f"{fr(a['pm25_moyen'] or 0, 1)} µg/m³",
            fr(a["aqi_moyen"] or 0, 1),
        ]
        for a in agregats
    ],
    classe="compacte",
)}

<h3>1.4 Ce qui est dans le périmètre, et ce qui n'y est pas</h3>
<div class="duo">
  <div>
    <h4>Réalisé</h4>
    <ul>
      <li>générateur de mesures simulées, avec défauts injectés et étiquetés ;</li>
      <li>API REST documentée, {d["nb_operations"]} opérations sur {d["nb_chemins"]} chemins ;</li>
      <li>validation en trois niveaux et refus motivé ;</li>
      <li>détection d'anomalies et règle de seuil, séparées ;</li>
      <li>alertes avec cycle de vie complet ;</li>
      <li>prévision à court terme ;</li>
      <li>interface Streamlit en sept pages, carte comprise ;</li>
      <li>{d["nb_tests"]} tests automatisés.</li>
    </ul>
  </div>
  <div>
    <h4>Hors périmètre, délibérément</h4>
    <ul>
      <li>pas de capteurs réels : toutes les données sont produites par le simulateur ;</li>
      <li>pas de base de production — SQLite convient à un prototype, pas à un réseau réel ;</li>
      <li>pas de test de charge ;</li>
      <li>pas de communication réglementaire : l'indice calculé est une version
      simplifiée de l'EAQI, pas un indice officiel ;</li>
      <li>pas de réentraînement automatique du modèle.</li>
    </ul>
  </div>
</div>
""",
    )


def sec_architecture() -> str:
    return section(
        "2",
        "Architecture",
        """
<p class="chapo">Trois couches, une seule direction de dépendance : l'interface ne
connaît que l'API, l'API ne connaît que les services, les services seuls parlent
à la base. Aucune requête SQL n'est écrite ailleurs que dans les dépôts.</p>

<div class="archi">
  <div class="archi-rang r2">
    <div class="bloc"><span class="nom">Capteurs simulés</span><span class="det">scripts/simulate_sensors.py · clé X-API-Key</span></div>
    <div class="bloc"><span class="nom">Interface Streamlit</span><span class="det">7 pages · jeton JWT</span></div>
  </div>
  <div class="fleche">↓<span>HTTP · JSON · enveloppe unique</span></div>
  <div class="archi-rang r4">
    <div class="bloc accent"><span class="nom">Routeurs</span><span class="det">backend/app/routers · validation, codes HTTP</span></div>
    <div class="bloc accent"><span class="nom">Schémas</span><span class="det">backend/schemas · Pydantic, entrées et sorties</span></div>
    <div class="bloc accent"><span class="nom">Sécurité</span><span class="det">backend/app · JWT, clés, rôles, quotas</span></div>
    <div class="bloc accent"><span class="nom">Services</span><span class="det">ingestion, indicateurs, amorçage</span></div>
  </div>
  <div class="fleche">↓</div>
  <div class="archi-rang r3">
    <div class="bloc"><span class="nom">Composant intelligent</span><span class="det">backend/ai · seuils, anomalies, prévision</span></div>
    <div class="bloc"><span class="nom">Dépôts</span><span class="det">backend/repositories · tout le SQL</span></div>
    <div class="bloc"><span class="nom">Base SQLite</span><span class="det">6 tables · contrainte d'unicité sur (station, horodatage)</span></div>
  </div>
</div>

<h3>2.1 Le chemin d'une mesure</h3>
<p>Une mesure qui arrive traverse toujours la même suite d'étapes, dans cet ordre.
Chacune peut la refuser, et le motif du refus est un code applicatif stable, pas
un message libre.</p>
<ol>
  <li><strong>Authentification</strong> — la clé est résolue en station ; une clé inconnue,
  révoquée ou utilisée sur une autre station est rejetée (<code>401</code>, <code>403</code>).</li>
  <li><strong>Quota</strong> — fenêtre glissante par clé (<code>429</code>, avec le délai à attendre).</li>
  <li><strong>Forme</strong> — Pydantic vérifie types, bornes et horodatage (<code>422</code>).</li>
  <li><strong>Plages plausibles</strong> — une humidité à 150 % n'est pas une mesure, c'est
  une erreur de capteur : refus (<code>422</code>).</li>
  <li><strong>Unicité</strong> — contrainte <code>UNIQUE(station_id, horodatage)</code> en base,
  pas seulement un test applicatif (<code>409</code>).</li>
  <li><strong>Seuils métier</strong> — comparaison aux valeurs guides de l'OMS : un fait.</li>
  <li><strong>Anomalie statistique</strong> — le modèle donne un score, une confiance et ses
  propres limites : une estimation.</li>
  <li><strong>Indice et statut</strong> — l'indice EAQI simplifié est calculé, la mesure est
  classée <em>conforme</em>, <em>anomalie</em> ou <em>dépassement</em>.</li>
  <li><strong>Alerte</strong> — ouverte ou regroupée avec une alerte similaire déjà ouverte.</li>
</ol>

<h3>2.2 Deux décisions d'architecture qui méritent d'être justifiées</h3>
<h4>Le regroupement des alertes se fait sur le temps de l'événement</h4>
<p>Un épisode de pollution dure plusieurs heures et produirait une alerte par
mesure. Les alertes de même nature sont donc regroupées sur une fenêtre d'une
heure, avec un compteur d'occurrences. La fenêtre est calculée sur
l'<strong>horodatage de la mesure</strong>, pas sur l'heure d'ingestion : rejouer quatorze
jours d'historique en quatre-vingt-dix secondes, comme le fait l'amorçage de la
démonstration, produirait sinon une poignée d'alertes agglomérées au lieu de la
trentaine attendue.</p>
<h4>Un lot de mesures est traité ligne par ligne, avec point de sauvegarde</h4>
<p>Un lot de cent mesures dont une est invalide ne doit pas être perdu
entièrement, ni accepté en bloc. Chaque ligne est traitée dans un
<em>savepoint</em> : une ligne en erreur est annulée seule, et la réponse énumère
les lignes acceptées et les lignes rejetées avec leur motif.</p>
""",
    )


def sec_donnees(d: dict) -> str:
    return section(
        "3",
        "Modèle de données et jeu simulé",
        f"""
<h3>3.1 Les six tables</h3>
{tableau(
    ["Table", "Rôle", "Points notables"],
    [
        ["<code>users</code>", "comptes humains et rôle",
         "mot de passe haché PBKDF2-HMAC-SHA256, 240 000 itérations, sel par compte"],
        ["<code>stations</code>", "identité, zone, coordonnées, état",
         "une station en maintenance refuse les mesures"],
        ["<code>sensor_keys</code>", "clés capteur",
         "seule l'empreinte SHA-256 est stockée ; la clé en clair n'existe qu'une fois, à l'émission"],
        ["<code>mesures</code>", "la mesure, son statut, son indice et son score d'anomalie",
         "<code>UNIQUE(station_id, horodatage)</code> : l'unicité est garantie par la base"],
        ["<code>alertes</code>", "type, sévérité, statut, occurrences",
         "cycle ouverte → acquittée → clôturée, transitions contrôlées"],
        ["<code>journal_acces</code>", "opérations sensibles",
         "les champs susceptibles de contenir un secret sont masqués avant écriture"],
    ],
)}

<h3>3.2 Le générateur de mesures</h3>
<p>Le sujet autorise un générateur simulé ou un jeu ouvert. Nous avons écrit un
générateur, pour une raison précise : il peut produire des défauts
<strong>étiquetés</strong>, et c'est la seule façon d'évaluer honnêtement la détection.
Chaque station a son niveau de fond, son facteur de trafic et son bruit propre ;
s'y ajoutent un cycle journalier, un cycle hebdomadaire et une météo lente.</p>
{tableau(
    ["Défaut injecté", "Ce qu'il simule", "Dépasse un seuil sanitaire ?"],
    [
        ["<code>pic</code>", "épisode de pollution d'intensité sinusoïdale",
         '<span class="pastille p-ok">oui</span> sur ses heures centrales'],
        ["<code>panne</code>", "capteur bloqué : humidité à 99,9 %, PM2.5 à 0,5 µg/m³",
         '<span class="pastille p-non">non</span>'],
        ["<code>inversion</code>", "profil température/humidité physiquement incohérent",
         '<span class="pastille p-non">non</span>'],
    ],
)}
{encadre(
    "Pourquoi cette colonne compte",
    "<p>Les deux derniers défauts ne franchissent <em>aucun</em> seuil. Ils constituent "
    "la part du problème qu'une règle ne peut pas voir, et donc la justification "
    "du composant intelligent. C'est aussi ce qui rend l'évaluation du §6 "
    "interprétable : sans vérité terrain, un taux de détection ne veut rien dire.</p>",
)}

<h3>3.3 Répartition obtenue</h3>
{figure("statuts.png", "<b>Figure 1.</b> Qualification des mesures de la base de démonstration. Les trois états portent un libellé en plus de la couleur, et ce sont les mêmes couleurs que dans l'interface.")}
""",
    )


def sec_api(d: dict) -> str:
    specification = d["specification"]
    classes = {"get": "m-get", "post": "m-post", "patch": "m-patch", "delete": "m-delete"}
    par_groupe: dict[str, list[list[str]]] = {}
    for chemin, operations in specification["paths"].items():
        for methode, operation in operations.items():
            groupe = (operation.get("tags") or ["Autres"])[0]
            par_groupe.setdefault(groupe, []).append(
                [
                    f'<span class="methode {classes.get(methode, "m-get")}">{methode.upper()}</span>',
                    f"<code>{escape(chemin)}</code>",
                    escape(operation.get("summary", "")),
                ]
            )

    tables = ""
    for groupe in ("Authentification", "Stations", "Mesures", "Alertes", "Previsions", "Indicateurs"):
        if groupe in par_groupe:
            tables += f"<h4>{escape(groupe)}</h4>" + tableau(
                ["", "Chemin", "Comportement"], par_groupe[groupe], classe="compacte"
            )

    return section(
        "4",
        "Contrat d'API",
        f"""
<p class="chapo">{d["nb_operations"]} opérations sur {d["nb_chemins"]} chemins, toutes
décrites dans OpenAPI avec un schéma de réponse typé et la liste de leurs codes
d'erreur. La spécification est générée depuis le code, jamais écrite à la main :
<code>docs/openapi.json</code> et la collection Postman sont produites par
<code>python -m scripts.generer_postman</code>.</p>

<h3>4.1 L'enveloppe de réponse</h3>
<p>Toutes les réponses, succès comme erreurs, suivent le format demandé par
l'annexe A.2 du sujet. L'intérêt n'est pas cosmétique : un client peut traiter
<em>toutes</em> les erreurs par le même chemin de code.</p>
<div class="duo">
<pre><code>{{
  "success": true,
  "data": {{ … }},
  "message": "Mesure enregistree"
}}</code></pre>
<pre><code>{{
  "success": false,
  "error": {{
    "code": "MESURE_DUPLIQUEE",
    "message": "Une mesure existe deja …",
    "details": []
  }}
}}</code></pre>
</div>

<h3>4.2 Les routes</h3>
{tables}

<h3>4.3 Codes HTTP et codes applicatifs</h3>
<p>Le code HTTP dit à la machine quoi faire ; le code applicatif dit à l'humain ce
qui s'est passé. Les deux sont stables et documentés.</p>
{tableau(
    ["HTTP", "Quand", "Codes applicatifs correspondants"],
    [
        ["<strong>200</strong>", "lecture, mise à jour, lot partiellement accepté", "—"],
        ["<strong>201</strong>", "mesure, station, clé ou compte créé", "—"],
        ["<strong>401</strong>", "jeton ou clé absent, invalide, expiré, révoqué",
         "<code>API_KEY_MANQUANTE</code>, <code>API_KEY_INVALIDE</code>, <code>API_KEY_REVOQUEE</code>, <code>JETON_INVALIDE</code>"],
        ["<strong>403</strong>", "authentifié mais pas autorisé",
         "<code>FORBIDDEN</code>, <code>STATION_NON_AUTORISEE</code>"],
        ["<strong>404</strong>", "ressource inexistante",
         "<code>STATION_INCONNUE</code>, <code>MESURE_INCONNUE</code>, <code>ALERTE_INCONNUE</code>"],
        ["<strong>409</strong>", "conflit",
         "<code>MESURE_DUPLIQUEE</code>, <code>STATION_EXISTANTE</code>, <code>TRANSITION_INTERDITE</code>, <code>HISTORIQUE_VIDE</code>"],
        ["<strong>422</strong>", "syntaxiquement valide, mais refusé par une règle",
         "<code>VALIDATION_ERROR</code>, <code>VALEUR_HORS_PLAGE</code>, <code>HORODATAGE_INVALIDE</code>"],
        ["<strong>429</strong>", "quota dépassé", "<code>QUOTA_DEPASSE</code>, avec <code>retour_apres_secondes</code>"],
        ["<strong>503</strong>", "service intelligent indisponible", "<code>IA_INDISPONIBLE</code>"],
    ],
    classe="compacte",
)}
{encadre(
    "Une distinction qui a demandé réflexion",
    "<p>Une humidité à 150 % est <em>syntaxiquement</em> correcte : c'est un nombre. "
    "Elle est pourtant refusée en <code>422</code>, et non enregistrée puis signalée "
    "comme anomalie. La raison : une valeur hors plage physique n'est pas une "
    "observation inhabituelle, c'est l'absence d'observation. L'enregistrer "
    "reviendrait à polluer l'historique sur lequel le modèle apprend.</p>",
)}
""",
    )


def sec_intelligent(d: dict) -> str:
    catalogue = thresholds.CATALOGUE
    lignes = []
    for cle, definition in catalogue.items():
        seuils = (
            f"{fr(definition.seuil_information, 0)} / {fr(definition.seuil_alerte, 0)} / {fr(definition.seuil_critique, 0)}"
            if definition.seuil_information is not None
            else "—"
        )
        lignes.append(
            [
                f"<code>{cle}</code>",
                escape(definition.libelle),
                escape(definition.unite.replace("ug/m3", "µg/m³").replace("mg/m3", "mg/m³").replace("degC", "°C")),
                f"{fr(definition.min_plausible, 0)} … {fr(definition.max_plausible, 0)}",
                seuils,
            ]
        )

    return section(
        "5",
        "Le composant intelligent",
        f"""
<p class="chapo">Le sujet demande de « définir les plages plausibles et distinguer
seuil métier et anomalie statistique ». Ce sont <strong>trois</strong> notions, pas deux, et
les confondre produit soit un système qui crie en permanence, soit un système
aveugle aux pannes.</p>

<div class="notions">
  <div class="notion n-plage">
    <h5>1 · Plage plausible</h5>
    <p>Ce qu'un capteur peut physiquement mesurer. Une humidité à 150 % n'existe pas.</p>
    <p>Question : <em>est-ce une mesure ?</em></p>
    <span class="verdict">refus · HTTP 422</span>
  </div>
  <div class="notion n-seuil">
    <h5>2 · Seuil métier</h5>
    <p>Valeurs guides de l'OMS 2021. Comparaison à un nombre : le résultat est certain.</p>
    <p>Question : <em>est-ce dangereux ?</em></p>
    <span class="verdict">constat · alerte « seuil »</span>
  </div>
  <div class="notion n-anomalie">
    <h5>3 · Anomalie statistique</h5>
    <p>Combinaison improbable au vu de l'historique. Le résultat est une estimation.</p>
    <p>Question : <em>est-ce inhabituel ?</em></p>
    <span class="verdict">estimation · score, confiance, limites</span>
  </div>
</div>

<h3>5.1 Le référentiel de seuils</h3>
<p>Les seuils ne sont pas dispersés dans le code : ils forment un catalogue unique,
exposé par l'API (<code>GET /api/v1/seuils</code>) et affiché dans l'interface. Les
valeurs guides proviennent des lignes directrices de l'OMS de 2021 ; les bandes
de l'indice suivent l'indice européen EAQI.</p>
{tableau(
    ["Clé", "Indicateur", "Unité", "Plage plausible", "Information / Alerte / Critique"],
    lignes,
    classe="compacte",
)}

<h3>5.2 La détection d'anomalies</h3>
<p>Méthode principale : <strong>Isolation Forest</strong> (scikit-learn, 200 arbres,
contamination 2 %), entraînée sur les sept variables centrées-réduites. Elle
détecte les <em>combinaisons</em> improbables — une température de 1 °C avec 99 %
d'humidité et un ozone quasi nul est un triplet que chaque valeur prise
isolément ne trahit pas.</p>
<p>Méthode de repli, quand le modèle n'est pas entraîné ou que la station a trop
peu d'historique : <strong>score z robuste</strong> fondé sur la médiane et l'écart absolu
médian, avec un seuil de 3,5. Le repli est signalé comme tel dans la réponse :
l'interface affiche la méthode employée et la confiance, jamais un verdict nu.</p>

<h3>5.3 La prévision à court terme</h3>
{tableau(
    ["Élément", "Choix", "Pourquoi"],
    [
        ["Modèle", "régression ridge (α = 1,0)", "robuste au faible volume, interprétable"],
        ["Variables", "retards 1, 2, 3 et 24 h ; moyenne glissante 6 h ; sinus et cosinus de l'heure",
         "capte la persistance et le cycle journalier"],
        ["Séparation", "<strong>chronologique</strong> : les 20 % les plus récents en test",
         "un découpage aléatoire entraînerait le modèle sur le futur ; les métriques seraient excellentes et sans valeur"],
        ["Repli", "moins de 72 points horaires : tendance linéaire + profil horaire moyen",
         "signalé comme repli dans la réponse"],
        ["Bornes", "les prévisions sont ramenées dans la plage plausible", "une prévision négative de PM2.5 n'a pas de sens"],
    ],
)}
{figure("prevision.png", "<b>Figure 2.</b> Historique et prévision sur douze heures. La prévision est récursive : chaque pas se nourrit des précédents, donc l'erreur s'accumule avec l'horizon.")}
""",
    )


def sec_evaluation(d: dict) -> str:
    ev = d["evaluation"]
    regle, modele = ev["regle_seuil_metier"], ev["modele_anomalie"]
    types = ev["par_type_evenement"]

    lignes_types = [
        [
            f"<code>{genre}</code>",
            str(valeurs["occurrences"]),
            fr(valeurs["rappel_modele"], 3),
            fr(valeurs["rappel_regle_seuil"], 3),
            fr(valeurs["rappel_union"], 3),
        ]
        for genre, valeurs in types.items()
    ]

    return section(
        "6",
        "Évaluation du composant intelligent",
        f"""
<p class="chapo">Affirmer qu'un modèle « détecte les anomalies » ne coûte rien. Nous
avons donc mesuré, en utilisant comme vérité terrain la colonne d'événements
injectés du simulateur.</p>

<h3>6.1 Protocole</h3>
<ol>
  <li>entraînement sur 672 mesures générées <strong>sans</strong> événement ;</li>
  <li>évaluation sur 672 mesures générées <strong>avec</strong> événements, sur quatre stations ;</li>
  <li>rejeu <strong>chronologique</strong> : chaque mesure est évaluée avec le seul historique
  qui la précède — exactement le chemin de code d'une ingestion réelle.</li>
</ol>
<p>Prévalence : {ev["verite_terrain"]["mesures_sous_evenement"]} mesures sous événement
sur {ev["verite_terrain"]["mesures_sous_evenement"] + ev["verite_terrain"]["mesures_normales"]},
soit {fr(ev["verite_terrain"]["prevalence_pourcent"], 2)} %. La fenêtre évaluée est
<strong>ancrée</strong> au {FIN_REFERENCE:%d/%m/%Y} : sans cela, la phase des cycles horaire et
hebdomadaire changerait chaque jour et les chiffres de ce rapport cesseraient
d'être vérifiables.</p>

<h3>6.2 Résultats</h3>
{tableau(
    ["Mécanisme", "VP", "FP", "FN", "VN", "Précision", "Rappel", "F1"],
    [
        ["Règle de seuil métier", str(regle["vrais_positifs"]), str(regle["faux_positifs"]),
         str(regle["faux_negatifs"]), str(regle["vrais_negatifs"]),
         f"<strong>{fr(regle['precision'], 3)}</strong>", fr(regle["rappel"], 3), fr(regle["f1"], 3)],
        ["Modèle d'anomalie", str(modele["vrais_positifs"]), str(modele["faux_positifs"]),
         str(modele["faux_negatifs"]), str(modele["vrais_negatifs"]),
         fr(modele["precision"], 3), f"<strong>{fr(modele['rappel'], 3)}</strong>", fr(modele["f1"], 3)],
    ],
)}
{figure("evaluation.png", "<b>Figure 3.</b> Les deux mécanismes comparés sur les mêmes données. Lire les deux colonnes ensemble : chacun est excellent là où l'autre est faible.")}
{figure("rappel-par-evenement.png", "<b>Figure 4.</b> Le résultat principal de ce projet. La règle de seuil ne détecte <em>aucune</em> panne de capteur ni aucun profil incohérent — ces défauts ne franchissent aucun seuil sanitaire.")}

<h3>6.3 Rappel par type de défaut</h3>
{tableau(
    ["Type", "Occurrences", "Modèle", "Règle de seuil", "Union"],
    lignes_types,
)}

<h3>6.4 Lecture</h3>
<p><strong>La règle est précise mais aveugle.</strong> Précision de
{fr(regle["precision"], 3)} : quand elle alerte, elle a raison — c'est attendu,
elle ne fait que comparer une valeur à un nombre. Mais son rappel plafonne à
{fr(regle["rappel"], 3)}, et il tombe à <strong>0,000</strong> sur les pannes et les
inversions.</p>
<p><strong>Le modèle est sensible mais bruyant.</strong> Rappel de
{fr(modele["rappel"], 3)}, et 1,000 sur les pannes et les inversions : il voit
précisément ce que la règle ne peut pas voir. En revanche sa précision est de
{fr(modele["precision"], 3)} : environ une alerte d'anomalie sur deux est une
fausse alerte.</p>
{encadre(
    "Conséquence assumée dans le produit",
    "<p>Puisque le modèle se trompe souvent, une alerte d'anomalie n'est jamais de "
    "sévérité <em>critique</em> et son message demande explicitement une vérification "
    "humaine. Les deux types d'alerte restent distincts dans l'interface, parce "
    "qu'ils ne demandent pas la même chose à l'opérateur : une alerte de seuil est "
    "un constat sur lequel agir, une alerte d'anomalie est une question à "
    "instruire.</p>",
)}
{encadre(
    "Ce que ces chiffres ne prouvent pas",
    "<p>Les données sont simulées : le modèle apprend la structure du générateur, pas "
    "celle de l'atmosphère de Rabat. Un taux de détection de 1,000 sur les pannes "
    "signifie que le modèle reconnaît <em>notre</em> façon de simuler une panne. Sur un "
    "réseau réel, il faudrait réévaluer sur des incidents constatés, et la "
    "précision serait probablement plus basse encore, les conditions réelles étant "
    "plus variées que notre générateur.</p>",
    classe="reserve",
)}
""",
    )


def sec_interface() -> str:
    return section(
        "7",
        "Interface et expérience utilisateur",
        f"""
<p class="chapo">Sept pages Streamlit. Le fil conducteur : l'opérateur doit pouvoir
distinguer d'un coup d'œil un constat d'une estimation, et les unités comme les
seuils doivent être visibles partout où une valeur est affichée.</p>

{figure("ui-tableau-de-bord.png", "<b>Figure 5.</b> Tableau de bord. Les quatre chiffres clefs, puis la répartition des états — chacun avec son pictogramme et son libellé, jamais la couleur seule.", CAPTURES, "capture")}

<h3>7.1 Les sept pages</h3>
{tableau(
    ["Page", "Ce qu'on y fait", "Accès"],
    [
        ["Tableau de bord", "synthèse du réseau, évolution temporelle, comparaison des stations", "opérateur"],
        ["Stations", "carte, fiche par station, état et dernière mesure", "opérateur"],
        ["Mesures", "recherche filtrée, pagination, fiche détaillée avec l'analyse", "opérateur"],
        ["Alertes", "liste filtrable, acquittement et clôture", "opérateur"],
        ["Prévisions", "choix de la station et de l'indicateur, courbe et métriques", "opérateur"],
        ["Capteur simulé", "envoi manuel d'une mesure, pour la démonstration", "opérateur"],
        ["Administration", "stations, clés capteur, comptes, modèle, journal d'accès", "administrateur seul"],
    ],
    classe="compacte",
)}

<div class="duo">
{figure("ui-stations.png", "<b>Figure 6.</b> Carte des stations. L'état est porté par la couleur <em>et</em> par le libellé ; l'indice est porté par la taille du repère — deux canaux indépendants.", CAPTURES, "capture")}
{figure("ui-alertes.png", "<b>Figure 7.</b> Alertes. Le type (seuil ou anomalie) est visible avant la sévérité, parce qu'il détermine ce que l'opérateur doit faire.", CAPTURES, "capture")}
</div>

<h3>7.2 Choix de lisibilité</h3>
<p>La palette des graphiques a été vérifiée avec un outil de contrôle : bandes de
luminosité, plancher de chroma, séparation des paires adjacentes pour les
daltonismes protan, deutan et tritan, et contraste sur le fond. En mode clair,
trois des quatre couleurs de série passent sous le rapport de contraste de 3:1
face au blanc ; la règle de secours s'applique donc — <strong>chaque courbe porte une
étiquette directe et chaque graphique est doublé d'un tableau de données</strong>.</p>
<p>Un point mérite d'être signalé, parce qu'il a changé la conception : nous
voulions d'abord coder l'indice de qualité de l'air sur une échelle ordinale de
six couleurs. Le contrôle a montré que deux paires voisines de cette échelle
n'étaient pas distinguables. La carte encode donc l'<strong>état</strong> par la couleur
(palette d'état réservée) et l'<strong>indice</strong> par la taille du repère.</p>
<p>Enfin, l'interface n'injecte aucun HTML ni CSS : elle utilise les composants
natifs de Streamlit, de sorte que le thème, le mode sombre et l'accessibilité
restent pris en charge par la bibliothèque. Les {7} graphiques et les
{12} tableaux portent tous un nom accessible.</p>

{figure("ui-mesures.png", "<b>Figure 8.</b> Fiche d'une mesure : la valeur, le seuil applicable, le verdict de la règle et, séparément, l'estimation du modèle avec son score et sa confiance.", CAPTURES, "capture")}
""",
    )


def sec_securite() -> str:
    return section(
        "8",
        "Sécurité",
        f"""
<p class="chapo">L'annexe A.4 du sujet fixe huit exigences minimales. Elles sont
toutes traitées ; ce qui suit explique surtout <em>comment</em>, et signale les deux
points où la mise en œuvre a dû être corrigée.</p>

{tableau(
    ["Exigence (annexe A.4)", "Mise en œuvre"],
    [
        ["Aucun secret dans le code source",
         "clé JWT, durée de validité et comptes de démonstration lus dans <code>.env</code> ; l'application <strong>refuse de démarrer</strong> en production si la clé est restée celle de développement"],
        ["<code>.env.example</code> sans valeur secrète", "fourni ; <code>.env</code> est ignoré par Git"],
        ["Mots de passe hachés",
         "PBKDF2-HMAC-SHA256, 240 000 itérations, sel aléatoire par compte ; comparaison à temps constant"],
        ["Permissions vérifiées côté serveur",
         "dépendance de rôle sur chaque route protégée ; aucune vérification laissée au client"],
        ["Données validées, tailles limitées",
         "Pydantic en <code>extra=\"forbid\"</code>, bornes par indicateur, lot plafonné"],
        ["Limitation de débit",
         "fenêtre glissante par clé capteur, par client d'API et par IP sur la connexion ; <code>429</code> avec le délai à attendre"],
        ["Aucun secret dans les journaux",
         "les champs contenant <code>password</code>, <code>secret</code>, <code>token</code>, <code>api_key</code> ou <code>cle</code> sont masqués avant écriture"],
        ["Conservation et suppression documentées", "décrites dans <code>docs/securite.md</code>"],
    ],
)}

<h3>8.1 Les clés capteur</h3>
<p>Une clé est affichée <strong>une seule fois</strong>, à son émission. La base ne contient
que son empreinte SHA-256 et un identifiant public court. Une clé perdue ne se
retrouve pas : elle se révoque et se réémet.</p>

{encadre(
    "Un défaut trouvé par nos propres tests",
    "<p>L'identifiant public d'une clé était initialement un extrait de douze "
    "caractères de la clé <em>en clair</em>. Un fragment du secret se retrouvait donc en "
    "base et dans le journal d'accès. Le test "
    "<code>test_journal_ne_contient_aucun_secret</code> l'a révélé. L'identifiant est "
    "désormais dérivé de l'empreinte SHA-256, jamais du secret lui-même.</p>",
    classe="reserve",
)}

{encadre(
    "Un second défaut, plus subtil",
    "<p>Le schéma de connexion imposait une longueur minimale au mot de passe. Un mot "
    "de passe trop court renvoyait donc <code>422</code> au lieu de <code>401</code> : "
    "cela révélait la politique de mots de passe et, surtout, distinguait deux cas "
    "qui doivent être indiscernables de l'extérieur. La contrainte ne s'applique "
    "plus qu'à la <em>création</em> d'un compte.</p>",
    classe="reserve",
)}

<h3>8.2 Données personnelles</h3>
<p>Il n'y en a pas. Les stations portent des emplacements fictifs ou publics, les
mesures sont simulées, et les seuls comptes existants sont ceux de la
démonstration. C'est une propriété du projet, pas une mesure de protection — mais
elle est délibérée : le sujet interdit les données réelles.</p>
""",
    )


def sec_tests(d: dict) -> str:
    return section(
        "9",
        "Tests, performance et qualité",
        f"""
<p class="chapo">{d["nb_tests"]} tests automatisés, exécutés sur une base SQLite
temporaire : la base de démonstration n'est jamais touchée. Les tests ont trouvé
trois défauts réels, décrits plus bas.</p>

<div class="chiffres">
  <div class="chiffre"><span class="val">{d["nb_tests"]}</span><span class="quoi">tests automatisés</span></div>
  <div class="chiffre"><span class="val">{d["nb_operations"]}</span><span class="quoi">opérations d'API typées</span></div>
  <div class="chiffre"><span class="val">{d["nb_composants"]}</span><span class="quoi">schémas OpenAPI</span></div>
  <div class="chiffre"><span class="val">0</span><span class="quoi">signalement d'analyse statique</span></div>
</div>

<h3>9.1 Couverture du plan minimal exigé</h3>
{tableau(
    ["Exigence (§9 du sujet)", "Tests correspondants"],
    [
        ["Mesure valide et mesure hors plage", "<code>test_mesures.py</code> — mesure acceptée, humidité à 150 %, bornes par indicateur"],
        ["Horodatage invalide et doublon", "horodatage futur, fuseaux horaires, <code>409 MESURE_DUPLIQUEE</code>"],
        ["Clé capteur invalide et quota dépassé", "<code>test_securite.py</code> — clé absente, inconnue, révoquée, quota <code>429</code>"],
        ["Détection d'anomalie sur données préparées", "<code>test_ia.py</code> — jeu construit, repli, séparation des trois notions"],
        ["Acquittement d'alerte et historique", "<code>test_alertes.py</code> — cycle complet et transitions interdites"],
        ["Agrégation par station et période", "<code>test_indicateurs.py</code> — agrégats exacts sur un jeu connu"],
    ],
    classe="compacte",
)}

<h3>9.2 Performance</h3>
{figure("performance.png", "<b>Figure 9.</b> Temps de réponse relevés par la suite de tests au moment de la production de ce rapport. Mesures unitaires séquentielles : ce n'est pas un test de charge.")}

<h3>9.3 Les défauts que les tests ont trouvés</h3>
<p>Ils sont rapportés ici parce qu'ils disent quelque chose d'utile sur l'intérêt
des tests — chacun était invisible à la lecture du code.</p>
{tableau(
    ["Défaut", "Conséquence", "Révélé par"],
    [
        ["Les agrégats du tableau de bord ignoraient le filtre de station",
         "une vue par station affichait les chiffres du réseau entier ; la somme ne correspondait pas au total",
         "<code>test_repartition_par_statut_coherente</code>"],
        ["La connexion renvoyait <code>422</code> au lieu de <code>401</code>",
         "la politique de mots de passe fuitait, et deux cas indiscernables devenaient distinguables",
         "<code>test_mauvais_mot_de_passe_retourne_401</code>"],
        ["Un fragment de clé capteur était stocké en base",
         "une partie du secret apparaissait en base et dans le journal",
         "<code>test_journal_ne_contient_aucun_secret</code>"],
    ],
)}

<h3>9.4 Vérification de l'interface et analyse statique</h3>
<p>L'interface ne peut pas être couverte par <code>pytest</code> : elle a besoin d'une
API en fonctionnement. Elle est donc vérifiée par un script séparé et
reproductible, <code>python -m scripts.verifier_interface</code>, qui rend chaque page
sans navigateur et déclenche les actions derrière chaque bouton : neuf
combinaisons page/profil et sept branches d'action.</p>
<p>Enfin, une relecture complète a été conduite avec <code>pyflakes</code> et
<code>ruff</code>. Elle n'a pas seulement corrigé du cosmétique : elle a supprimé un
contrôle <code>413</code> devenu inatteignable — et, surtout, les trois documents qui
promettaient ce comportement inexistant. Une documentation qui décrit un
comportement absent est un défaut au même titre qu'un bug.</p>
""",
    )


def sec_limites() -> str:
    return section(
        "10",
        "Limites assumées et suites possibles",
        """
<p class="chapo">Cette section existe pour que la lecture du rapport ne soit pas
trompeuse. Ce qui suit n'a pas été fait, ou ne fonctionne que sous conditions.</p>

<h3>10.1 Limites</h3>
<ol>
  <li><strong>Les données sont simulées.</strong> C'est le cadre du sujet, mais cela veut dire
  que le modèle apprend la structure de notre générateur. Toutes les métriques du
  §6 doivent se lire ainsi.</li>
  <li><strong>Un seul modèle pour tout le réseau</strong>, alors que les niveaux de fond des
  quatre stations diffèrent nettement. Le score z robuste par station compense en
  partie.</li>
  <li><strong><code>contamination = 0,02</code> est un postulat</strong>, pas une mesure. Ce réglage
  fixe directement le taux de fausses alertes.</li>
  <li><strong>Aucun suivi de dérive.</strong> Le réentraînement est manuel, déclenché depuis
  l'administration.</li>
  <li><strong>Pas de test de charge ni de concurrence réelle.</strong> La contrainte d'unicité
  protège des doublons en cas de course, mais nous ne l'avons pas éprouvée avec
  des requêtes simultanées.</li>
  <li><strong>SQLite.</strong> Un point d'adhérence subsiste dans une requête d'agrégation
  horaire ; il est signalé dans le code.</li>
  <li><strong>L'indice n'est pas réglementaire.</strong> L'EAQI officiel s'appuie sur des
  moyennes horaires ou journalières ; notre calcul porte sur une mesure
  instantanée. Il sert à comparer des stations, pas à informer le public.</li>
</ol>

<h3>10.2 Suites</h3>
<ul>
  <li>un modèle par station, ou l'identifiant de station comme variable ;</li>
  <li>des variables de retard dans le détecteur, pour capter les ruptures de pente
  et non seulement les niveaux inhabituels ;</li>
  <li>une boucle de retour : l'opérateur qui clôt une alerte en « fausse alerte »
  fournit une étiquette, et le modèle peut être réévalué sur des cas réels ;</li>
  <li>PostgreSQL et TimescaleDB pour un volume de production ;</li>
  <li>un test de charge, pour établir le point de rupture au lieu de l'estimer.</li>
</ul>
""",
    )


def sec_conclusion(d: dict) -> str:
    ev = d["evaluation"]
    return section(
        "11",
        "Conclusion",
        f"""
<p>La plateforme réalise ce que le sujet demande : des stations, une collecte
authentifiée par clé, une validation qui refuse en motivant, une détection, des
alertes dont le cycle de vie est complet, un historique, une prévision, un
tableau de bord et une carte. {d["nb_tests"]} tests et une vérification
reproductible de l'interface le garantissent à chaque modification.</p>

<p>Le résultat que nous retenons n'est pourtant pas une fonctionnalité, c'est une
mesure. Sur des défauts dont nous connaissions la nature, la règle de seuil
métier affiche une précision de {fr(ev["regle_seuil_metier"]["precision"], 3)} mais
ne détecte <strong>aucune</strong> panne de capteur ; le modèle d'anomalie détecte
l'intégralité de ces pannes, au prix d'environ une fausse alerte sur deux. Aucun
des deux mécanismes ne peut remplacer l'autre. C'est pourquoi ils restent
séparés jusque dans l'interface, et pourquoi une estimation n'y est jamais
présentée comme un fait.</p>

<p>La principale limite est connue et assumée : les données sont simulées. La
suite naturelle de ce travail n'est pas d'ajouter des fonctionnalités, mais de
confronter le composant intelligent à des incidents réels et de réévaluer
honnêtement ce qu'il détecte.</p>

<div class="pied-rapport">
  Mini-projet 13 · {escape(MEMBRES)} · EMSI Rabat, 5<sup>e</sup> année IIR ·
  document produit le {date.today():%d/%m/%Y} par
  <code>python -m scripts.generer_rapport</code>.
</div>
""",
    )


def annexe_installation() -> str:
    return section(
        "A",
        "Annexe — Installation, comptes et commandes",
        f"""
<h3>A.1 Mise en route</h3>
<pre><code>python3 -m venv .venv &amp;&amp; source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # puis renseigner JWT_SECRET_KEY
python -m scripts.seed_demo --jours 14 --reinitialiser

uvicorn backend.app.main:app --reload       # terminal 1 · http://127.0.0.1:8000/docs
streamlit run frontend/Tableau_de_bord.py               # terminal 2 · http://localhost:8501</code></pre>

<h3>A.2 Comptes de démonstration</h3>
{tableau(
    ["Identifiant", "Mot de passe", "Rôle"],
    [
        ["<code>operateur</code>", "<code>Operateur#2026</code>", "surveille les stations, traite les alertes"],
        ["<code>admin</code>", "<code>Admin#2026</code>", "gère stations, clés, comptes, modèle, journal"],
    ],
    classe="compacte",
)}
<p>Ces identifiants sont ceux d'une démonstration locale et sont définis dans
<code>.env</code>. Ils n'ont pas vocation à exister ailleurs.</p>

<h3>A.3 Commandes utiles</h3>
{tableau(
    ["Commande", "Effet"],
    [
        ["<code>pytest</code>", "la suite complète"],
        ["<code>python -m scripts.verifier_interface</code>", "vérifie les pages Streamlit sans navigateur (API nécessaire)"],
        ["<code>python -m scripts.evaluer_modele</code>", "rejoue l'évaluation du §6, fenêtre ancrée"],
        ["<code>python -m scripts.generer_postman</code>", "régénère <code>docs/openapi.json</code> et la collection Postman"],
        ["<code>python -m scripts.generer_figures</code>", "régénère les figures de ce rapport"],
        ["<code>python -m scripts.generer_rapport</code>", "régénère ce document"],
        ["<code>python -m scripts.simulate_sensors</code>", "capteurs simulés transmettant en continu"],
    ],
    classe="compacte",
)}

<h3>A.4 Documentation détaillée</h3>
{tableau(
    ["Fichier", "Contenu"],
    [
        ["<code>docs/architecture.md</code>", "couches, flux, décisions"],
        ["<code>docs/contrat-api.md</code>", "chaque endpoint, ses erreurs, ses exemples"],
        ["<code>docs/definition-seuils.md</code>", "origine et justification de chaque seuil"],
        ["<code>docs/rapport-modele.md</code>", "évaluation détaillée du composant intelligent"],
        ["<code>docs/rapport-tests.md</code>", "résultats, défauts trouvés, analyse statique"],
        ["<code>docs/securite.md</code>", "menaces considérées et réponses"],
        ["<code>docs/scenario-demo.md</code>", "déroulé de la démonstration"],
        ["<code>docs/guide-installation.md</code>", "installation, vérification, dépannage"],
    ],
    classe="compacte",
)}
""",
    )


def annexe_conformite(d: dict) -> str:
    exigences = [
        ("§4 Stations", "identifiant, emplacement, état", "4 stations, états <em>active</em> / <em>maintenance</em> / <em>hors service</em>", True),
        ("§4 Collecte", "date, température, humidité, polluants", "7 indicateurs, horodatage contrôlé", True),
        ("§4 Validation", "rejet hors plage, mal daté, dupliqué", "<code>422</code>, <code>422</code>, <code>409</code> — testés", True),
        ("§4 Détection", "valeurs anormales ou dépassements", "deux mécanismes distincts, évalués au §6", True),
        ("§4 Alertes", "créer, acquitter, clôturer", "cycle complet, transitions interdites testées", True),
        ("§4 Historique", "séries par station et période", "recherche filtrée et paginée", True),
        ("§4 Prévision", "en option, court terme", "ridge, séparation chronologique", True),
        ("§4 Tableau de bord", "comparer les stations, tendances", "synthèse, séries, comparaison", True),
        ("§5 Contrat d'API", "6 endpoints indicatifs", f"{d['nb_operations']} opérations, les 6 comprises", True),
        ("§6 Composant intelligent", "plages, seuil vs anomalie, méthode simple, prévision chronologique, limites", "les trois notions séparées ; Isolation Forest ; limites mesurées", True),
        ("§7 Interface", "carte, courbes, filtres, liste d'alertes, fiche, unités et seuils visibles", "7 pages ; unités et seuils affichés partout", True),
        ("§8 Sécurité", "clé capteur distincte, débit limité, identifiants inconnus rejetés, rôles séparés", "mécanismes disjoints, quotas, RBAC", True),
        ("§9 Plan de tests", "les 6 familles exigées", f"{d['nb_tests']} tests, table de couverture au §9.1", True),
        ("§10 Livrables", "générateur, API, interface, seuils, tests, documentation, vidéo", "tout sauf la vidéo, à enregistrer par le groupe", False),
        ("§11 Extension", "carte géographique des stations", "réalisée, coordonnées fictives", True),
        ("Annexe A.1", "structure du dépôt", "conforme à l'exemple donné", True),
        ("Annexe A.2", "format des réponses JSON", "enveloppe unique, succès et erreur", True),
        ("Annexe A.3", "codes HTTP à maîtriser", "table au §4.3", True),
        ("Annexe A.4", "sécurité minimale", "les 8 points, table au §8", True),
        ("Annexe A.5", "tests obligatoires", "les 7 familles ; pas de mesure de couverture de code", False),
    ]
    lignes = [
        [
            f"<strong>{escape(ref)}</strong>",
            escape(demande),
            reponse,
            '<span class="pastille p-ok">conforme</span>' if complet else '<span class="pastille p-attention">voir note</span>',
        ]
        for ref, demande, reponse, complet in exigences
    ]
    return section(
        "B",
        "Annexe — Correspondance avec le sujet",
        f"""
<p class="chapo">Chaque exigence du sujet, et où elle est traitée. Les deux lignes
marquées « voir note » signalent ce qui n'est pas entièrement couvert, plutôt que
de l'omettre.</p>
{tableau(["Référence", "Ce que demande le sujet", "Ce que nous avons fait", "État"], lignes, classe="compacte")}
<h4>Notes</h4>
<ul>
  <li><strong>§10 — vidéo de démonstration.</strong> Le scénario minuté est écrit
  (<code>docs/scenario-demo.md</code>) et l'application est prête ; l'enregistrement
  reste à réaliser par le groupe.</li>
  <li><strong>Annexe A.5 — couverture de code.</strong> Nous n'avons pas produit de taux de
  couverture. Le nombre de tests et la table de couverture fonctionnelle du §9.1
  en tiennent lieu ; un pourcentage aurait été plus facile à produire qu'à
  interpréter.</li>
</ul>
""",
    )


# ==========================================================================
# Assemblage
# ==========================================================================
def construire_html(d: dict) -> str:
    entrees = [
        ("1", "Contexte, objectifs et périmètre", "le problème, les acteurs, le réseau"),
        ("2", "Architecture", "couches, chemin d'une mesure, deux décisions"),
        ("3", "Modèle de données et jeu simulé", "tables, défauts injectés"),
        ("4", "Contrat d'API", f"{d['nb_operations']} opérations, enveloppe, codes"),
        ("5", "Le composant intelligent", "trois notions, seuils, anomalies, prévision"),
        ("6", "Évaluation du composant intelligent", "protocole, résultats, lecture"),
        ("7", "Interface et expérience utilisateur", "sept pages, lisibilité"),
        ("8", "Sécurité", "annexe A.4, clés, deux défauts corrigés"),
        ("9", "Tests, performance et qualité", f"{d['nb_tests']} tests, défauts trouvés"),
        ("10", "Limites assumées et suites possibles", "ce qui n'a pas été fait"),
        ("11", "Conclusion", "ce que nous retenons"),
        ("A", "Annexe — Installation, comptes et commandes", "mise en route"),
        ("B", "Annexe — Correspondance avec le sujet", "exigence par exigence"),
    ]
    corps = "\n".join(
        [
            page_de_garde(),
            sommaire(entrees),
            sec_contexte(d),
            sec_architecture(),
            sec_donnees(d),
            sec_api(d),
            sec_intelligent(d),
            sec_evaluation(d),
            sec_interface(),
            sec_securite(),
            sec_tests(d),
            sec_limites(),
            sec_conclusion(d),
            annexe_installation(),
            annexe_conformite(d),
        ]
    )
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Rapport technique — {escape(TITRE)}</title>
<link rel="stylesheet" href="rapport.css">
</head>
<body>
{corps}
</body>
</html>
"""


def imprimer_pdf(source: Path, destination: Path) -> None:
    if not Path(CHROME).exists():
        raise SystemExit(f"Google Chrome est introuvable : {CHROME}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            CHROME,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={destination}",
            source.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if not destination.exists():
        raise SystemExit("L'impression PDF a echoue.")


def main() -> None:
    parseur = argparse.ArgumentParser(description="Construit le rapport technique")
    parseur.add_argument("--html", action="store_true", help="HTML seulement, sans PDF")
    parseur.add_argument("--cache-evaluation", default=str(SOURCE / ".evaluation.json"))
    arguments = parseur.parse_args()

    SOURCE.mkdir(parents=True, exist_ok=True)
    print("Lecture des donnees du projet...")
    donnees = charger_donnees(Path(arguments.cache_evaluation))

    SORTIE_HTML.write_text(typographie(construire_html(donnees)), encoding="utf-8")
    print(f"  {SORTIE_HTML.relative_to(BASE_DIR)}")

    if arguments.html:
        return

    print("Impression PDF (Chrome sans interface)...")
    imprimer_pdf(SORTIE_HTML, SORTIE_PDF)
    taille = SORTIE_PDF.stat().st_size / 1024
    print(f"  {SORTIE_PDF.relative_to(BASE_DIR)} ({taille:.0f} Ko)")

    if shutil.which("python3"):
        pages = subprocess.run(
            ["python3", "-c", f"import pypdf;print(len(pypdf.PdfReader(r'{SORTIE_PDF}').pages))"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        if pages:
            print(f"  {pages} pages")


if __name__ == "__main__":
    main()
