# ParkingManager: architecture

ParkingManager lets a user create an account, register vehicles (cars or motorcycles), find a parking, reserve a
spot, cancel the reservation, and read a notification about each of those two events.

1. [The services](#1-the-services)
2. [How the services talk to each other](#2-how-the-services-talk-to-each-other)
3. [Operation by operation](#3-operation-by-operation)
4. [Known limits](#4-known-limits)

The details are in separate files:

| File | Content |
|---|---|
| [API.md](API.md) | Every route: who can call it, what it returns |
| [DATABASE.md](DATABASE.md) | The tables of the three databases |
| [NOTIFICATIONS.md](NOTIFICATIONS.md) | How `notification-service` works, step by step |
| [RELIABILITY.md](RELIABILITY.md) | What happens when something is down, time limits and retries |
| [SECURITY.md](SECURITY.md) | Login, encryption, allowed connections |

## 1. The services

There are **3 microservices** (Python 3.12, FastAPI). Each has its own PostgreSQL database. The other
containers support them, which makes 10 containers in Docker Compose. An eleventh, `jwt-keys`, creates the login
keys at the first start and stops.

| Microservice | Responsible for | Port | Database |
|---|---|---|---|
| `user-service` | Accounts, login, and vehicles | 8001 (REST), 50051 (gRPC) | `user-db` |
| `parking-service` | Parkings, spots, reservations | 8000 | `parking-db` |
| `notification-service` | Notifications about reservations | 8002 | `notification-db` |

| Supporting container | Role | Port on your machine |
|---|---|---|
| `gateway` (nginx) | Single entry point: sends each request to the right service | 8080 |
| `frontend` (React) | Web interface | through the gateway |
| `redis` | Carries the events between the services (Streams, kept on disk) | 6379 |
| `redis-cache` | In memory only: keeps recent reads of `parking-service`, and the counters that stop bots | none |
| `user-db`, `parking-db`, `notification-db` | One PostgreSQL database per service | 5433, 5434, 5435 |

```mermaid
flowchart LR
    B[Browser] -->|"HTTP :8080"| G[gateway]
    G -->|"/"| F[frontend]
    G -->|"/api/auth, /api/users, /api/vehicles"| U[user-service]
    G -->|"/api/parkings, /api/spots, /api/reservations"| P[parking-service]
    G -->|"/api/notifications"| N[notification-service]
    P -->|"gRPC ListVehicles"| U
    P -->|"reservation-events"| R[(redis)]
    U -->|"user-events"| R
    R -->|"reservation-events"| N
    R -->|"user-events"| P
    U --> UD[(user-db)]
    P --> PD[(parking-db)]
    P -->|"reads, counters"| C[(redis-cache)]
    U -->|"counters"| C
    N --> ND[(notification-db)]
```

On Kubernetes, an Istio gateway replaces the nginx gateway, in HTTPS, with the same `/api` rules. The three
services and the frontend run 2 pods each. See [Security](SECURITY.md).

When traffic rises, Kubernetes adds pods: up to 6 for `parking-service` and 4 for each of the other two services.
It does so when they use more than 70% of the processor time they asked for, a quarter of a core, and removes them
gradually once the traffic has been low for 2 minutes. The databases stay at one pod each.

### The read cache

When many people look at the same parkings, `parking-service` answers from `redis-cache` instead of asking its
database again. It covers the list of parkings, their details, their free spots and their map, for 5 seconds at most.

- **It does not serve outdated values.** Each value is stored with the version of its parking, and every change
  (reservation, cancellation, edit) creates a new version. A value read just before a change but stored just
  after it has the old version, so it is ignored.
- **Reservations never use it.** They always check the database, inside a transaction.
- **It is optional.** If it stops, everything is read from the database. If a change happens while it is
  unreachable from one pod only, another pod can show the previous value for up to 5 seconds.

### Protection against bots

Nobody can take all the spots of an event with a script, or create accounts in bulk. The services count requests per
address and per account in `redis-cache`, each account can hold 5 reservations at most, and the browser must solve a short
calculation before creating an account. See [Security](SECURITY.md#bots).

### The installable app (PWA)

The interface can be added to the home screen of a phone or computer and then opens like an application. A
small script in the browser, the service worker ([`sw.js`](../frontend/src/sw.js)), keeps the files of the
interface, so it opens even without a network. It never keeps an answer of the API.

The last known reservations and parkings are kept separately in the browser: in an underground car park without
a network, you can still find your spot number, with a banner saying that the data may be outdated. They are
erased when you log out.

Browsers only allow this over HTTPS with a certificate they trust, or on `localhost`. The README explains how to
prepare a phone.

## 2. How the services talk to each other

| From | To | Technology | Waits for an answer? | Used for |
|---|---|---|---|---|
| Browser | All 3 services, through the gateway | REST (JSON) | Yes | Everything the user does |
| `parking-service` | `user-service` | gRPC | Yes, 3 seconds at most | Checking the user and vehicle before reserving |
| `parking-service` | `notification-service` | Redis Streams | No | Announcing a reservation or cancellation |
| `user-service` | `parking-service` | Redis Streams | No | Announcing a deleted user or vehicle |

These are the only links between services. No service reads another service's database.

**Why two technologies?** To reserve, `parking-service` needs an answer: does this vehicle belong to
this user, and is it a car or a motorcycle? It cannot continue without it, so it makes a direct call
(gRPC). A notification is only a consequence of the reservation. Nobody needs to wait for it, so
`parking-service` announces the event and moves on (Redis).

### The gRPC contract

Defined in [`proto/user.proto`](../proto/user.proto). There is one method:

```
UserService.ListVehicles(user_id) -> list of { id, user_id, plate, vehicle_type }
```

It returns `NOT_FOUND` if the user does not exist. `parking-service` turns gRPC errors into HTTP ones:

| gRPC result | HTTP response to the browser |
|---|---|
| `NOT_FOUND` | 404 |
| `UNAVAILABLE`, `DEADLINE_EXCEEDED`, `CANCELLED` | 503 |
| Any other error | 502 |

### The Redis events

| Stream | Event | Published when | Read by |
|---|---|---|---|
| `reservation-events` | `reservation.created` | A reservation has been saved | `notification-service` |
| `reservation-events` | `reservation.cancelled` | A reservation has been cancelled, by its user or because of a deletion | `notification-service` |
| `user-events` | `user.deleted`, `vehicle.deleted` | A user or vehicle has been deleted | `parking-service` |

Each message has one field, `payload`, which contains JSON:

```json
{
  "event_id": "0b0e5a52-7a0b-4f0e-9d7e-0f3f0f6f2f11",
  "event": "reservation.cancelled",
  "timestamp": "2026-12-24T10:00:00+00:00",
  "reservation_id": 1,
  "parking_id": 1,
  "parking_name": "Centre",
  "spot_id": 2,
  "spot_number": 2,
  "user_id": 1,
  "vehicle_id": 1,
  "plate": "AB-123-CD",
  "vehicle_type": "car",
  "reason": "vehicle_deleted"
}
```

`reason` is only present when a deletion caused the cancellation: `user_deleted`, `vehicle_deleted` or
`parking_deleted`. The event contains everything needed to write the notification, so
`notification-service` does not have to ask another service for the parking name or the plate.

### Why no event is lost

An event is saved in the database together with the change it announces, then kept by Redis until the receiving
service has processed it. It can arrive twice, never zero times. See
[Reliability](RELIABILITY.md#why-no-event-is-lost).

## 3. Operation by operation

| Operation | Services involved | gRPC | Redis event |
|---|---|---|---|
| Sign up, log in, log out | user | No | None |
| **Reserve a spot** | parking, user, notification | Yes | `reservation.created` |
| **Cancel a reservation** | parking, notification | No | `reservation.cancelled` |
| **Delete a user or vehicle** | user, parking, notification | No | `user.deleted` or `vehicle.deleted`, then one `reservation.cancelled` per reservation |
| **Delete a parking** | parking, notification | No | One `reservation.cancelled` per reservation |
| Create and edit users and vehicles | user | No | None |
| Create and edit parkings and spots, see availability | parking | No | None |
| List reservations | parking | No | None |
| Read notifications | notification | No | None |

### Reserve a spot

`POST /api/parkings/{parking_id}/reservations` with `{"vehicle_id": 1}`

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as parking-service
    participant U as user-service
    participant D as parking-db
    participant R as redis
    participant N as notification-service
    B->>P: POST /parkings/1/reservations + login token
    P->>P: Is the token valid? Who is it?
    P->>D: Does the parking exist?
    P->>U: gRPC ListVehicles(user_id)
    U-->>P: The user's vehicles
    P->>D: Lock a free spot, save the reservation and its event
    P-->>B: 201 with the reservation
    P->>R: Send reservation.created
    R->>N: Deliver the event
    N->>N: Save the notification in notification-db
    N->>R: Confirm the event
```

1. `parking-service` checks the login token (otherwise 401) and reads the user's id from it, then checks that the
   parking exists (otherwise 404).
2. It gets the user's vehicles over gRPC. If `vehicle_id` is not among them, it returns 404.
3. In one database transaction, it checks that the vehicle has no reservation yet, takes the free spot
   with the lowest number for that vehicle type, marks it `reserved`, and saves the reservation and its
   event. If there is no free spot, or the vehicle already has a reservation, it returns 409.
4. A background thread sends `reservation.created` to Redis, usually within a few milliseconds.

Two people cannot get the same spot: the query uses `FOR UPDATE SKIP LOCKED`, so a second request
skips a spot that another request is already taking.

**Repeating a request safely.** If the answer is lost on the way, the browser cannot know whether the
reservation was made. It therefore sends an `Idempotency-Key` header, a random value for each request. The
key is saved with the reservation: the same request sent again with the same key returns the first result
instead of an error. Keys are kept for at least a day, then deleted when the service starts.

### Show and check a ticket

Each reservation has a code: 12 random characters, impossible to guess, unlike the reservation number. The interface shows
it as a QR code, with the characters below in case it cannot be scanned.

- **It works offline.** The browser draws the QR code itself, from the reservations kept on the device. An underground car
  park often has no network.
- **The QR code is a link** to `/billet/{code}`. At the entrance, an administrator scans it with the camera of a phone, and
  `GET /api/reservations/code/{code}` says whether it is valid, for which spot and which plate. Anyone else who scans it
  learns nothing.
- **A cancelled ticket stops working at once**: the reservation no longer exists, so neither does its code.
- The code is not in the events, since no other service needs it.

There is no real gate: the check page plays that part.

### Cancel a reservation

`DELETE /api/reservations/{reservation_id}`

1. In one transaction, `parking-service` sets the spot back to `free`, deletes the reservation and saves the
   `reservation.cancelled` event.
2. `notification-service` receives the event and saves a notification.

`user-service` is not involved: the plate was copied into the reservation when it was made.

### Delete a user or a vehicle

`DELETE /api/users/{user_id}` or `DELETE /api/vehicles/{vehicle_id}`

1. `user-service` deletes the row and saves `user.deleted` or `vehicle.deleted` in the same transaction.
2. `parking-service` receives the event and cancels the reservations concerned. Each cancellation frees the
   spot and creates its own `reservation.cancelled` event.
3. `notification-service` saves one notification per cancelled reservation.

The deletion is therefore immediate, and the cancellation follows, usually in less than a second. If
`parking-service` is down, the reservations are cancelled when it comes back.

## 4. Known limits

- **A reservation made at the very moment its user is deleted can survive.** If the deletion happens between the
  gRPC check and the end of the reservation, a few milliseconds, the event can be processed too early.
- **An event is announced after a short delay.** Just after deleting a vehicle, its reservation can still be
  visible for a moment.
- **A forgotten password cannot be reset, nor changed**, because the application sends no email and does not check
  addresses.
- **Logging out does not cancel the current access token.** A copy of it would work until it expires, 15 minutes at
  most. The same goes for a removed administrator right. This is the price of not asking `user-service` each time.
- **A patient bot can still get in.** The calculation at sign-up makes accounts expensive, it does not prove that a human is
  there. Someone with many IP addresses gets one allowance per address. Reads are not limited.
- **Someone can block another person's login** for 15 minutes by typing 10 wrong passwords. People already logged in
  are not affected.
- **Profiles made before version 3 have no password**, so nobody can log in to them. Create a new account with
  another email.
- **On a local cluster, the HTTPS certificate is self-signed**, so browsers show a warning. Online, Let's Encrypt provides a
  real one.
- **Online, everything is in one zone** of Google Cloud, with one pod per database. If that zone fails, the site stops.
- **Secrets are not encrypted inside the cluster's own storage.** RBAC prevents reading them, but an
  administrator of the machine can.
- **The three services share one Redis password**, and outgoing connections to the internet are not filtered.
