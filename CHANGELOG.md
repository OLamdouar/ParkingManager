# Changelog

Les changements importants de chaque version, de la plus récente à la plus ancienne.
Les numéros suivent le [versionnage sémantique](https://semver.org/lang/fr/). La date est celle du
dernier changement de la version.

## 2.3.0 (2026-12-28)

Déploiement complet sur Kubernetes.

### Ajouté
- Une base PostgreSQL par service dans le cluster, chacune avec son volume (StatefulSet).
- Frontend React et gRPC dans le cluster ; l'Ingress suit les mêmes routes `/api` que la gateway de
  Docker Compose.
- Deux pods pour `frontend`, `user-service` et `parking-service`.
- Un namespace dédié et un déploiement en une commande : `kubectl apply -k k8s`.

### Corrigé
- Plusieurs pods peuvent démarrer en même temps sur une base vide.
- Une route `/api` inconnue renvoie une erreur 404 en JSON au lieu de la page web.

## 2.2.0 (2026-12-28)

Interface web.

### Ajouté
- Application React adaptée au mobile : trouver un parking, voir le plan des places, réserver, gérer
  ses véhicules et ses réservations, lire ses notifications.
- Ajout, modification et suppression des parkings depuis l'interface.

### Modifié
- **À adapter :** à travers la gateway, l'API REST est maintenant sous `/api` (`/parkings` devient
  `/api/parkings`). Les ports directs des services ne changent pas.
- Quand un service est arrêté, la gateway répond une erreur en 2 secondes environ.

## 2.1.0 (2026-12-28)

Une base de données par service.

### Ajouté
- Une base PostgreSQL pour chaque service, sur un réseau privé : les données survivent aux
  redémarrages et un service ne peut pas lire la base d'un autre.
- Erreur 503 quand la base d'un service est indisponible.

### Modifié
- Les verrous de la base empêchent de réserver deux fois la même place, même avec plusieurs
  instances du service.
- Les notifications ne sont plus limitées aux 1000 dernières.

## 2.0.0 (2026-12-28)

Nouvelle structure des services, gRPC et Docker Compose.

### Ajouté
- Docker Compose pour le développement, avec une gateway nginx et le rechargement à chaud.
- Communication gRPC entre `parking-service` et `user-service`.
- Nouvelles routes : `PATCH /users/{id}`, `GET /vehicles/{id}`, `PATCH /parkings/{id}`,
  `GET /spots/{id}`, `GET /reservations/{id}`, `GET /parkings/{id}/reservations` et
  `GET /notifications/{id}`.
- Pagination (`limit`, `offset`) sur les listes et filtre par événement sur les notifications.

### Modifié
- Chaque service est organisé en dossiers dans `src/` (routes, logique métier, clients).
- **À adapter :** le point d'entrée passe de `app.main:app` à `src.main:app`.
- **À adapter :** `USER_SERVICE_URL` est remplacé par `USER_SERVICE_GRPC_ADDR` (`hôte:port`).

### Corrigé
- `PATCH /spots/{id}` renvoie 409 au lieu de libérer une place réservée, ce qui permettait de la
  réserver deux fois.
- Deux requêtes simultanées ne peuvent plus créer le même email ou la même plaque.

## 1.3.0 (2026-12-24)

Événements et notifications.

### Ajouté
- `notification-service`, qui crée une notification à chaque réservation ou annulation.
- Événements `reservation.created` et `reservation.cancelled`, publiés sur Redis.

## 1.2.0 (2026-12-24)

Tag Git : `v1.2-rest`.

### Ajouté
- Réservations : créer, lister et annuler.
- Appel REST de `parking-service` vers `user-service` pour vérifier l'utilisateur et son véhicule.

## 1.1.0 (2026-12-24)

Tag Git : `v1.1-k8s`.

### Ajouté
- `parking-service` : parkings, places voiture et moto, disponibilité.
- `user-service` : utilisateurs et véhicules.
- Une image Docker par service.
- Déploiement Kubernetes avec un Ingress comme point d'entrée unique.
