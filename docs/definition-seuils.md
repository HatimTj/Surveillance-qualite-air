# Définition des seuils et dictionnaire des indicateurs

Livrable explicitement demandé par le sujet. Source unique de vérité :
`backend/ai/thresholds.py`, exposée par `GET /api/v1/seuils` et utilisée par
l'interface pour afficher unités et seuils — ces valeurs ne sont écrites qu'une
seule fois dans tout le projet.

---

## 1. Les trois niveaux de lecture d'une valeur

```
                         valeur mesurée
                               │
          ┌────────────────────┴────────────────────┐
          │ 1. dans la plage plausible ?            │
          └────────────┬───────────────┬────────────┘
                   non │               │ oui
                       ▼               ▼
            422 refusée      ┌──────────────────────────────┐
         (donnée invalide)   │ 2. dépasse un seuil métier ? │
                             └──────┬──────────────┬────────┘
                                oui │              │ non
                                    ▼              ▼
                    alerte « seuil »     ┌───────────────────────────┐
                    (FAIT certain)       │ 3. inhabituel pour cette  │
                                         │    station ? (modèle)     │
                                         └──────┬─────────────┬──────┘
                                            oui │             │ non
                                                ▼             ▼
                                 alerte « anomalie »     statut « ok »
                                 (ESTIMATION incertaine)
```

## 2. Dictionnaire des indicateurs

| Clé | Libellé | Unité | Plage plausible | Information | Alerte | Critique |
|---|---|---|---|---|---|---|
| `temperature` | Température de l'air | °C | −40 → 60 | — | — | — |
| `humidite` | Humidité relative | % | 0 → 100 | — | — | — |
| `pm25` | Particules fines PM2.5 | µg/m³ | 0 → 1000 | 15 | 35 | 75 |
| `pm10` | Particules PM10 | µg/m³ | 0 → 2000 | 45 | 80 | 150 |
| `no2` | Dioxyde d'azote | µg/m³ | 0 → 1000 | 25 | 100 | 200 |
| `o3` | Ozone | µg/m³ | 0 → 800 | 100 | 120 | 180 |
| `co` | Monoxyde de carbone | mg/m³ | 0 → 100 | 4 | 10 | 30 |

La température et l'humidité n'ont **pas** de seuil métier : ce ne sont pas des
polluants. Elles servent de contexte au détecteur multivarié, et une valeur
aberrante y signale une panne de capteur, pas un risque sanitaire.

## 3. Origine des valeurs

### Plages plausibles

Bornes de validité physique ou d'exploitation des capteurs. Elles sont
volontairement **larges** : le rôle d'une plage est de refuser l'impossible, pas
de filtrer l'inhabituel — ce second travail revient au détecteur d'anomalies.

| Indicateur | Justification de la plage |
|---|---|
| `temperature` | plage d'exploitation des capteurs météorologiques usuels |
| `humidite` | 0 à 100 % par définition de l'humidité relative |
| `pm25`, `pm10` | 0 par définition d'une concentration ; bornes hautes au-delà des pires épisodes documentés (tempêtes de sable, incendies) |
| `no2`, `o3` | idem, bornes hautes au-delà des maximums observés en milieu urbain |
| `co` | borne haute au-delà des valeurs mesurables en air ambiant |

### Seuils métier

Valeurs indicatives, horizon 24 heures, issues des **lignes directrices OMS
2021** pour la qualité de l'air et des bandes de l'**indice européen EAQI**.

| Indicateur | Référence OMS 2021 | Niveau retenu comme « information » |
|---|---|---|
| `pm25` | moyenne 24 h : 15 µg/m³ | 15 |
| `pm10` | moyenne 24 h : 45 µg/m³ | 45 |
| `no2` | moyenne 24 h : 25 µg/m³ | 25 |
| `o3` | maximum journalier sur 8 h : 100 µg/m³ | 100 |
| `co` | moyenne 24 h : 4 mg/m³ | 4 |

