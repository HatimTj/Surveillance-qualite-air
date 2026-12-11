"""Genere la collection Postman a partir du schema OpenAPI de l'API.

    python -m scripts.generer_postman

La collection est un livrable demande par le sujet. La generer depuis le schema
plutot que de l'ecrire a la main garantit qu'elle ne derive jamais du contrat
reel : il suffit de relancer ce script apres une modification d'endpoint.
"""
from __future__ import annotations

import json

from backend.app.config import BASE_DIR
from backend.app.main import app

SORTIE_OPENAPI = BASE_DIR / "docs" / "openapi.json"
SORTIE_POSTMAN = BASE_DIR / "docs" / "postman_collection.json"

VARIABLES = [
    {"key": "base_url", "value": "http://127.0.0.1:8000", "type": "string"},
    {"key": "jeton", "value": "", "type": "string",
     "description": "Rempli automatiquement par la requete 'Connexion'."},
    {"key": "cle_capteur", "value": "", "type": "string",
     "description": "Valeur lue dans data/cles_capteurs.json."},
    {"key": "station_code", "value": "STA-RBT-01", "type": "string"},
    {"key": "mesure_id", "value": "1", "type": "string"},
    {"key": "alerte_id", "value": "1", "type": "string"},
    {"key": "cle_id", "value": "1", "type": "string"},
]

# Les endpoints de collecte s'authentifient par cle capteur, les autres par JWT.
CHEMINS_CAPTEUR = {"/api/v1/mesures", "/api/v1/mesures/lot"}
CHEMINS_PUBLICS = {"/", "/api/v1/sante", "/api/v1/seuils", "/api/v1/auth/login"}
TAGS_ORDRE = ["Authentification", "Stations", "Mesures", "Alertes", "Previsions", "Indicateurs"]

SCRIPT_CONNEXION = [
    "const corps = pm.response.json();",
    "if (corps.success) {",
    "  pm.collectionVariables.set('jeton', corps.data.access_token);",
    "  console.log('Jeton enregistre pour le role ' + corps.data.role);",
    "}",
    "pm.test('Connexion reussie', () => pm.response.to.have.status(200));",
]


def _exemple_corps(spec: dict, operation: dict) -> dict | None:
    corps = operation.get("requestBody")
    if not corps:
        return None
    contenu = corps.get("content", {}).get("application/json", {})
    schema = contenu.get("schema", {})
    reference = schema.get("$ref")
    if reference:
        schema = spec["components"]["schemas"].get(reference.split("/")[-1], {})
    exemple = schema.get("example") or contenu.get("example")
    if exemple is not None:
        return exemple
    squelette = {}
    for champ, definition in (schema.get("properties") or {}).items():
        if champ in (schema.get("required") or []):
            squelette[champ] = definition.get("example", definition.get("default", ""))
    return squelette


def _substituer(chemin: str) -> str:
    for motif, variable in (
        ("{code}", "{{station_code}}"),
        ("{mesure_id}", "{{mesure_id}}"),
        ("{alerte_id}", "{{alerte_id}}"),
        ("{cle_id}", "{{cle_id}}"),
    ):
        chemin = chemin.replace(motif, variable)
    return chemin


def construire(spec: dict) -> dict:
    dossiers: dict[str, list[dict]] = {tag: [] for tag in TAGS_ORDRE}

    for chemin, operations in spec["paths"].items():
        for methode, operation in operations.items():
            if methode not in {"get", "post", "patch", "delete", "put"}:
                continue
            tag = (operation.get("tags") or ["Indicateurs"])[0]
            dossiers.setdefault(tag, [])

            entetes = []
            if chemin in CHEMINS_CAPTEUR and methode == "post":
                entetes.append({"key": "X-API-Key", "value": "{{cle_capteur}}"})
            elif chemin not in CHEMINS_PUBLICS:
                entetes.append({"key": "Authorization", "value": "Bearer {{jeton}}"})
            if operation.get("requestBody"):
                entetes.append({"key": "Content-Type", "value": "application/json"})

            chemin_substitue = _substituer(chemin)
            requete = {
                "method": methode.upper(),
                "header": entetes,
                "url": {
                    "raw": "{{base_url}}" + chemin_substitue,
                    "host": ["{{base_url}}"],
                    "path": [p for p in chemin_substitue.strip("/").split("/") if p],
                },
                "description": operation.get("summary", ""),
            }
            corps = _exemple_corps(spec, operation)
            if corps is not None:
                requete["body"] = {
                    "mode": "raw",
                    "raw": json.dumps(corps, indent=2, ensure_ascii=False),
                    "options": {"raw": {"language": "json"}},
                }

            element = {
                "name": operation.get("summary") or f"{methode.upper()} {chemin}",
                "request": requete,
            }
            if chemin == "/api/v1/auth/login":
                element["name"] = "Connexion (enregistre le jeton)"
                element["event"] = [
                    {"listen": "test",
                     "script": {"type": "text/javascript", "exec": SCRIPT_CONNEXION}}
                ]
            dossiers[tag].append(element)

    return {
        "info": {
            "name": "Qualite de l'air - Mini-projet 13 (Groupe 5)",
            "description": (
                "Collection generee a partir du schema OpenAPI de l'API "
                "(python -m scripts.generer_postman).\n\n"
                "Mise en route :\n"
                "1. Lancer l'API : uvicorn backend.app.main:app\n"
                "2. Executer 'Connexion (enregistre le jeton)' : le jeton est stocke "
                "automatiquement dans la variable {{jeton}}.\n"
                "3. Pour les endpoints de collecte, renseigner {{cle_capteur}} avec une "
                "valeur de data/cles_capteurs.json.\n\n"
                "Identifiants de demonstration : operateur / Operateur#2026, "
                "admin / Admin#2026."
            ),
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": VARIABLES,
        "item": [
            {"name": tag, "item": elements}
            for tag, elements in dossiers.items()
            if elements
        ],
    }


def main() -> None:
    spec = app.openapi()
    SORTIE_OPENAPI.parent.mkdir(parents=True, exist_ok=True)
    SORTIE_OPENAPI.write_text(
        json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    collection = construire(spec)
    SORTIE_POSTMAN.write_text(
        json.dumps(collection, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    total = sum(len(dossier["item"]) for dossier in collection["item"])
    print(f"{len(spec['paths'])} chemins -> {SORTIE_OPENAPI}")
    print(f"{len(collection['item'])} dossiers, {total} requetes -> {SORTIE_POSTMAN}")
    for dossier in collection["item"]:
        print(f"  {dossier['name']:18s} {len(dossier['item'])} requete(s)")


if __name__ == "__main__":
    main()
