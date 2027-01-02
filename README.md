# ParkingManager

Gestion de parkings (voiture / moto) en microservices : Python 3.12, FastAPI, Redis.

```
navigateur ──► gateway nginx :8080
                 ├── /       ──► frontend (React)
                 └── /api/   ──► REST
                       ├── user-service ─────────► user-db
                       │     └── événements ──► redis ──► parking-service
                       ├── parking-service ──────► parking-db
                       │     ├── gRPC ──► user-service
                       │     └── événements ──► redis ──► notification-service
                       └── notification-service ─► notification-db
```

| Service | Port sur la machine | Rôle |
|---|---|---|
| `gateway` (nginx) | 8080 | Point d'entrée unique : application et API |
| `frontend` (React, Vite) | par la gateway | Interface web, adaptée au mobile |
| `parking-service` | 8000 | Parkings, places et réservations |
| `user-service` | 8001 (REST), 50051 (gRPC) | Comptes, connexion et véhicules |
| `notification-service` | 8002 | Notifications créées à partir des événements Redis |
| `user-db`, `parking-db`, `notification-db` | 5433, 5434, 5435 | Une base PostgreSQL par service |
| `redis` | 6379 | Événements entre les services (Streams) |

Pour le détail (échanges entre services, routes, tables, pannes et limites connues), voir
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), en anglais.

## Développer avec Docker Compose

```bash
docker compose up --build          # tout démarrer
docker compose logs -f parking-service
docker compose down                # tout arrêter, en gardant les données
docker compose down -v             # tout arrêter et EFFACER les bases
```

- Application : http://localhost:8080. Compte administrateur de développement : `admin@example.com`, mot de passe
  `admin-dev-only`. Lui seul peut ajouter et gérer des parkings ; les autres comptes se créent dans l'application.
- API : http://localhost:8080/api (ex. http://localhost:8080/api/parkings)
- Documentation interactive : `/docs` sur le port de chaque service, ex. http://localhost:8000/docs. Les routes qui
  demandent une connexion s'essaient plutôt avec `curl`, voir [parking-service](parking-service/README.md#avec-docker).
- Une modification dans un dossier `src/` est prise en compte sans reconstruire l'image.
- Après un changement de dépendances (`requirements.txt`, `package.json`), relancer avec `--build`.
- Les tables sont créées au démarrage. Une nouvelle colonne dans une table existante doit être ajoutée à
  la main (voir `UPGRADES` dans le `src/db.py` de `user-service` ou de `notification-service`).
- Tester depuis un téléphone du même réseau Wi-Fi : démarrer avec `GATEWAY_HOST=0.0.0.0` et un autre
  `ADMIN_PASSWORD` (utilisé à la création du compte), puis ouvrir `http://<adresse IP de l'ordinateur>:8080`. Pour
  installer l'application sur le téléphone, il faut HTTPS : voir [Sur un téléphone](#sur-un-téléphone).
