"""Plages plausibles, seuils metier et indice de qualite de l'air.

Distinction demandee par le cahier des charges :

1. PLAGE PLAUSIBLE  -> validation physique de la donnee. Hors plage = mesure
   invalide, rejetee (422). Ce n'est pas une alerte.
2. SEUIL METIER     -> valeur reglementaire / sanitaire. Un depassement est un
   fait certain, calcule par regle, independant de tout modele.
3. ANOMALIE STATISTIQUE -> ecart par rapport au comportement habituel de la
   station (cf. backend/ai/anomaly.py). Une valeur peut etre anormale sans
   depasser de seuil, et inversement.

Sources des seuils (valeurs indicatives, horizon 24 h) : lignes directrices
OMS 2021 pour la qualite de l'air et bandes de l'indice europeen EAQI.
Elles sont parametrables et exposees par GET /api/v1/seuils.
"""
from __future__ import annotations

from dataclasses import dataclass, field

POLLUANTS = ("pm25", "pm10", "no2", "o3", "co")
INDICATEURS = ("temperature", "humidite") + POLLUANTS


@dataclass(frozen=True)
class DefinitionIndicateur:
    cle: str
    libelle: str
    unite: str
    min_plausible: float
    max_plausible: float
    seuil_information: float | None = None
    seuil_alerte: float | None = None
    seuil_critique: float | None = None
    source: str = ""
    bandes_aqi: tuple[float, ...] = field(default=())


CATALOGUE: dict[str, DefinitionIndicateur] = {
    "temperature": DefinitionIndicateur(
        cle="temperature",
        libelle="Température de l'air",
        unite="degC",
        min_plausible=-40.0,
        max_plausible=60.0,
        source="Plage d'exploitation des capteurs météorologiques usuels",
    ),
    "humidite": DefinitionIndicateur(
        cle="humidite",
        libelle="Humidité relative",
        unite="%",
        min_plausible=0.0,
        max_plausible=100.0,
        source="Definition physique de l'humidité relative",
    ),
    "pm25": DefinitionIndicateur(
        cle="pm25",
        libelle="Particules fines PM2.5",
        unite="ug/m3",
        min_plausible=0.0,
        max_plausible=1000.0,
        seuil_information=15.0,
        seuil_alerte=35.0,
        seuil_critique=75.0,
        source="OMS 2021 (moyenne 24 h : 15 ug/m3)",
        bandes_aqi=(10.0, 20.0, 25.0, 50.0, 75.0, 800.0),
    ),
    "pm10": DefinitionIndicateur(
        cle="pm10",
        libelle="Particules PM10",
        unite="ug/m3",
        min_plausible=0.0,
        max_plausible=2000.0,
        seuil_information=45.0,
        seuil_alerte=80.0,
        seuil_critique=150.0,
        source="OMS 2021 (moyenne 24 h : 45 ug/m3)",
        bandes_aqi=(20.0, 40.0, 50.0, 100.0, 150.0, 1200.0),
    ),
    "no2": DefinitionIndicateur(
        cle="no2",
        libelle="Dioxyde d'azote",
        unite="ug/m3",
        min_plausible=0.0,
        max_plausible=1000.0,
        seuil_information=25.0,
        seuil_alerte=100.0,
        seuil_critique=200.0,
        source="OMS 2021 (moyenne 24 h : 25 ug/m3)",
        bandes_aqi=(40.0, 90.0, 120.0, 230.0, 340.0, 1000.0),
    ),
    "o3": DefinitionIndicateur(
        cle="o3",
        libelle="Ozone",
        unite="ug/m3",
        min_plausible=0.0,
        max_plausible=800.0,
        seuil_information=100.0,
        seuil_alerte=120.0,
        seuil_critique=180.0,
        source="OMS 2021 (max journalier 8 h : 100 ug/m3)",
        bandes_aqi=(50.0, 100.0, 130.0, 240.0, 380.0, 800.0),
    ),
    "co": DefinitionIndicateur(
        cle="co",
        libelle="Monoxyde de carbone",
        unite="mg/m3",
        min_plausible=0.0,
        max_plausible=100.0,
        seuil_information=4.0,
        seuil_alerte=10.0,
        seuil_critique=30.0,
        source="OMS 2021 (moyenne 24 h : 4 mg/m3)",
        bandes_aqi=(4.0, 10.0, 20.0, 30.0, 40.0, 100.0),
    ),
}

