"""Service metier d'ingestion d'une mesure.

Chaine de traitement :
  1. Station connue et exploitable  -> 404 / 409
  2. Plages plausibles              -> 422 (double verrou avec Pydantic)
  3. Doublon (station, horodatage)  -> 409
  4. Calcul de l'indice de qualite de l'air
  5. Seuils metier (regle, certain)
  6. Anomalie statistique (modele, incertain)
  7. Creation ou regroupement des alertes
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from backend.ai import thresholds
from backend.ai.anomaly import detecteur
from backend.app.errors import ApiError
from backend.app.models import (
    Alerte,
    EtatStation,
    Mesure,
    Severite,
    Station,
    StatutAlerte,
    StatutMesure,
    TypeAlerte,
)
from backend.repositories import alertes as repo_alertes
from backend.repositories import mesures as repo_mesures

_SEVERITE_ANOMALIE = {
    "elevee": Severite.ALERTE.value,
    "moyenne": Severite.INFORMATION.value,
    "faible": Severite.INFORMATION.value,
    "indeterminee": Severite.INFORMATION.value,
}


def _mesure_vers_dict(mesure: Mesure) -> dict[str, float | None]:
    return {cle: getattr(mesure, cle) for cle in thresholds.INDICATEURS}


def mesure_publique(mesure: Mesure) -> dict[str, Any]:
    return {
        "id": mesure.id,
        "station_id": mesure.station_id,
        "station_code": mesure.station.code if mesure.station else None,
        "horodatage": mesure.horodatage,
        "temperature": mesure.temperature,
        "humidite": mesure.humidite,
        "pm25": mesure.pm25,
        "pm10": mesure.pm10,
        "no2": mesure.no2,
        "o3": mesure.o3,
        "co": mesure.co,
        "aqi": mesure.aqi,
        "aqi_classe": mesure.aqi_classe,
        "statut": mesure.statut,
        "score_anomalie": mesure.score_anomalie,
        "methode_anomalie": mesure.methode_anomalie,
        "details": json.loads(mesure.details) if mesure.details else None,
        "created_at": mesure.created_at,
    }


def alerte_publique(alerte: Alerte) -> dict[str, Any]:
    return {
        "id": alerte.id,
        "station_id": alerte.station_id,
        "station_code": alerte.station.code if alerte.station else None,
        "mesure_id": alerte.mesure_id,
        "type": alerte.type,
        "severite": alerte.severite,
        "indicateur": alerte.indicateur,
        "valeur": alerte.valeur,
        "seuil": alerte.seuil,
        "unite": alerte.unite,
        "message": alerte.message,
        "statut": alerte.statut,
        "occurrences": alerte.occurrences,
        "created_at": alerte.created_at,
        "derniere_occurrence": alerte.derniere_occurrence,
        "acquittee_par": alerte.acquittee_par,
        "acquittee_le": alerte.acquittee_le,
        "cloturee_par": alerte.cloturee_par,
        "cloturee_le": alerte.cloturee_le,
        "commentaire": alerte.commentaire,
    }


def _enregistrer_alerte(
    db: Session,
    station: Station,
    mesure: Mesure,
    type_alerte: str,
    severite: str,
    indicateur: str,
    valeur: float | None,
    seuil: float | None,
    unite: str | None,
    message: str,
) -> int | None:
    """Cree l'alerte, ou regroupe avec une alerte ouverte identique et recente."""
    instant = mesure.horodatage
    existante = repo_alertes.ouverte_similaire(db, station.id, type_alerte, indicateur, instant)
    if existante is not None:
        existante.occurrences += 1
        existante.derniere_occurrence = instant
        existante.valeur = valeur
        existante.mesure_id = mesure.id
        ordre = {Severite.INFORMATION.value: 0, Severite.ALERTE.value: 1, Severite.CRITIQUE.value: 2}
        if ordre[severite] > ordre[existante.severite]:
            existante.severite = severite
            existante.message = message
        return None

    alerte = repo_alertes.creer(
        db,
        Alerte(
            station_id=station.id,
            mesure_id=mesure.id,
            type=type_alerte,
            severite=severite,
            indicateur=indicateur,
            valeur=valeur,
            seuil=seuil,
            unite=unite,
            message=message,
            statut=StatutAlerte.OUVERTE.value,
            created_at=instant,
            derniere_occurrence=instant,
        ),
    )
    return alerte.id