- Si un port est déjà pris : `GATEWAY_PORT`, `PARKING_SERVICE_PORT`, `USER_SERVICE_PORT`,
  `USER_SERVICE_GRPC_PORT`, `NOTIFICATION_SERVICE_PORT`, `REDIS_PORT`, `USER_DB_PORT`,
  `PARKING_DB_PORT` ou `NOTIFICATION_DB_PORT` (variables d'environnement ou fichier `.env`).

## Déployer sur Kubernetes (Docker Desktop)

Sur Google Cloud, avec un vrai nom de domaine : voir [terraform/README.md](terraform/README.md).

Prérequis : Kubernetes activé dans Docker Desktop (Settings > Kubernetes), Python 3, et les ports 80 et
443 libres.

```bash
# 1. Une seule fois : installer Istio, créer les mots de passe, les clés et le certificat HTTPS
python scripts/setup_cluster.py

# 2. Déployer : les images viennent de Docker Hub
kubectl apply -k k8s
kubectl -n parking-manager get pods

# 3. Vérifier la sécurité (environ 1 minute)
python scripts/security_test.py
```

L'application est sur https://localhost (API : https://localhost/api). Le certificat est auto-signé : le
navigateur affiche un avertissement la première fois. Juste après le déploiement, l'API peut répondre 503
pendant quelques secondes.

Le mot de passe du compte administrateur (`admin@example.com`) est créé au hasard. Pour le lire :

```bash
kubectl -n parking-manager get secret admin-account -o go-template='{{.data.ADMIN_PASSWORD | base64decode}}'
```

| Composant | Type | Pods | Pourquoi |
|---|---|---|---|
| `parking-service` | Deployment + autoscaling | 2 à 6 | Sans état : les données sont dans les bases |
| `user-service`, `notification-service` | Deployment + autoscaling | 2 à 4 | Sans état |
| `frontend` | Deployment | 2 | Sans état |
| `user-db`, `parking-db`, `notification-db` | StatefulSet + volume | 1 | Les données survivent à la suppression du pod |
| `redis` | Deployment + volume | 1 | Les événements en attente survivent à la suppression du pod |
| `redis-cache` | Deployment | 1 | Cache des lectures et compteurs anti-robots : le perdre est sans conséquence |
| `parking-manager` | Gateway Istio | | HTTPS, et mêmes routes que la gateway de Docker Compose |

- Les images sont publiques sur [Docker Hub](https://hub.docker.com/u/achrafstdioh). Kubernetes utilise d'abord
  celles de la machine, puis les télécharge.
- Déployer une nouvelle version : construire les images avec un nouveau numéro, par exemple
  `docker build -t achrafstdioh/user-service:3.1.0 user-service`, les publier (`docker push`), changer `newTag`
  dans `k8s/base/kustomization.yaml`, puis relancer `kubectl apply -k k8s`. Les pods sont remplacés un par un.
- Tout supprimer, **bases comprises** : `kubectl delete -k k8s`

Venir de la version 2.5, 2.6 ou 2.7 : relancer `python scripts/setup_cluster.py`, qui crée les clés de connexion et
le compte administrateur, **avant** `kubectl apply -k k8s`. Les données sont gardées, mais les anciens profils n'ont
pas de mot de passe : il faut créer un nouveau compte, avec un autre email.

Venir de la version 2.4 ou avant : les données sont gardées. `setup_cluster.py` remplace les mots de passe
de développement, dans les bases aussi. L'ancien contrôleur `ingress-nginx` occupe les ports 80 et 443 : il
faut l'arrêter avant l'étape 1, puis supprimer les anciennes routes.

```bash
kubectl -n ingress-nginx scale deploy/ingress-nginx-controller --replicas=0
kubectl -n ingress-nginx patch svc ingress-nginx-controller -p '{"spec":{"type":"ClusterIP","externalTrafficPolicy":null}}'
kubectl -n parking-manager delete ingress --all
```

### Sur un téléphone

L'application s'installe sur l'écran d'accueil et s'ouvre même sans réseau. Le navigateur l'exige en HTTPS, avec un
certificat reconnu par le téléphone, connecté au même réseau Wi-Fi que l'ordinateur.

```bash
python scripts/setup_cluster.py --phone
```

1. Le script crée un certificat pour cet ordinateur et affiche les deux adresses à utiliser. Il écrit aussi
   `phone-ca.crt`, à envoyer sur le téléphone.
2. Installer ce fichier sur le téléphone :
   - Android : Paramètres > Sécurité > Chiffrement et identifiants > Installer un certificat > Certificat CA ;
   - iPhone : ouvrir le fichier, Réglages > Profil téléchargé > Installer, puis Réglages > Général > Informations >
     Réglages des certificats > activer « ParkingManager (test) ».
3. Ouvrir l'adresse affichée, puis « Installer l'application » dans la page Profil (sur iPhone, dans Safari :
   Partager > Sur l'écran d'accueil).

Si la page ne s'ouvre pas, le pare-feu de Windows bloque sans doute le port 443. La clé qui a signé ce certificat est
détruite aussitôt : personne ne peut s'en servir pour imiter un autre site. Le certificat peut être supprimé du
téléphone après les essais. Si l'adresse IP de l'ordinateur change et que le nom en `.local` ne marche pas,
relancer le script et réinstaller le fichier.

### Sécurité

| Protection | Où |
|---|---|
| Connexion par mot de passe (Argon2id) et jeton signé (JWT) ; chacun ne voit que ses données | `user-service/src/services/accounts.py`, `src/auth.py` de chaque service |
| Limites contre les robots, comptées dans Redis, et calcul demandé à l'inscription | `src/rate_limit.py`, `user-service/src/services/proof.py` |
| HTTPS pour le navigateur (HTTP est redirigé) | `k8s/istio/gateway.yaml` |
| mTLS : échanges chiffrés entre les pods, avec une identité prouvée des deux côtés | `k8s/istio/mtls.yaml` |
| Chaque service ne joint que ce dont il a besoin, vérifié sur l'identité et sur le réseau | `k8s/istio/authorization.yaml`, `k8s/base/network-policies.yaml` |
| Mots de passe et clés aléatoires, créés dans le cluster, jamais dans Git | `scripts/setup_cluster.py` |
| Aucun droit sur Kubernetes pour les services, deux rôles limités pour les personnes (RBAC) | `k8s/base/rbac.yaml` |
| Conteneurs sans root, sans privilèges, avec un disque en lecture seule | `k8s/base/*.yaml` |

Le détail est dans [docs/SECURITY.md](docs/SECURITY.md), et les limites dans
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#4-known-limits). Docker Compose
reste un environnement de développement : HTTP et mots de passe `dev`.

## Voir la santé de l'application

`kubectl` parle au dernier cluster utilisé : `kubectl config current-context` dit lequel.

```bash
kubectl -n parking-manager get pods               # READY 2/2 : le service et son proxy Istio sont prêts
kubectl -n parking-manager get hpa                # autoscaling : processeur utilisé et nombre de pods
kubectl -n parking-manager top pods               # processeur et mémoire de chaque pod
kubectl -n parking-manager logs deploy/parking-service -c parking-service --tail=50
```

Sur Google Cloud, les mesures sont gardées et affichées en graphiques dans la
[console](https://console.cloud.google.com/kubernetes/workload/overview?project=parkingmanager-mlsd-2027)
(il faut un compte qui a accès au projet) :

- Kubernetes Engine > Workloads > `parking-service` : processeur, mémoire, nombre de pods, journaux ;
- Kubernetes Engine > Clusters > `parking-manager` > Observability : tout le cluster.

Google les collecte avec son propre Prometheus. Le projet n'installe donc ni Prometheus, ni Grafana. Sur Docker Desktop,
il n'y a pas de graphiques : seulement les commandes ci-dessus.

## Une base de données par service

Chaque service est seul propriétaire de ses données :

- Chaque base est sur un réseau Docker privé : `user-service` ne peut pas joindre `parking-db`.
- Pour lire les données d'un autre service, il faut passer par son API (gRPC) ou ses événements.
- Il n'y a pas de clé étrangère entre deux bases. Une réservation garde `user_id`, `vehicle_id`
  et une copie de la plaque. `user_id` vient du jeton de connexion ; le véhicule est vérifié par gRPC.
- Une panne reste isolée : sans `parking-db`, les parkings répondent 503 mais les utilisateurs
  et les notifications fonctionnent toujours.

Supprimer un utilisateur ou un véhicule annule ses réservations : le service Utilisateurs publie un
événement, et le service Parkings réagit.

## Communication entre les services

- **Navigateur → services** : REST, à travers la gateway nginx (`gateway/nginx.conf`).
- **parking-service → user-service** : gRPC, pour vérifier l'utilisateur et son véhicule avant
  une réservation. L'adresse est dans `USER_SERVICE_GRPC_ADDR`.
- **parking-service → notification-service** et **user-service → parking-service** : événements
  Redis Streams. Une réservation réussit donc même si les notifications sont arrêtées.

Aucun événement n'est perdu : il est enregistré dans la base avec la modification qu'il annonce, puis
envoyé à Redis, qui le garde jusqu'à ce qu'il soit traité.

Le contrat gRPC est dans `proto/`. Après une modification, régénérer le code puis le commiter :

```bash
pip install -r user-service/requirements-dev.txt
python scripts/generate_protos.py
```

## Structure d'un service

```
src/
  main.py       assemble l'application
  routes/       endpoints HTTP
  services/     logique métier
  clients/      appels aux autres systèmes (gRPC, Redis)
  generated/    code gRPC généré, ne pas modifier (parking-service et user-service)
  grpc_server.py  serveur gRPC (user-service seulement)
  schemas.py    modèles Pydantic
  models.py     tables de la base
  db.py         connexion à PostgreSQL
  auth.py       qui fait la requête : vérifie le jeton (même fichier dans les trois services)
  errors.py     erreurs métier et leur code HTTP
  config.py     variables d'environnement
tests/
```

## Tests

Les tests Python utilisent un vrai PostgreSQL, dans des bases séparées (`..._test`), et un vrai Redis :

```bash
docker compose up -d user-db parking-db notification-db redis
cd parking-service                 # ou user-service, notification-service
pip install -r requirements-dev.txt
pytest
```

Frontend :

```bash
cd frontend
npm install
npm test
npm run build                      # vérifie aussi les types
```

Pannes : ce script arrête chaque composant à tour de rôle et vérifie qu'aucun événement n'est perdu.

```bash
docker compose up -d --build --wait
python scripts/failure_test.py
```

Robots : ce script crée des comptes en série, réserve en masse et essaie des mots de passe. Il vérifie qu'il est arrêté.

```bash
python scripts/bot_test.py
```

Charge : voir [load-tests/README.md](load-tests/README.md).

## Intégration continue

GitHub Actions (`.github/workflows/ci.yml`) lance à chaque push sur `main` et à chaque pull request :
les tests Python et frontend, la vérification des fichiers Kubernetes, puis la construction des images.
Trivy fait échouer la vérification si un réglage Kubernetes est dangereux, ou si une image contient une
faille grave qui a déjà une correction.

### Mise en ligne automatique

Un tag de version met à jour https://parkingmanager.duckdns.org :

1. écrire le nouveau numéro dans `gke/kustomization.yaml` et le changelog, puis fusionner dans `main` ;
2. créer le tag : `git tag v3.1.0 && git push origin v3.1.0`.

GitHub Actions relance les tests, publie les images sur Google Cloud, puis remplace les pods un par un. Si la nouvelle
version ne démarre pas ou si le site ne répond plus, `scripts/deploy.py` remet la version précédente.

GitHub n'a aucun mot de passe de Google : il utilise un jeton de courte durée, accepté seulement pour un tag de
version de ce dépôt. Dans le cluster, il peut changer la version des quatre services, et rien d'autre. Un changement
dans les fichiers Kubernetes se fait donc à la main : `kubectl apply -k gke`.

Le tag publie aussi les images sur Docker Hub si le dépôt a la variable `DOCKERHUB_USERNAME` et le secret
`DOCKERHUB_TOKEN` (Settings > Secrets and variables > Actions).
