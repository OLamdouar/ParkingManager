# ParkingManager: mini report

**Distributed programming project, Master MLSD, January 2027**
Achraf Aouam. The first version was written with Omar Lamdouar (see [Who did what](#who-did-what)).
Code: <https://github.com/OLamdouar/ParkingManager>
Images: <https://hub.docker.com/u/achrafstdioh>

> Draft. Still to add: load test results, and my Google labs screenshots.

## 1. What the application does

ParkingManager lets a driver create an account, register vehicles (cars or motorcycles), find a parking, reserve a spot
of the right type, cancel the reservation, and read a notification for each of those events.

| Parkings with their free spots | A parking and its map |
|---|---|
| ![List of parkings](images/parkings.png) | ![Map of a parking](images/parking-detail.png) |

| Reservations | Notifications |
|---|---|
| ![Reservations](images/reservations.png) | ![Notifications](images/notifications.png) |

The same interface works on a phone, where it can be installed like an application (PWA). It opens without a
network and still shows your reserved spot, which is useful in an underground car park:

| On a phone | Creating an account | Without a network |
|---|---|---|
| <img src="images/mobile.png" alt="Mobile view" width="240"> | <img src="images/sign-up.png" alt="Sign-up page" width="240"> | <img src="images/offline.png" alt="Reservations shown without a network" width="240"> |

## 2. Architecture

Three microservices in Python (FastAPI), each with its own PostgreSQL database, and a React interface
behind a single gateway.

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| G[Gateway]
    G --> F[frontend]
    G -->|REST| U[user-service]
    G -->|REST| P[parking-service]
    G -->|REST| N[notification-service]
    P -->|gRPC| U
    P -->|events| R[(Redis)]
    U -->|events| R
    R -->|events| N
    R -->|events| P
    U --> UD[(user-db)]
    P --> PD[(parking-db)]
    P -->|reads| C[(Redis cache)]
    N --> ND[(notification-db)]
```

| Service | Responsible for |
|---|---|
| `user-service` | Accounts, login and vehicles |
| `parking-service` | Parkings, spots and reservations |
| `notification-service` | Notifications created from the events |

**Two ways to communicate, for two needs.** To accept a reservation, `parking-service` must know whether
the vehicle belongs to the user and what type it is. It cannot continue without the answer, so it asks
`user-service` directly over **gRPC**. The notification is only a consequence of the reservation: nobody
has to wait for it, so it travels as an **event** through Redis.

**No event is lost.** The event is saved in the database in the same transaction as the change it announces,
then sent to Redis Streams, which keeps it on disk until the receiving service confirms it. I tested this by
killing each component in turn (services, databases and Redis) while making reservations: every expected
notification arrived exactly once.

**One database per service.** No service reads another service's database. If one database stops, the
other services keep working.

**No spot is reserved twice.** The free spot is selected with `FOR UPDATE SKIP LOCKED`: two simultaneous
requests, even handled by two different pods, always take two different spots. An automated test sends 20
simultaneous requests for 5 spots and checks that exactly 5 succeed.

**Reads can come from a cache.** When everyone looks at the same parkings, `parking-service` answers from a
separate Redis instead of its database. Each change makes the stored values unusable at once, and a
reservation never relies on the cache: it always checks the database.

The full description starts in [ARCHITECTURE.md](ARCHITECTURE.md), which links to the routes, tables, events and failures.

## 3. Steps of the brief

| Step | Where to find it |
|---|---|
| One service, Dockerfile, Kubernetes deployment and service | each service's `Dockerfile`, `k8s/` |
| Gateway | Istio, `k8s/istio/gateway.yaml` on Kubernetes, `gateway/nginx.conf` in development |
| Second service, called over RPC | gRPC contract in `proto/user.proto` |
| Third service, connected by events | `notification-service`, events through Redis |
| Database | one PostgreSQL per service, each on its own persistent volume |
| Front end | `frontend/`, React and TypeScript |
| Security: RBAC, network policies, mTLS | `k8s/base/`, `k8s/istio/`, see [section 5](#5-security) |

## 4. Kubernetes

`kubectl apply -k k8s` deploys everything in its own namespace.

- The stateless services run 2 pods each and are updated one pod at a time.
- They are autoscaled on processor use: `parking-service` from 2 to 6 pods, the two others from 2 to 4.
- Each database is a StatefulSet with a persistent volume.
- Probes restart a blocked pod and keep traffic away from a pod that is not ready.

## 5. Security

### Login

Passwords are stored as Argon2id hashes in the database of `user-service`, never as typed. After a login, the browser
receives a signed token (JWT) that expires after 15 minutes, and a session that renews it for 30 days. Both are in
cookies that JavaScript cannot read.

`user-service` signs the tokens with a private key that only it has. The other services check them with the public
key, without a call: login adds no request between services, and people already logged in are not affected if
`user-service` stops for a few minutes. The user's id always comes from the token, so nobody can reserve, read or
cancel in someone else's name. Only an administrator can add, edit or delete parkings.

### In the cluster

Only the connections the application needs are allowed. For example, `parking-service` can reach its own
database, the two Redis and the gRPC port of `user-service`, and nothing else.

- **HTTPS** at the gateway, with a self-signed certificate because the application runs on my machine.
- **mTLS** between all the pods, through Istio: traffic is encrypted and each side proves its identity.
- **Two independent checks of each connection**: network policies (which pod, which port) and Istio
  authorization rules (which identity).
- **RBAC**: the services have no right on Kubernetes. A `viewer` role can only read, a `deployer` role can only
  update the application, and neither can read the secrets.
- **Random passwords** created in the cluster, never stored in Git.
- **Containers** without root, without privileges and with a read-only disk.

I verified it on the running cluster with a script of 66 checks. Temporary pods imitate `parking-service` with
one protection missing at a time (no authorized label, no encryption, wrong identity): all their connections
are refused, while the real identity reaches exactly its four destinations. Docker Desktop ignores network
policies by default, which I only found by testing them, so the project installs the component that applies them.

## 6. Tests and continuous integration

The Python tests run against a real PostgreSQL. They cover the routes, the login and
everyone's rights, the gRPC errors, the events and the simultaneous reservations. GitHub Actions runs them on every pull request, with the frontend tests, a check
of the Kubernetes files, the build of the images, and a scan of both for known security flaws.

## 7. How to run it

With Docker Compose, then open <http://localhost:8080>:

```bash
docker compose up --build
```

The Kubernetes steps are in the [README](../README.md).

## Who did what

- **Omar Lamdouar** wrote the first version: the initial `parking-service`, `user-service` and
  `notification-service`, the REST call between services, the Redis events, and the first Dockerfiles and
  Kubernetes files (releases 1.1 to 1.3).
- **Achraf Aouam** continued alone from release 2.0: new structure, gRPC, databases, web interface, full
  Kubernetes deployment, and everything after it.
