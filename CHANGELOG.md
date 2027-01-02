# Changelog

Notable changes in each version, newest first. Version numbers follow
[semantic versioning](https://semver.org/). Each date is the day the version's last change was made.

## 3.3.2 (2027-01-02)

The rule of 3.3.1 is now strict. **Kubernetes files changed**: run `kubectl apply -k k8s` (or `-k gke`) to update.

### Fixed
- In 3.3.1, the two `parking-service` pods still ended up together, because the other machine was almost full. Kubernetes
  must now spread the pods of each service, and may add a machine to do so.

### Changed
- `notification-service` reserves 0.1 core instead of 0.25, which makes that room. It still scales at the same use.

## 3.3.1 (2027-01-02)

The pods of a service run on different machines. **Kubernetes files changed**: run `kubectl apply -k k8s` (or `-k gke`) to
update.

### Fixed
- Both `parking-service` pods could run on the same machine, so losing it stopped reservations. Kubernetes now spreads the
  pods of each service over the machines when there is room.
- The gateway, the only way into the site, had a single pod. It now has two. Run `scripts/setup_cluster.py` again to get it.

## 3.3.0 (2027-01-02)

A ticket with a QR code for each reservation.

### Added
- "Billet" shows the QR code of a reservation, with a short code below in case it cannot be scanned. The browser draws it,
  so it also works without a network.
- `/billet`: an administrator checks a ticket by scanning it with a phone, or by typing its code. A cancelled reservation
  is refused.
- `GET /reservations/code/{code}`. Reservations already made get a code when the service starts.
- `load-tests/online.py` sends a spike of reads to the live site and draws how Kubernetes reacts.

## 3.2.0 (2027-01-02)

Protection against bots. **Kubernetes files changed**: run `kubectl apply -k k8s` (or `-k gke`) to update.

### Added
- Limits per IP address on logins (60 per 10 minutes) and sign-ups (20 per hour), and per account on reservation requests
  (20 per 10 minutes). Above them: 429, with the time to wait. The counters are in `redis-cache`, shared by all the pods.
- An account can hold 5 current reservations at most.
- The browser solves a short calculation before creating an account (proof of work, `GET /auth/challenge`), which makes
  creating accounts in bulk expensive.
- `robots.txt`.
- `scripts/bot_test.py` behaves like a bot and checks that it is stopped.
- README: how to see the health of the application.

### Changed
- `POST /auth/register` needs a `proof`. Scripts that create accounts can use `scripts/proof.py`.
- Wrong passwords are counted in `redis-cache` too. `user-service` may now connect to it.

## 3.1.0 (2027-01-01)

Online on Google Cloud, and updated automatically.

### Added
- The application runs on Google Kubernetes Engine at <https://parkingmanager.duckdns.org>, with a trusted HTTPS
  certificate that renews itself.
- `terraform/` describes all the Google Cloud infrastructure.
- `scripts/setup_cluster.py --gke` prepares the Google cluster, and `gke/` holds its settings.
- A version tag runs the tests, publishes the images and updates the site. If the new version does not start, the
  previous one comes back.
- GitHub holds no Google password: it proves its identity with a short-lived token, and may only change the version of
  the four services.

### Changed
- `scripts/setup_cluster.py` stops when kubectl points to the other kind of cluster, local or Google.

## 3.0.3 (2026-12-30)

Database connections are kept open under load.

### Fixed
- Each service kept 10 database connections and opened up to 20 more during a spike, but closed those after every use.
  Opening one costs the database far more than a read, so a short burst could leave a pod slow until traffic fell. Each
  service now keeps up to 20 connections open. In a test of 800 reads in short bursts, it opens 20 instead of 406.

## 3.0.2 (2026-12-30)

Notifications no longer fall behind.

### Fixed
- `notification-service` saved events one by one, waiting for the disk each time: about 7 per second on a slow disk,
  when ordinary traffic produces 16. Notifications could arrive minutes late. It now saves up to 50 together. As before,
  no event is lost or saved twice.

## 3.0.1 (2026-12-30)

Stays up under heavy traffic. The first load test of 3.0.0 on the free laptop found these three faults.

### Fixed
- `user-service` ran out of memory and restarted when many people logged in at the same time. For 600 logins from 40
  threads, checking passwords now takes 58 MiB instead of 780.
- The HTTPS gateway ran out of memory during a spike and refused every request for a few seconds. Its limit is now
  768 MiB. Run `scripts/setup_cluster.py` again to apply it.
- Kubernetes restarted pods that were busy but healthy, which left even fewer to answer. A pod is now restarted only
  after about a minute without an answer.

## 3.0.0 (2026-12-29)

Login, and an application that can be installed on a phone.

### Added
- Accounts with a password, on the new `/auth` routes: sign up, log in, log out. Passwords are stored hashed (Argon2id).
- A signed token (JWT) that each service checks by itself, renewed in the background for 30 days.
- An administrator account, created at the first start. Only it can add, edit and delete parkings.
- After 10 wrong passwords, an account refuses logins for 15 minutes.
- The interface can be installed on a phone or computer (PWA). It opens without a network and shows the last known
  reservations.
- `scripts/setup_cluster.py --phone` creates an HTTPS certificate that a phone on the same network can trust.

### Changed
- **Breaking:** every route needs a login, except looking at the parkings. People only see and change their own
  account, vehicles, reservations and notifications.
- **Breaking:** a reservation is always for the person logged in: `user_id` is no longer sent. `POST /users` is
  replaced by `POST /auth/register`.
- **Breaking:** run `scripts/setup_cluster.py` again before `kubectl apply -k k8s`: it creates the login keys. The data
  is kept, but earlier profiles have no password, so nobody can log in to them.
- When a session has expired, the interface says that the request was not sent, and comes back to the same page
  after the login.
- The images are on Docker Hub, and the Kubernetes files use them: building them is no longer needed.
- `load-tests/`: all the setups use the same version, only their configuration changes. One person in ten logs in
  during the test.

### Fixed
- `load-tests/`: a database stopped too abruptly could take more than a minute to restart and make the next test fail.

## 2.7.0 (2026-12-29)

Read cache: many people can look at the same parkings without asking the database each time.

### Added
- `parking-service` keeps the list of parkings, their details, free spots and maps in a separate Redis,
  `redis-cache`, for up to 5 seconds. Any change makes the stored values unusable at once.
- Reservations never use the cache: they always check the database.
- Without the cache, everything is read from the database, as before.
- `load-tests/`: setup `D`, autoscaling with the cache.

### Measured
With 3.0.3, during a two-minute spike of 40 new people per second, compared with autoscaling alone:
- Half the answers arrive within 0.003 seconds instead of 2.7, and 95% within 0.05 seconds instead of 5.4.
- No request fails, instead of 2.9%.
- `parking-db` uses 60% less CPU, and `parking-service` 57% less.

## 2.6.0 (2026-12-29)

Autoscaling: more pods when traffic rises, fewer when it falls.

### Added
- `parking-service` runs from 2 to 6 pods, `user-service` and `notification-service` from 2 to 4, depending on
  their processor use. Scaling up is fast, scaling down is gradual.
- `scripts/setup_cluster.py` also installs metrics-server, which measures the pods.
- `load-tests/`: two k6 scenarios, an ordinary day and a stadium event, and one script that runs them on each
  setup, records the measurements and checks that no spot is reserved twice.

### Changed
- Each service pod asks for 0.25 core instead of 0.05 and can use a full core instead of half.
- The databases accept 300 connections instead of 100, enough for the maximum number of pods.

### Measured
With 3.0.3, during a two-minute spike of 40 new people per second:
- Compared with 2 fixed pods, 14% more successful requests (304 per second instead of 268), and 2.9% of requests fail
  instead of 3.8%. The answers are not faster: 95% arrive within 5.4 seconds, instead of 5.2.
- The new pods arrive about 95 seconds after the start of the spike, too late to absorb it. 4 fixed pods answer everyone.

## 2.5.0 (2026-12-29)

Security: HTTPS, encrypted traffic, and only the connections the application needs.

### Added
- HTTPS on Kubernetes through an Istio gateway. HTTP is redirected.
- mTLS between all the pods: traffic is encrypted and each side proves its identity.
- Each connection is checked twice, by a network policy and by an Istio authorization rule. All the others
  are refused.
- One service account per component, without any right on Kubernetes, and two limited roles: `viewer` and
  `deployer`.
- `scripts/setup_cluster.py` prepares a cluster: Istio, random passwords, HTTPS certificate.
- `scripts/security_test.py` tries every allowed and refused connection on the running cluster.
- Trivy scans the Kubernetes files and the images on every pull request.

### Changed
- **Breaking:** run `scripts/setup_cluster.py` before `kubectl apply -k k8s`. The data is kept. See the README
  to come from 2.4.
- The application is on https://localhost. Istio replaces `ingress-nginx`, which is no longer maintained.
- Redis needs a password on Kubernetes.
- Containers run without root or privileges, with a read-only disk.

### Fixed
- Known security flaws in FastAPI's `starlette`, `protobuf` and nginx, by updating them.

### Removed
- The development passwords from the Kubernetes files.

## 2.4.0 (2026-12-29)

Reliability: no lost events, and clear errors.

### Added
- Deleting a user or vehicle cancels their reservations and frees the spots. Deleting a user, a vehicle or a
  parking notifies the people concerned.
- A reservation can be repeated safely: with an `Idempotency-Key` header, the same request returns the first
  result.
- `GET /ready` on each service checks its database. Kubernetes stops sending requests to a pod that is not
  ready.
- Interface: delete your profile, delete a vehicle that has a reservation, a "Réessayer" button after a
  temporary failure, and a banner when the data on screen may be out of date.
- `scripts/failure_test.py` kills each component in turn and checks that no event is lost.
- GitHub Actions runs the tests, checks the Kubernetes files and builds the images.

### Changed
- Events go through Redis Streams instead of Pub/Sub. They are saved with the change they announce, kept on
  disk by Redis, and deleted only once processed.
- `notification-service` runs 2 pods. An event received twice is saved once.
- Reads, reservations and the gRPC call are retried after a temporary failure. Errors 4xx never are.
- Every request in the interface has a time limit. Errors say what failed, why and what to do.
- **Breaking:** `user-service` needs Redis (`REDIS_URL`).
- The Kubernetes files no longer name a Docker Hub account.

### Fixed
- The profile page and the reservation form no longer load forever when a service is down.
- `/health` still answers when a service is very busy, so Kubernetes does not restart it.

## 2.3.0 (2026-12-28)

Full deployment on Kubernetes.

### Added
- One PostgreSQL database per service in the cluster, each with its own volume (StatefulSet).
- The React frontend and gRPC now run in the cluster. The Ingress follows the same `/api` routes as
  the Docker Compose gateway.
- Two pods each for `frontend`, `user-service` and `parking-service`.
- A dedicated namespace, and deployment with a single command: `kubectl apply -k k8s`.

### Fixed
- Several pods can now start at the same time on an empty database.
- An unknown `/api` route returns a JSON 404 error instead of the web page.

## 2.2.0 (2026-12-28)

Web interface.

### Added
- Mobile-friendly React app: find a parking, see its spots on a map, reserve one, manage vehicles and
  reservations, and read notifications.
- Parkings can be added, edited and deleted from the interface.

### Changed
- **Breaking:** through the gateway, the REST API is now under `/api` (`/parkings` becomes
  `/api/parkings`). The services' direct ports are unchanged.
- When a service is down, the gateway returns an error after about 2 seconds.

## 2.1.0 (2026-12-28)

One database per service.

### Added
- A PostgreSQL database for each service, on a private network: data survives restarts, and a service
  cannot read another service's database.
- A 503 error when a service's database is unavailable.

### Changed
- Database locks prevent the same spot from being reserved twice, even with several instances of the
  service.
- Notifications are no longer limited to the last 1000.

## 2.0.0 (2026-12-28)

New service structure, gRPC and Docker Compose.

### Added
- Docker Compose for development, with an nginx gateway and hot reload.
- gRPC communication between `parking-service` and `user-service`.
- New routes: `PATCH /users/{id}`, `GET /vehicles/{id}`, `PATCH /parkings/{id}`, `GET /spots/{id}`,
  `GET /reservations/{id}`, `GET /parkings/{id}/reservations` and `GET /notifications/{id}`.
- Pagination (`limit`, `offset`) on lists, and an event filter on notifications.

### Changed
- Each service is organised into folders under `src/` (routes, business logic, clients).
- **Breaking:** the entry point moves from `app.main:app` to `src.main:app`.
- **Breaking:** `USER_SERVICE_URL` is replaced by `USER_SERVICE_GRPC_ADDR` (`host:port`).

### Fixed
- `PATCH /spots/{id}` returns 409 instead of freeing a reserved spot, which allowed it to be reserved
  twice.
- Two simultaneous requests can no longer create the same email or licence plate.

## 1.3.0 (2026-12-24)

Events and notifications.

### Added
- `notification-service`, which creates a notification for each reservation or cancellation.
- `reservation.created` and `reservation.cancelled` events, published on Redis.

## 1.2.0 (2026-12-24)

Git tag: `v1.2-rest`.

### Added
- Reservations: create, list and cancel.
- REST call from `parking-service` to `user-service` to check the user and their vehicle.

## 1.1.0 (2026-12-24)

Git tag: `v1.1-k8s`.

### Added
- `parking-service`: parkings, car and motorcycle spots, availability.
- `user-service`: users and vehicles.
- One Docker image per service.
- Kubernetes deployment with an Ingress as the single entry point.
