# Tests de charge (k6)

Une question par étape, avec toujours les mêmes scénarios, les mêmes données de départ et la même version de
l'application, celle de `k8s/base/kustomization.yaml`. D'une étape à l'autre, seule la configuration change : cœurs,
pods, autoscaling, cache.

| Étape | Montages | Question |
|---|---|---|
| A | `A1`, `A2`, `A3` : Docker, une instance de parking-service avec 1, 2 ou 3 cœurs | Que donnent plus de cœurs, sans Kubernetes ? |
| B | `B1`, `B2`, `B4` : Kubernetes, 1, 2 ou 4 pods fixes d'un cœur | Que donnent plus de pods ? |
| C | `C` : Kubernetes avec autoscaling, de 2 à 6 pods | Réagit-il assez vite au pic ? |
| D | `D` : étape C + cache des lectures | De combien le cache soulage-t-il la base ? |

## Scénarios

| | `normal` | `stadium` |
|---|---|---|
| Situation | Journée ordinaire : une place près du travail, puis une autre le soir | Les billets d'un match sont mis en vente : tout le monde cherche une place près du stade |
| Charge | 4 personnes par seconde pendant 3 minutes | 5 par seconde, puis 40 en 10 secondes, pendant 2 minutes, puis retour au calme |
| Parkings | 46 parkings de 40 places | 4 parkings de 300 places, pour environ 6 000 personnes |
| Chaque personne | Liste, places libres, plan, réservation, annulation, deux fois | Liste, places libres des 4 parkings, plan, réservation ; recommence si c'est complet |

Neuf personnes sur dix arrivent déjà connectées, avec un jeton préparé par `run.py`. La dixième donne son mot de passe,
ce qui demande un calcul volontairement lent à user-service.

Les personnes arrivent au même rythme même si l'application ralentit, comme dans la réalité. Si k6 n'a plus
d'utilisateur disponible, l'arrivée est comptée dans `dropped_iterations` : ces personnes n'ont pas été servies.

## Lancer

Il faut Python 3, Docker, le cluster préparé (`python scripts/setup_cluster.py`) et les images de la version
testée (téléchargées de Docker Hub si elles ne sont pas sur la machine). k6 n'a pas besoin d'être installé : il tourne dans Docker.

```bash
# Essai rapide de tous les montages, environ une minute chacun
python -X utf8 load-tests/run.py --smoke

# La vraie nuit de tests : rien d'autre d'ouvert, PC branché, mise en veille désactivée
python -X utf8 load-tests/run.py --session nuit-1
```

- Relancer la même session continue où elle s'est arrêtée. Un test en échec est noté, et la nuit continue.
- Chaque test : déployer, remettre les données à zéro, échauffement, mesure, vérification des réservations.
- Les données normales ne sont jamais touchées : tout est dans le namespace `parking-load` et dans le projet
  Docker `parking-load`. **Leurs bases sont vidées avant chaque test.**
- Le pic du scénario `stadium` se règle avec deux variables d'environnement : `PEAK=60` (personnes par
  seconde) et `HOLD=90s` (durée). À régler avant la nuit, sur la machine libre : le pic doit saturer `B1`, et
  presque convenir à `C`. Sur la machine du projet : 40, car à 60 même 6 pods ne suffisaient pas. Garder ensuite la même valeur pour toute la session.

## Sur le site en ligne

```bash
python -X utf8 load-tests/online.py     # environ 3 minutes
```

Envoie 250 lectures par seconde au site, sans rien créer, et dessine la réaction de Kubernetes dans
`docs/images/online-spike.png`. Il faut `kubectl` connecté au cluster Google et matplotlib. Le test s'arrête seul si plus de
20 % des demandes échouent.

## Résultats

Les résultats commentés sont dans le [rapport](../docs/REPORT.md#7-load-tests).

| Session | Version | Contenu |
|---|---|---|
| `nuit-1` | 3.0.2 | Les deux scénarios, deux fois. Le débit de `stadium` y varie d'un test à l'autre : les connexions à la base étaient sans cesse rouvertes |
| `nuit-2` | 3.0.3 | `stadium` seulement, après la correction. **C'est elle qui compte pour ce scénario** |

Dans `load-tests/results/<session>/`. Les essais rapides vont dans `results/smoke/`, hors de Git : **leurs
chiffres ne veulent rien dire**, ils montrent seulement que tout fonctionne.

| Fichier | Contenu |
|---|---|
| `summary.md` | Médiane des répétitions, par scénario et par montage |
| `runs.csv` | Une ligne par test : débit, temps de réponse, erreurs, réservations, doubles réservations, processeur |
| `<test>-timeline.csv` | Débit, temps de réponse et erreurs toutes les 5 secondes |
| `<test>-resources.csv` | Conteneurs, processeur et mémoire de chaque service au cours du test |
| `raw/` | Mesures brutes de k6, hors de Git (trop grosses). `run.py --recompute` refait les autres fichiers à partir d'elles |

`python load-tests/charts.py nuit-2` dessine les graphiques du rapport (il faut `matplotlib`).

Les débits et les temps de réponse sont ceux des requêtes réussies, pendant le pic pour `stadium`. Sinon, un pod
débordé paraîtrait très rapide : il renvoie des milliers d'erreurs en moins d'une milliseconde.

Après chaque test, `run.py` compare les confirmations reçues par k6, la base et les notifications. Une double
réservation, un parking trop plein ou une notification perdue donne `status=problem`.

## Ce qui est comparable

- Mêmes données, même k6, mêmes limites pour les bases (2 cœurs pour `parking-db`) dans toutes les étapes.
- `A1` et `B1`, `A2` et `B2` donnent autant de cœurs à parking-service. Mais Kubernetes ajoute Istio
  (chiffrement, HTTPS) : la différence entre A et B mesure les deux ensemble.
- k6 a deux threads réservés (`k6_cpu` proche de 2 : c'est lui qui limite, pas l'application). Tout tourne sur
  la même machine.