Les niveaux « alerte » et « critique » sont des multiples de la valeur guide,
calés sur les bandes hautes de l'EAQI.

**Précision importante** : ces seuils OMS portent sur des **moyennes** de 8 ou
24 heures. La plateforme les applique à des mesures **instantanées**. C'est une
simplification assumée, adaptée à un prototype de surveillance opérationnelle,
mais qui interdit d'utiliser ces alertes comme communication réglementaire.

## 4. Effet du niveau de dépassement

| Niveau | Statut de la mesure | Alerte ouverte | Sévérité de l'alerte |
|---|---|---|---|
| Information | reste `ok` ou `anomalie` | **non** | — |
| Alerte | `depassement` | oui | `alerte` |
| Critique | `depassement` | oui | `critique` |

Pourquoi le niveau « information » n'ouvre pas d'alerte : le seuil OMS pour les
PM2.5 est de 15 µg/m³, une valeur dépassée très fréquemment en milieu urbain.
Ouvrir une alerte à chaque fois saturerait la file de l'opérateur et rendrait
les alertes réelles invisibles. Le dépassement reste **consigné** dans le champ
`details.depassements` de la mesure et reste consultable sur sa fiche.

## 5. Indice de qualité de l'air

Bandes par polluant, inspirées de l'EAQI (borne haute de chaque sous-indice) :

| Sous-indice | Classe | `pm25` | `pm10` | `no2` | `o3` | `co` |
|---|---|---|---|---|---|---|
| 1 | bon | ≤ 10 | ≤ 20 | ≤ 40 | ≤ 50 | ≤ 4 |
| 2 | moyen | ≤ 20 | ≤ 40 | ≤ 90 | ≤ 100 | ≤ 10 |
| 3 | dégradé | ≤ 25 | ≤ 50 | ≤ 120 | ≤ 130 | ≤ 20 |
| 4 | mauvais | ≤ 50 | ≤ 100 | ≤ 230 | ≤ 240 | ≤ 30 |
| 5 | très mauvais | ≤ 75 | ≤ 150 | ≤ 340 | ≤ 380 | ≤ 40 |
| 6 | extrêmement mauvais | au-delà | au-delà | au-delà | au-delà | au-delà |

L'indice global est le **plus dégradé** des sous-indices disponibles, et la
réponse indique le polluant dominant. L'échelle d'affichage correspondante est
25, 50, 75, 100, 150, 200.

## 6. Détection d'anomalie statistique

Paramètres (configurables par variables d'environnement) :

| Paramètre | Valeur par défaut | Variable d'environnement |
|---|---|---|
| Contamination `IsolationForest` | 0,02 | `ANOMALY_CONTAMINATION` |
| Seuil du score z robuste | 3,5 | `ANOMALY_ZSCORE_THRESHOLD` |
| Historique minimal pour entraîner | 30 mesures | — |
| Historique minimal pour le score z | 10 mesures par indicateur | — |
| Profondeur d'historique lue par mesure | 1000 mesures | — |

Performances mesurées : voir `docs/rapport-modele.md`.

## 7. Adapter les seuils

Les seuils vivent dans le dictionnaire `CATALOGUE` de
`backend/ai/thresholds.py`. Pour les modifier :

1. éditer la `DefinitionIndicateur` concernée (plage, seuils, source, bandes) ;
2. lancer `pytest backend/tests/test_ia.py` — plusieurs tests vérifient des
   valeurs précises et signaleront l'impact du changement ;
3. aucune autre modification n'est nécessaire : l'API, l'interface, les alertes
   et l'indice lisent tous ce même dictionnaire.

Les mesures déjà enregistrées **ne sont pas recalculées** : leur champ `details`
conserve l'analyse telle qu'elle était au moment de l'ingestion. C'est
volontaire — une mesure doit rester explicable avec les règles qui lui ont été
appliquées.
