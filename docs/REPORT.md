# ParkingManager: mini report

**Distributed programming project, Master MLSD, January 2027**
Achraf Aouam. The first version was written with Omar Lamdouar (see [Who did what](#who-did-what)).
Code: <https://github.com/OLamdouar/ParkingManager>

> Draft. Still to add: load test results, and my Google labs screenshots.

## 1. What the application does

ParkingManager lets a driver register vehicles (cars or motorcycles), find a parking, reserve a spot
of the right type, cancel the reservation, and read a notification for each of those events.

| Parkings with their free spots | A parking and its map |
|---|---|
| ![List of parkings](images/parkings.png) | ![Map of a parking](images/parking-detail.png) |

| Reservations | Notifications |
|---|---|
| ![Reservations](images/reservations.png) | ![Notifications](images/notifications.png) |

The same interface works on a phone:

<img src="images/mobile.png" alt="Mobile view" width="260">

## 2. Architecture

Three microservices in Python (FastAPI), each with its own PostgreSQL database, and a React interface
behind a single gateway.

```mermaid
flowchart LR
    B[Browser] -->|HTTP| G[Gateway]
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
    N --> ND[(notification-db)]
```

| Service | Responsible for |
|---|---|
| `user-service` | Users and their vehicles |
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

The full description (routes, tables, events, failures) is in [ARCHITECTURE.md](ARCHITECTURE.md).

## 3. Steps of the brief

| Step | Where to find it |
|---|---|
| One service, Dockerfile, Kubernetes deployment and service | each service's `Dockerfile`, `k8s/` |
| Gateway | `k8s/ingress.yaml` on Kubernetes, `gateway/nginx.conf` in development |
| Second service, called over RPC | gRPC contract in `proto/user.proto` |
| Third service, connected by events | `notification-service`, events through Redis |
| Database | one PostgreSQL per service, each on its own persistent volume |
| Front end | `frontend/`, React and TypeScript |

## 4. Kubernetes

`kubectl apply -k k8s` deploys everything in its own namespace.

- The stateless services run 2 pods each and are updated one pod at a time.
- Each database is a StatefulSet with a persistent volume.
- Probes restart a blocked pod and keep traffic away from a pod that is not ready.

## 5. Tests and continuous integration

The Python tests run against a real PostgreSQL. They cover the routes, the gRPC errors, the events and the
simultaneous reservations. GitHub Actions runs them on every pull request, with the frontend tests, a check
of the Kubernetes files and the build of the images.

## 6. How to run it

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