#: Classes de l'indice. Ce sont des VALEURS renvoyees par l'API, pas des
#: libelles : elles restent stables et sans accent, comme les codes d'erreur.
#: L'interface les habille pour l'affichage (frontend/lib/theme.py).
CLASSES_AQI = (
    "bon",
    "moyen",
    "degrade",
    "mauvais",
    "tres mauvais",
    "extremement mauvais",
)

# Indice 1..6 -> borne haute de l'echelle 0..500 utilisee pour l'affichage.
_AQI_SCORE = {1: 25, 2: 50, 3: 75, 4: 100, 5: 150, 6: 200}


def plage_plausible(cle: str) -> tuple[float, float] | None:
    definition = CATALOGUE.get(cle)
    if definition is None:
        return None
    return definition.min_plausible, definition.max_plausible


def valider_plages(valeurs: dict[str, float | None]) -> list[dict]:
    """Retourne la liste des indicateurs hors plage plausible."""
    erreurs: list[dict] = []
    for cle, valeur in valeurs.items():
        if valeur is None:
            continue
        definition = CATALOGUE.get(cle)
        if definition is None:
            continue
        if not (definition.min_plausible <= float(valeur) <= definition.max_plausible):
            erreurs.append(
                {
                    "champ": cle,
                    "message": (
                        f"{definition.libelle} hors plage plausible "
                        f"[{definition.min_plausible}, {definition.max_plausible}] {definition.unite}"
                    ),
                    "valeur": valeur,
                    "type": "value_error.out_of_range",
                }
            )
    return erreurs


def evaluer_seuils(valeurs: dict[str, float | None]) -> list[dict]:
    """Depassements de seuil metier, du plus grave au moins grave."""
    depassements: list[dict] = []
    for cle in POLLUANTS:
        valeur = valeurs.get(cle)
        if valeur is None:
            continue
        definition = CATALOGUE[cle]
        valeur = float(valeur)
        niveau = None
        seuil = None
        if definition.seuil_critique is not None and valeur >= definition.seuil_critique:
            niveau, seuil = "critique", definition.seuil_critique
        elif definition.seuil_alerte is not None and valeur >= definition.seuil_alerte:
            niveau, seuil = "alerte", definition.seuil_alerte
        elif definition.seuil_information is not None and valeur >= definition.seuil_information:
            niveau, seuil = "information", definition.seuil_information
        if niveau is None:
            continue
        depassements.append(
            {
                "indicateur": cle,
                "libelle": definition.libelle,
                "valeur": round(valeur, 3),
                "seuil": seuil,
                "unite": definition.unite,
                "severite": niveau,
                "source": definition.source,
            }
        )
    ordre = {"critique": 0, "alerte": 1, "information": 2}
    depassements.sort(key=lambda d: ordre[d["severite"]])
    return depassements


def _sous_indice(cle: str, valeur: float) -> int:
    bandes = CATALOGUE[cle].bandes_aqi
    for index, borne in enumerate(bandes, start=1):
        if valeur <= borne:
            return index
    return len(bandes)


def calculer_aqi(valeurs: dict[str, float | None]) -> tuple[int | None, str | None, dict]:
    """Indice global simplifie, inspire de l'EAQI europeen.

    L'indice global est le plus degrade des sous-indices disponibles.
    Limite assumee : l'EAQI officiel s'appuie sur des moyennes horaires ou
    journalieres, alors qu'ici le calcul porte sur une mesure instantanee.
    """
    sous_indices: dict[str, int] = {}
    for cle in POLLUANTS:
        valeur = valeurs.get(cle)
        if valeur is None:
            continue
        sous_indices[cle] = _sous_indice(cle, float(valeur))
    if not sous_indices:
        return None, None, {}
    pire = max(sous_indices.values())
    polluant_dominant = max(sous_indices, key=lambda k: sous_indices[k])
    detail = {
        "sous_indices": sous_indices,
        "polluant_dominant": polluant_dominant,
        "indice": pire,
        "echelle": "EAQI simplifié 1..6",
    }
    return _AQI_SCORE[pire], CLASSES_AQI[pire - 1], detail


def catalogue_public() -> list[dict]:
    """Representation JSON du catalogue, pour GET /api/v1/seuils."""
    return [
        {
            "indicateur": d.cle,
            "libelle": d.libelle,
            "unite": d.unite,
            "plage_plausible": {"min": d.min_plausible, "max": d.max_plausible},
            "seuils_metier": {
                "information": d.seuil_information,
                "alerte": d.seuil_alerte,
                "critique": d.seuil_critique,
            },
            "source": d.source,
        }
        for d in CATALOGUE.values()
    ]
