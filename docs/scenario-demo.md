# Scénario de démonstration

Mini-projet 13 · Groupe 5 — Hatim Tajimi, Saad Belekbira, Houssam El Moutaqui
Durée visée : **13 min 30**, somme des durées annoncées ci-dessous. Pour tenir
en 10 minutes, raccourcir les séquences 2, 6 et 8 — jamais les séquences 4 et 5,
qui sont le cœur de la démonstration. Date de présentation : 23/12/2026.

---

## 0. Préparation (avant de passer devant le jury)

```bash
cd projet
source .venv/bin/activate
python -m scripts.seed_demo --jours 14 --reinitialiser    # ~90 s
```

Trois terminaux prêts, et un onglet sur `http://127.0.0.1:8000/docs`.

```bash
# Terminal 1
uvicorn backend.app.main:app --reload

# Terminal 2
streamlit run frontend/Tableau_de_bord.py

# Terminal 3 : laissé libre pour les démonstrations en ligne de commande
```

Vérification rapide avant de commencer : `curl http://127.0.0.1:8000/api/v1/sante`
doit répondre `"service_ia": "disponible"`.

---

## 1. Le problème et le parti pris (1 min 30) — *à l'oral*

Montrer le tableau de bord, puis énoncer l'idée directrice :

> « Une plateforme de qualité de l'air doit distinguer trois choses que l'on
> confond souvent. Une humidité de 150 % est une **donnée fausse** : on la
> refuse. Un PM2.5 à 82 µg/m³ est une **donnée vraie qui dépasse un seuil** :
> c'est un fait certain, calculé par une règle. Un PM2.5 à 28 µg/m³ qui ne
> dépasse rien mais qui est inhabituel sur cette station est une **estimation**
> d'un modèle : on la signale, avec son score et ses limites, pour vérification
> humaine. Cette distinction structure tout notre code. »

Pointer sur le tableau de bord les trois états : `✓ Conforme`, `▲ Anomalie`,
`■ Dépassement`.

## 2. Tableau de bord (1 min 30)

| À montrer | À dire |
|---|---|
| Les 4 chiffres clefs | 1344 mesures, 4 stations, indice moyen du réseau, alertes ouvertes par sévérité |
| La courbe temporelle | changer d'indicateur dans le filtre ; les **seuils et les unités sont affichés sur le graphique**, lus depuis `GET /api/v1/seuils` |
| Les croix sur la courbe | ce sont les mesures signalées : le symbole porte l'information, pas seulement la couleur |
| « Voir les données du graphique » | chaque graphique est doublé d'un tableau : lisible sans dépendre des couleurs |
| La carte du réseau | la couleur indique l'état, la taille l'indice : deux canaux indépendants |
| La comparaison des stations | `STA-RBT-01` (axe routier) est nettement plus chargée que `STA-RBT-03` (quartier administratif) — le générateur simule des profils différents |

## 3. Collecte temps réel (1 min 30)

Terminal 3 :

```bash
python -m scripts.simulate_sensors --iterations 12 --intervalle 2 --anomalies 0.25
```

Commenter la sortie pendant qu'elle défile :

```
[004] STA-RBT-01 -> 201 | statut=depassement AQI=200 pm25=125.02 alertes=2
[005] STA-RBT-02 -> 201 | statut=ok          AQI=50  pm25=11.48  alertes=0
```

> « Quatre capteurs simulés, chacun avec **sa propre clé**. L'API valide,
> calcule l'indice, évalue les seuils, interroge le modèle et ouvre les alertes
> nécessaires, en 16 ms en moyenne. »

Revenir sur le tableau de bord, recharger : les compteurs et la courbe ont bougé.

## 4. Les trois notions, en direct (3 min) — **le cœur de la démonstration**

Page **Capteur simulé**. Tableau des scénarios d'erreur affiché en bas de page.

| # | Manipulation | Résultat attendu | Phrase clef |
|---|---|---|---|
| 1 | Humidité à **150 %** → Transmettre | `422 VALIDATION_ERROR`, le champ fautif est nommé | « Donnée **invalide**. Elle n'entre pas en base. » |
| 2 | Humidité à 62, **PM2.5 à 120** → Transmettre | `201`, statut `depassement`, tableau des dépassements, alerte ouverte | « Donnée **valide** qui dépasse un seuil. C'est un **fait**, calculé par une règle, avec sa source OMS. » |
| 3 | Retransmettre **le même horodatage** | `409 MESURE_DUPLIQUEE` | « La contrainte d'unicité est **en base**, pas seulement dans le code. » |
| 4 | Température **1 °C**, humidité **99 %**, ozone **2**, polluants normaux | `201`, statut `anomalie`, indicateurs suspects listés, limites affichées | « Chaque valeur est plausible. C'est la **combinaison** qui ne s'est jamais vue. Aucun seuil n'est dépassé : un système à base de seuils seuls serait passé à côté. Et le modèle annonce son score, sa confiance **et ses limites**. » |
| 5 | Forcer `station_code` = `STA-RBT-02` | `403 STATION_NON_AUTORISEE` | « Une clé n'écrit que sur **sa** station. » |
| 6 | Vider le champ de clé | `401 API_KEY_MANQUANTE` | « Un compte d'opérateur ne permet pas d'écrire une mesure : les deux moyens d'authentification sont disjoints. » |

## 5. Traitement d'une alerte (1 min 30)

Page **Alertes**.

1. Filtrer sur `Origine = Anomalie statistique` : montrer le message, qui
   **demande explicitement une vérification humaine**.