def ingerer_mesure(
    db: Session,
    station: Station,
    indicateurs: dict[str, float | None],
    horodatage,
    limite_historique: int = 1000,
) -> dict[str, Any]:
    if station.etat == EtatStation.INACTIVE.value:
        raise ApiError(
            409,
            "STATION_INACTIVE",
            f"La station {station.code} est inactive : elle ne peut pas transmettre de mesure.",
        )

    erreurs = thresholds.valider_plages(indicateurs)
    if erreurs:
        raise ApiError(
            422,
            "VALEUR_HORS_PLAGE",
            "Une ou plusieurs valeurs sont hors de la plage physiquement plausible.",
            erreurs,
        )

    if repo_mesures.existe(db, station.id, horodatage) is not None:
        raise ApiError(
            409,
            "MESURE_DUPLIQUEE",
            f"Une mesure existe déjà pour la station {station.code} à {horodatage.isoformat()}.",
        )

    aqi, aqi_classe, detail_aqi = thresholds.calculer_aqi(indicateurs)
    depassements = thresholds.evaluer_seuils(indicateurs)

    historique = [
        _mesure_vers_dict(m)
        for m in repo_mesures.historique_station(db, station.id, limite=limite_historique)
    ]
    resultat_anomalie = detecteur.evaluer(indicateurs, historique)

    # Le niveau "information" est trace dans la mesure mais ne la declasse pas :
    # seuls les niveaux "alerte" et "critique" constituent un depassement.
    depassements_significatifs = [d for d in depassements if d["severite"] != "information"]

    if depassements_significatifs:
        statut = StatutMesure.DEPASSEMENT.value
    elif resultat_anomalie.est_anomalie:
        statut = StatutMesure.ANOMALIE.value
    else:
        statut = StatutMesure.OK.value

    mesure = repo_mesures.creer(
        db,
        Mesure(
            station_id=station.id,
            horodatage=horodatage,
            **{cle: indicateurs.get(cle) for cle in thresholds.INDICATEURS},
            aqi=aqi,
            aqi_classe=aqi_classe,
            statut=statut,
            score_anomalie=resultat_anomalie.score,
            methode_anomalie=resultat_anomalie.methode,
            details=json.dumps(
                {
                    "aqi": detail_aqi,
                    "depassements": depassements,
                    "anomalie": resultat_anomalie.to_dict(),
                },
                ensure_ascii=False,
            ),
        ),
    )
    mesure.station = station

    alertes_creees: list[int] = []
    for depassement in depassements:
        if depassement["severite"] == "information":
            # Niveau informatif : trace dans la mesure, sans ouvrir d'alerte.
            continue
        identifiant = _enregistrer_alerte(
            db,
            station,
            mesure,
            TypeAlerte.SEUIL.value,
            Severite.CRITIQUE.value if depassement["severite"] == "critique" else Severite.ALERTE.value,
            depassement["indicateur"],
            depassement["valeur"],
            depassement["seuil"],
            depassement["unite"],
            (
                f"Dépassement {depassement['severite']} du seuil {depassement['libelle']} : "
                f"{depassement['valeur']} {depassement['unite']} (seuil {depassement['seuil']} {depassement['unite']})."
            ),
        )
        if identifiant:
            alertes_creees.append(identifiant)

    if resultat_anomalie.est_anomalie and not depassements_significatifs:
        principal = (
            resultat_anomalie.indicateurs_suspects[0]["indicateur"]
            if resultat_anomalie.indicateurs_suspects
            else "multivarie"
        )
        unite = thresholds.CATALOGUE[principal].unite if principal in thresholds.CATALOGUE else None
        identifiant = _enregistrer_alerte(
            db,
            station,
            mesure,
            TypeAlerte.ANOMALIE.value,
            _SEVERITE_ANOMALIE[resultat_anomalie.confiance],
            principal,
            indicateurs.get(principal) if principal in indicateurs else None,
            None,
            unite,
            (
                f"Comportement inhabituel détecté ({resultat_anomalie.methode}, "
                f"score {resultat_anomalie.score}, confiance {resultat_anomalie.confiance}). "
                "Aucun seuil reglementaire n'est depasse : verification humaine recommandee."
            ),
        )
        if identifiant:
            alertes_creees.append(identifiant)

    return {
        "mesure": mesure_publique(mesure),
        "depassements": depassements,
        "anomalie": resultat_anomalie.to_dict(),
        "alertes_creees": alertes_creees,
    }


def reentrainer_detecteur(db: Session) -> dict[str, Any]:
    historique = [
        _mesure_vers_dict(m) for m in repo_mesures.toutes_pour_entrainement(db, limite=20000)
    ]
    return detecteur.entrainer(historique)
