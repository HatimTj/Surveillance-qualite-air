"""Prevision a court terme d'un indicateur par station (fonctionnalite optionnelle).

Methode : regression ridge sur des variables de retard (lags 1, 2, 3, 24),
une moyenne glissante et un encodage cyclique de l'heure. L'evaluation utilise
une separation CHRONOLOGIQUE (jamais aleatoire) : les 20 % les plus recents de
l'historique servent de jeu de test, ce qui evite toute fuite temporelle.

Repli : si l'historique est trop court pour apprendre, on retourne une
prevision de persistance saisonniere (profil horaire + tendance lineaire),
explicitement signalee comme telle.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

_LAGS = (1, 2, 3, 24)
_MIN_POINTS_MODELE = 72  # 3 jours de pas horaire
_MIN_POINTS_REPLI = 6


def _serie_horaire(points: list[tuple[datetime, float]]) -> tuple[list[datetime], np.ndarray]:
    """Agrege les mesures au pas horaire et interpole les trous courts."""
    if not points:
        return [], np.array([])
    points = sorted(points, key=lambda p: p[0])
    seaux: dict[datetime, list[float]] = {}
    for horodatage, valeur in points:
        cle = horodatage.replace(minute=0, second=0, microsecond=0)
        seaux.setdefault(cle, []).append(float(valeur))

    debut, fin = min(seaux), max(seaux)
    instants: list[datetime] = []
    valeurs: list[float] = []
    courant = debut
    while courant <= fin:
        instants.append(courant)
        groupe = seaux.get(courant)
        valeurs.append(float(np.mean(groupe)) if groupe else np.nan)
        courant += timedelta(hours=1)

    serie = np.array(valeurs, dtype=float)
    manquants = np.isnan(serie)
    if manquants.any() and (~manquants).sum() >= 2:
        indices = np.arange(serie.size)
        serie[manquants] = np.interp(indices[manquants], indices[~manquants], serie[~manquants])
    elif manquants.any():
        serie[manquants] = float(np.nanmean(serie)) if (~manquants).any() else 0.0
    return instants, serie


def _features(serie: np.ndarray, instants: list[datetime], index: int) -> list[float]:
    heure = instants[index].hour if index < len(instants) else (instants[-1].hour + index - len(instants) + 1) % 24
    fenetre = serie[max(0, index - 6):index]
    moyenne = float(np.mean(fenetre)) if fenetre.size else float(serie[index - 1])
    return [
        *[float(serie[index - lag]) for lag in _LAGS],
        moyenne,
        float(np.sin(2 * np.pi * heure / 24)),
        float(np.cos(2 * np.pi * heure / 24)),
    ]


def _metriques(reel: np.ndarray, predit: np.ndarray) -> dict:
    if reel.size == 0:
        return {}
    erreur = predit - reel
    mae = float(np.mean(np.abs(erreur)))
    rmse = float(np.sqrt(np.mean(erreur**2)))
    denominateur = np.where(np.abs(reel) < 1e-6, np.nan, np.abs(reel))
    mape = float(np.nanmean(np.abs(erreur) / denominateur) * 100) if np.isfinite(denominateur).any() else None
    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mape_pourcent": round(mape, 2) if mape is not None and np.isfinite(mape) else None,
        "n_test": int(reel.size),
        "separation": "chronologique (20 % les plus récents)",
    }


def _repli(instants: list[datetime], serie: np.ndarray, horizon: int, borne_min: float, borne_max: float) -> dict:
    n = serie.size
    x = np.arange(n, dtype=float)
    pente, ordonnee = (np.polyfit(x, serie, 1) if n >= 2 else (0.0, float(serie[-1])))
    profil = {h: [] for h in range(24)}
    for instant, valeur in zip(instants, serie, strict=True):
        profil[instant.hour].append(valeur)
    moyenne_globale = float(np.mean(serie))

    previsions = []
    dernier = instants[-1]
    for pas in range(1, horizon + 1):
        cible = dernier + timedelta(hours=pas)
        base = float(pente * (n - 1 + pas) + ordonnee)
        echantillon = profil.get(cible.hour) or []
        correction = (float(np.mean(echantillon)) - moyenne_globale) if echantillon else 0.0
        valeur = float(np.clip(base + correction, borne_min, borne_max))
        previsions.append({"horodatage": cible.isoformat(), "valeur_prevue": round(valeur, 3)})

    return {
        "methode": "repli_tendance_lineaire_profil_horaire",
        "previsions": previsions,
        "metriques": {},
        "fiabilite": "faible",
        "limites": [
            f"Historique trop court pour un modèle appris ({n} points horaires, minimum {_MIN_POINTS_MODELE}).",
            "Prévision indicative obtenue par extrapolation linéaire et profil horaire moyen.",
        ],
    }


def prevoir(
    points: list[tuple[datetime, float]],
    horizon: int,
    borne_min: float = -np.inf,
    borne_max: float = np.inf,
) -> dict:
    """Prevoit `horizon` pas horaires a partir de l'historique `points`."""
    instants, serie = _serie_horaire(points)
    if serie.size < _MIN_POINTS_REPLI:
        return {
            "methode": "indisponible",
            "previsions": [],
            "metriques": {},
            "fiabilite": "nulle",
            "limites": [
                f"Historique insuffisant : {serie.size} point(s) horaire(s), minimum {_MIN_POINTS_REPLI}."
            ],
        }
    if serie.size < _MIN_POINTS_MODELE:
        return _repli(instants, serie, horizon, borne_min, borne_max)

    from sklearn.linear_model import Ridge

    debut = max(_LAGS)
    X = np.array([_features(serie, instants, i) for i in range(debut, serie.size)], dtype=float)
    y = serie[debut:]

    coupure = max(1, int(y.size * 0.8))
    modele_eval = Ridge(alpha=1.0).fit(X[:coupure], y[:coupure])
    metriques = _metriques(y[coupure:], modele_eval.predict(X[coupure:]))

    # Modele final reentraine sur tout l'historique disponible.
    modele = Ridge(alpha=1.0).fit(X, y)

    serie_etendue = list(serie)
    instants_etendus = list(instants)
    previsions = []
    for pas in range(1, horizon + 1):
        cible = instants[-1] + timedelta(hours=pas)
        instants_etendus.append(cible)
        courant = np.array(serie_etendue, dtype=float)
        caracteristiques = np.array([_features(courant, instants_etendus, courant.size)], dtype=float)
        valeur = float(np.clip(modele.predict(caracteristiques)[0], borne_min, borne_max))
        serie_etendue.append(valeur)
        previsions.append({"horodatage": cible.isoformat(), "valeur_prevue": round(valeur, 3)})

    rmse = metriques.get("rmse")
    if rmse is None:
        fiabilite = "indeterminee"
    elif rmse <= 0.15 * max(float(np.std(y)), 1e-6) * 2:
        fiabilite = "bonne"
    else:
        fiabilite = "moyenne"

    return {
        "methode": "ridge_lags_1_2_3_24_moyenne_glissante_heure_cyclique",
        "previsions": previsions,
        "metriques": metriques,
        "fiabilite": fiabilite,
        "limites": [
            "Modèle entraîné sur des données simulées : les performances ne reflètent pas un déploiement réel.",
            "La prévision est récursive : l'erreur s'accumule avec l'horizon.",
            "Aucune variable exogène (météo prévue, trafic, événements) n'est utilisée.",
        ],
    }