2. Filtrer sur `Origine = Dépassement de seuil` : montrer la valeur, le seuil,
   l'unité et le compteur d'occurrences.
   > « Un épisode de pollution de six heures donne **une** alerte à six
   > occurrences, pas six alertes. »
3. Sélectionner une alerte ouverte → **acquitter** avec un commentaire.
4. La même alerte → **clôturer**.
5. Tenter de l'**acquitter à nouveau** → `409 TRANSITION_INTERDITE`, avec le
   statut courant et les actions encore possibles.
   > « Le cycle de vie est ouverte → acquittée → clôturée. Rien n'est jamais
   > supprimé : l'historique est conservé, avec l'auteur et la date de chaque
   > transition. »

## 6. Prévision (1 min)

Page **Prévisions** : `STA-RBT-01`, `pm25`, horizon 12 h → *Calculer*.

> « Régression ridge sur variables de retard. Point important : l'évaluation
> utilise une séparation **chronologique**, jamais aléatoire. Un découpage
> aléatoire entraînerait le modèle sur des heures postérieures à celles qu'il
> doit prédire : les métriques seraient excellentes et sans aucune valeur. Ici
> MAE 3,58 µg/m³ sur la fenêtre de test, et les limites sont affichées sous le
> graphique : la prévision est récursive, donc l'erreur s'accumule. »

Le trait **discontinu** distingue la prévision indépendamment de la couleur.

## 7. Sécurité et administration (1 min 30)

Page **Administration**, connecté en `admin`.

| Onglet | À montrer |
|---|---|
| Clés capteur | émettre une clé → la valeur **n'apparaît qu'une fois** ; le listing ne montre que l'identifiant public, dérivé de l'empreinte SHA-256 |
| Clés capteur | révoquer une clé, puis réessayer un envoi sur la page Capteur simulé → `403 API_KEY_REVOQUEE` |
| Journal | connexions, émissions de clés, ingestions… **aucun secret**, aucun mot de passe, aucun jeton |
| Service intelligent | état du modèle, puis réentraînement sur l'historique |

Puis se déconnecter, se reconnecter en `operateur` et réouvrir la page
Administration :

> « Message explicite, et surtout l'API refuserait de toute façon avec un
> `403` : le contrôle de rôle est **côté serveur**, sur chaque endpoint. »

## 8. Qualité du code (1 min 30)

Terminal 3 :

```bash
pytest
```

> « 112 tests. Ils couvrent les six exigences du plan minimal du sujet et
> l'annexe A.5. Ils ont trouvé **trois défauts réels** à la première exécution
> complète : les agrégats du tableau de bord ignoraient le filtre de station ;
> la connexion renvoyait 422 au lieu de 401 sur un mot de passe court, ce qui
> révélait notre politique de mot de passe ; et un fragment de clé capteur était
> stocké en base. Les trois sont corrigés, et chacun a laissé un test derrière
> lui. »

Puis la documentation de l'API sur `/docs` :

> « 20 endpoints, documentés automatiquement par FastAPI, avec les schémas de
> validation et des exemples. »

Et si le temps le permet :

```bash
python -m scripts.evaluer_modele --jours 7
```

> « Le générateur injecte des événements dont on connaît la nature : on a donc
> une vérité terrain. La règle de seuil ne se trompe jamais quand elle alerte
> (précision 1,000), mais son rappel tombe à **zéro** sur les pannes de capteur.
> Le modèle les détecte à 100 %, avec en contrepartie une précision de 0,489 :
> environ une alerte d'anomalie sur deux est fausse. Les deux sont complémentaires,
> et c'est pour cela que nous les avons gardés séparés. »

## 9. Limites (30 s) — *à l'oral, ne pas l'esquiver*

> « Trois limites assumées. Les données sont simulées, donc les performances du
> modèle ne sont pas transposables au réel. L'indice de qualité de l'air est une
> version simplifiée de l'EAQI, calculée sur une mesure instantanée alors que
> l'indice officiel s'appuie sur des moyennes. Et la limitation de débit est en
> mémoire : correcte pour un prototype mono-processus, à remplacer par Redis
> pour un déploiement à plusieurs instances. »

---

## Aide-mémoire

| Élément | Valeur |
|---|---|
| API | `http://127.0.0.1:8000` |
| Documentation | `http://127.0.0.1:8000/docs` |
| Interface | `http://localhost:8501` |
| Opérateur | `operateur` / `Operateur#2026` |
| Administrateur | `admin` / `Admin#2026` |
| Stations | `STA-RBT-01` (axe routier), `STA-RBT-02` (gare), `STA-RBT-03` (quartier administratif), `STA-TMR-01` (périphérie, en maintenance) |
| Réinitialiser | `python -m scripts.seed_demo --jours 14 --reinitialiser` |

### Si quelque chose tombe en panne

| Symptôme | Cause probable | Geste |
|---|---|---|
| L'interface affiche « Impossible de joindre l'API » | API arrêtée | relancer `uvicorn backend.app.main:app` |
| `409 MESURE_DUPLIQUEE` inattendu | horodatage déjà utilisé | changer la minute dans le formulaire |
| `429 RATE_LIMIT_EXCEEDED` | envois trop rapprochés | attendre 60 s, ou le présenter comme la démonstration du quota |
| Aucune station dans l'interface | base vide | `python -m scripts.seed_demo --reinitialiser` |
| « Aucune clé de démonstration trouvée » | `data/cles_capteurs.json` absent | `python -m scripts.seed_demo` (sans `--reinitialiser`) |
