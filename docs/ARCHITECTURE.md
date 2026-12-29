# ParkingManager: architecture and API

ParkingManager lets a user create an account, register vehicles (cars or motorcycles), find a parking, reserve a
spot, cancel the reservation, and read a notification about each of those two events.

1. [The services](#1-the-services)
2. [How the services talk to each other](#2-how-the-services-talk-to-each-other)
3. [Operation by operation](#3-operation-by-operation)
4. [notification-service explained](#4-notification-service-explained)
5. [Routes](#5-routes)
6. [Database schemas](#6-database-schemas)
7. [When something is down](#7-when-something-is-down)
8. [Errors, time limits and retries](#8-errors-time-limits-and-retries)
9. [Security](#9-security)
10. [Known limits](#10-known-limits)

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
| `redis-cache` | Keeps recent reads of `parking-service`, so that it asks its database less often | none |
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
    P -->|"reads"| C[(redis-cache)]
    N --> ND[(notification-db)]
```

On Kubernetes, an Istio gateway replaces the nginx gateway, in HTTPS, with the same `/api` rules. The three
services and the frontend run 2 pods each. See [Security](#9-security).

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

An event crosses three places. Each one keeps it until the next one has it.

```mermaid
flowchart LR
    T["1. Service database<br/>change + event,<br/>one transaction"] -->|"sent by a background thread"| S["2. Redis stream<br/>written to disk"]
    S -->|"consumer group"| C["3. Receiving service<br/>processed, then confirmed"]
```

1. **Outbox.** The event is saved in the `outbox` table, in the same transaction as the change it announces:
   both are saved, or neither. A background thread then sends it to Redis and deletes it. If Redis is down,
   the thread tries again every 2 seconds.
2. **Stream.** Redis writes each event to disk before accepting it (`appendfsync always`), and keeps it until
   it is confirmed.
3. **Consumer group.** Redis gives each event to one pod of the group. The pod confirms it after processing
   it. If its database is down, it tries again. If the pod dies, another pod takes the event over after 30
   seconds.

The price is that an event can arrive **twice**, for example if a pod dies between processing and
confirming. Receivers must accept this: `notification-service` ignores an `event_id` that it has already
saved, and `parking-service` finds nothing left to cancel.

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

## 4. notification-service explained

**In one sentence:** it listens to Redis, turns each reservation event into a readable sentence, saves
it in its database, and lets the frontend read the list.

It does not send emails, SMS or push messages. A "notification" is a row in a table, shown on the
Notifications page of the application.

### Two parts in one program

| Part | What it does | File |
|---|---|---|
| **Listener** | Runs in a background thread, reads the stream, **writes** notifications | [`services/listener.py`](../notification-service/src/services/listener.py) |
| **REST API** | Answers the frontend, **reads** notifications | [`routes/notifications.py`](../notification-service/src/routes/notifications.py) |

The two parts share only the database. This is why there is no `POST /notifications` route: the only
way to create a notification is to publish an event on Redis.

### What happens to an event

1. **Startup.** `main.py` creates the table if needed, then starts the listener thread. The listener creates
   the consumer group `notification-service` if it does not exist. The group starts at the oldest event.
2. **Reception.** The listener asks Redis for the next events and waits up to a second for them. It first
   handles those it received earlier without confirming them.
3. **Transformation.** `handle_event` reads the JSON and `build_message` writes the sentence:
   - created: `Réservation n°1 confirmée : place 2 (car) du parking « Centre » pour le véhicule AB-123-CD.`
   - cancelled: `Réservation n°1 annulée : place 2 (car) du parking « Centre » (véhicule AB-123-CD) est de nouveau libre.`
   - cancelled by a deletion: `Réservation n°1 annulée, car le véhicule a été supprimé : place 2 …`
4. **Storage.** It saves one row in `notifications`, including the complete original event in `data`. If the
   `event_id` is already there, nothing is saved.
5. **Confirmation.** The listener confirms the event and removes it from the stream.
6. **Display.** The frontend calls `GET /api/notifications` every 5 seconds. The service
   never contacts the browser, so a new notification can take about 5 seconds to appear.

If `notification-db` is down at step 4, the event is not confirmed and the listener tries again every 2
seconds. An event that can never be saved (invalid JSON, a field of the wrong type) is ignored with a
warning, so that it does not block the following ones.

The frontend writes its own title from `data` for these events, so `message` is mainly seen through the API.

### Read and unread

The service does not know what has been read. The browser remembers the last notification id seen
by each user (`localStorage`), and counts those with a higher id as unread. On another browser or
device, they therefore all appear unread again.

### Why Streams and not Pub/Sub

The first version used Redis Pub/Sub, which works like a live radio broadcast: whoever is listening receives
the message, and Redis keeps no copy. An event published while `notification-service` was stopped was lost,
and two pods would each have saved every notification. A stream keeps its events, and a consumer group shares
them between the pods.

### Try it by hand

With Docker Compose running, publish an event yourself, without making a reservation. It appears in the logs, and
in the notifications of user 1. In Bash:

```bash
docker compose exec redis redis-cli XADD reservation-events '*' payload '{"event":"reservation.created","reservation_id":1,"parking_name":"Centre","spot_number":1,"vehicle_type":"car","plate":"AB-123-CD","user_id":1}'
docker compose logs notification-service
```

## 5. Routes

Through the gateway, add `/api` in front: `/parkings` becomes `http://localhost:8080/api/parkings`.
Directly on a service, there is no prefix: `http://localhost:8000/parkings`.

- Every service also has interactive documentation at `/docs`, and two checks used by Kubernetes. They are
  only reachable on the service's own port, not through the gateway.
  - `GET /health`: the web server responds. If it fails, the pod is restarted.
  - `GET /ready`: the database responds too. If it fails, the pod receives no requests but keeps running.
- Errors have the form `{"detail": "..."}`. Any route can return 422 (invalid data) or 503 (the
  service's database is down), so the tables list only the other errors.
- `limit` (1 to 1000) and `offset` paginate a list. Without `limit`, the whole list is returned.
- **Who can call a route** is in the "Access" column. Without a valid login: 401. Logged in, but not allowed: 403.
  Someone else's reservation, vehicle or notification gives 404, so that its existence is not revealed. An
  administrator can do everything a user can, on everyone's data. See [Login](#login).

### user-service (port 8001)

| Method | Route | Description | Access | Success | Errors |
|---|---|---|---|---|---|
| POST | `/auth/register` | Create an account (`name`, `email`, `password`) and log in | Everyone | 201 | 409 email already used |
| POST | `/auth/login` | Log in: `email`, `password` | Everyone | 200 | 401 wrong email or password, 429 too many attempts |
| POST | `/auth/refresh` | Get a new token without the password | Device logged in | 200 | 401 session expired |
| POST | `/auth/logout` | Log out of this device | Everyone | 204 | |
| GET | `/users` | List users (`limit`, `offset`) | Admin | 200 | |
| GET | `/users/me` | Get my account | Logged in | 200 | 404 |
| GET | `/users/{user_id}` | Get a user | Owner | 200 | 404 |
| PATCH | `/users/{user_id}` | Change `name` and/or `email` | Owner | 200 | 404, 409 email already used |
| DELETE | `/users/{user_id}` | **Delete a user** and their vehicles, and cancel their reservations | Owner | 204 | 404, 409 administrator account |
| POST | `/users/{user_id}/vehicles` | Add a vehicle: `plate`, `vehicle_type` | Owner | 201 | 404, 409 plate already registered |
| GET | `/users/{user_id}/vehicles` | List a user's vehicles | Owner | 200 | 404 |
| GET | `/vehicles/{vehicle_id}` | Get a vehicle | Owner | 200 | 404 |
| DELETE | `/vehicles/{vehicle_id}` | **Delete a vehicle** and cancel its reservation | Owner | 204 | 404 |

`vehicle_type` is `car` or `motorcycle`. Emails are stored in lower case and plates in upper case.

It also exposes the gRPC method `ListVehicles` on port 50051, for other services only.

### parking-service (port 8000)

| Method | Route | Description | Access | Success | Errors |
|---|---|---|---|---|---|
| POST | `/parkings` | Create a parking and its spots: `name`, `address`, `car_spots`, `motorcycle_spots` | Admin | 201 | |
| GET | `/parkings` | List parkings (`limit`, `offset`) | Everyone | 200 | |
| GET | `/parkings/{parking_id}` | Get a parking | Everyone | 200 | 404 |
| PATCH | `/parkings/{parking_id}` | Change `name` and/or `address` | Admin | 200 | 404 |
| DELETE | `/parkings/{parking_id}` | **Delete a parking**, its spots and its reservations | Admin | 204 | 404 |
| GET | `/parkings/{parking_id}/availability` | Total and free spots per vehicle type | Everyone | 200 | 404 |
| GET | `/parkings/{parking_id}/spots` | List spots (`vehicle_type`, `status`, `limit`, `offset`) | Everyone | 200 | 404 |
| GET | `/spots/{spot_id}` | Get a spot | Everyone | 200 | 404 |
| PATCH | `/spots/{spot_id}` | Change `status`: `free`, `occupied` or `reserved` | Admin | 200 | 404, 409 freeing a spot that has a reservation |
| POST | `/parkings/{parking_id}/reservations` | **Reserve a spot** for myself: `vehicle_id`, optional `Idempotency-Key` header | Logged in | 201 | 404, 409, 502, 503 |
| GET | `/parkings/{parking_id}/reservations` | List a parking's reservations (`limit`, `offset`) | Admin | 200 | 404 |
| GET | `/reservations` | List my reservations (`limit`, `offset`; `user_id` for an administrator) | Logged in | 200 | |
| GET | `/reservations/{reservation_id}` | Get a reservation | Owner | 200 | 404 |
| DELETE | `/reservations/{reservation_id}` | **Cancel a reservation** | Owner | 204 | 404 |

The routes in bold publish events. The number of spots cannot be changed after
a parking is created.

### notification-service (port 8002)

| Method | Route | Description | Access | Success | Errors |
|---|---|---|---|---|---|
| GET | `/notifications` | List my notifications, oldest first (`event`, `limit`, `offset`; `user_id` for an administrator) | Logged in | 200 | |
| GET | `/notifications/{notification_id}` | Get a notification | Owner | 200 | 404 |

## 6. Database schemas

Each service creates its missing tables at startup from its `src/models.py`. The SQL below is the
equivalent of those models. A new column in an existing table must be added by hand: see `UPGRADES` in the
`src/db.py` of `user-service` and `notification-service`.

The diagram leaves out two technical tables: `outbox` and `reservation_requests`.

```mermaid
erDiagram
    users ||--o{ vehicles : "owns"
    users ||--o{ sessions : "is logged in on"
    parkings ||--o{ spots : "contains"
    parkings ||--o{ reservations : "has"
    spots ||--o| reservations : "is held by"
    users {
        int id PK
        varchar name
        varchar email UK
        varchar password_hash
        boolean is_admin
    }
    sessions {
        int id PK
        int user_id FK
        varchar token_hash UK
        timestamptz expires_at
    }
    vehicles {
        int id PK
        int user_id FK
        varchar plate UK
        varchar vehicle_type
    }
    parkings {
        int id PK
        varchar name
        varchar address
        int car_spots
        int motorcycle_spots
    }
    spots {
        int id PK
        int parking_id FK
        int number
        varchar vehicle_type
        varchar status
    }
    reservations {
        int id PK
        int parking_id FK
        int spot_id FK, UK
        int spot_number
        int user_id "in user-db"
        int vehicle_id UK "in user-db"
        varchar plate
        varchar vehicle_type
    }
    notifications {
        int id PK
        uuid event_id UK
        varchar event
        int user_id "in user-db"
        text message
        varchar timestamp
        jsonb data
    }
```

The diagram puts all three databases together. The lines are real foreign keys, and they only exist
inside one database.

### user-db (database `users`)

```sql
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    name          VARCHAR(100) NOT NULL,
    email         VARCHAR(200) NOT NULL UNIQUE,
    password_hash VARCHAR(200),           -- Argon2id; empty for the profiles made before version 3
    is_admin      BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE sessions (                   -- one row per device logged in
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash VARCHAR(64) NOT NULL UNIQUE, -- SHA-256 of the session token
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE TABLE vehicles (
    id           SERIAL PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    plate        VARCHAR(15) NOT NULL UNIQUE,
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('car', 'motorcycle'))
);
CREATE INDEX ix_vehicles_user_id ON vehicles (user_id);

CREATE TABLE outbox (      -- events not yet sent to Redis
    id      SERIAL PRIMARY KEY,
    payload JSONB NOT NULL
);
```

### parking-db (database `parkings`)

```sql
CREATE TABLE parkings (
    id               SERIAL PRIMARY KEY,
    name             VARCHAR(100) NOT NULL,
    address          VARCHAR(200) NOT NULL,
    car_spots        INTEGER NOT NULL,
    motorcycle_spots INTEGER NOT NULL
);

CREATE TABLE spots (
    id           SERIAL PRIMARY KEY,
    parking_id   INTEGER NOT NULL REFERENCES parkings (id) ON DELETE CASCADE,
    number       INTEGER NOT NULL,
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('car', 'motorcycle')),
    status       VARCHAR(8) NOT NULL CHECK (status IN ('free', 'occupied', 'reserved')),
    UNIQUE (parking_id, number)
);

CREATE TABLE reservations (
    id           SERIAL PRIMARY KEY,
    parking_id   INTEGER NOT NULL REFERENCES parkings (id) ON DELETE CASCADE,
    spot_id      INTEGER NOT NULL UNIQUE REFERENCES spots (id) ON DELETE CASCADE,
    spot_number  INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,         -- id from user-db, no foreign key
    vehicle_id   INTEGER NOT NULL UNIQUE,  -- id from user-db, no foreign key
    plate        VARCHAR(15) NOT NULL,     -- copied from user-service
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('car', 'motorcycle'))
);
CREATE INDEX ix_reservations_parking_id ON reservations (parking_id);
CREATE INDEX ix_reservations_user_id ON reservations (user_id);

CREATE TABLE reservation_requests (  -- requests already processed
    key         VARCHAR(100) PRIMARY KEY,
    reservation JSONB NOT NULL,      -- the answer that was given
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_reservation_requests_created_at ON reservation_requests (created_at);

CREATE TABLE outbox (                -- events not yet sent to Redis
    id      SERIAL PRIMARY KEY,
    payload JSONB NOT NULL
);
```

- `UNIQUE` on `spot_id` and `vehicle_id` means one reservation per spot and one per vehicle.
- The table only holds current reservations: cancelling one deletes its row.
- New spots start as `free`. The application sets this, not a database default.

### notification-db (database `notifications`)

```sql
CREATE TABLE notifications (
    id        SERIAL PRIMARY KEY,
    event_id  UUID,           -- a duplicate event is ignored
    event     VARCHAR(100) NOT NULL,
    user_id   INTEGER,        -- id from user-db, no foreign key
    message   TEXT NOT NULL,
    timestamp VARCHAR(50),    -- ISO date of the event, stored as text
    data      JSONB NOT NULL  -- the complete original event
);
CREATE UNIQUE INDEX uq_notifications_event_id ON notifications (event_id);
CREATE INDEX ix_notifications_event ON notifications (event);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);
```

## 7. When something is down

| Stopped | Effect |
|---|---|
| `user-service` | Nobody can log in, and new reservations fail with 503. People already logged in stay so until their token expires, 15 minutes at most: they can cancel, and see parkings and notifications. |
| `notification-service` | Everything else works. The notifications are created when it comes back. |
| `redis` | Everything works, except the limit on wrong passwords. The notifications and the cancellations caused by a deletion wait for its return. |
| `redis-cache` | Everything works. Reads are answered by the database. |
| `parking-service` | Parkings and reservations are unavailable. Users, vehicles and past notifications still work. |
| `user-db` | Accounts, login and vehicles return 503, and so do new reservations. |
| `parking-db` | Parkings, spots and reservations return 503. The cache can still answer some reads for 5 seconds. |
| `notification-db` | Notifications return 503. New ones are created when it comes back. |

[`scripts/failure_test.py`](../scripts/failure_test.py) checks this table: it kills each component in turn while
reservations are made, then verifies that every expected event was received exactly once.

## 8. Errors, time limits and retries

**Rule:** a request is only repeated automatically when repeating it is safe. That means reads, the gRPC
call, and reservations thanks to their key. Errors 4xx are never retried, since the answer would be the same.

| Where | Time limit | Automatic retry |
|---|---|---|
| Browser → gateway | Reads 5 seconds, writes 10 seconds | Reads and reservations: twice, after 0.5 then 1 second. Other writes: no, a "Réessayer" button instead |
| Gateway → service | 2 seconds to connect | Docker Compose: no. Kubernetes: twice, only if the request never reached the service |
| `parking-service` → `user-service` (gRPC) | 3 seconds for all the attempts | Up to 4 attempts, from 0.2 to 1 second apart |
| `parking-service` → `redis-cache` | 0.3 second | No: it reads the database, and leaves the cache alone for 5 seconds |
| Outbox → Redis | 1 second to connect, 2 seconds to answer | Yes, every 2 seconds, without limit |
| Listener → Redis | 2 seconds to connect | Yes, every 2 seconds, without limit |
| Service → its database | 2 seconds to connect | No: the service returns 503 |

In the interface:

- Every error says what failed, why, and what to do. The message differs for no connection, a time limit
  reached, a service that is down, a conflict and invalid data.
- After a write that reached its time limit, the message asks to check before trying again, because the
  request may have worked.
- A banner shows that a new attempt is in progress, or that the data on screen could not be refreshed.
- Several toasts can be visible at once.
- **An expired login token is renewed in the background**, then the request is sent again. This is safe for every
  request, since a refused one was not executed. If the session itself has ended, the message says that the request
  was not sent, and after logging in you come back to the same page. If the renewal fails because of an outage,
  you stay logged in.

## 9. Security

### Login

```mermaid
sequenceDiagram
    participant B as Browser
    participant U as user-service
    participant P as parking-service
    B->>U: Email and password
    U->>U: Compare with the hash in user-db
    U-->>B: Two cookies: access token (15 min), session (30 days)
    B->>P: Request + access token
    P->>P: Check the signature with the public key
    P-->>B: Answer
    Note over B,U: When the access token expires
    B->>U: Session cookie
    U-->>B: New access token
```

- **Passwords are hashed, not encrypted.** Encryption can be undone with the key. A hash cannot be undone at all:
  at login, the password typed is hashed again and compared. The algorithm, Argon2id, is slow and uses 19 MiB of
  memory on purpose, so that trying millions of passwords is expensive.
- **The access token is a JWT** with the user's id, the administrator right and an expiry date, signed by
  `user-service` with a private key (Ed25519). The other services only have the public key: they can check a token
  without calling `user-service`, but cannot create one.
- **The session token** only gets new access tokens. It is a random value, and `user-db` only stores its hash.
  Logging out deletes it.
- **Both are in cookies** that JavaScript cannot read (`HttpOnly`), that only travel over HTTPS (`Secure`), and that
  other websites cannot send (`SameSite=Strict`). It works the same way on a computer, on a phone and in the
  installed app.
- **The user's id always comes from the token**, never from the request. A reservation therefore cannot be made in
  someone else's name. It has no foreign key to the user, who is in another database: the gRPC call checks that
  the user and the vehicle exist, and the `user.deleted` event cleans up afterwards.
- **After 10 wrong passwords**, an account refuses any login for 15 minutes. The answer is the same whether the email
  exists or not.
- **The administrator account** is created at the first start from a Kubernetes secret. Registering never gives this
  right.

The rest of this section is about Kubernetes. Docker Compose is a development setup, with HTTP and simple passwords.

### Connections

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| G[Istio gateway]
    G -->|mTLS| F[frontend]
    G -->|mTLS| U[user-service]
    G -->|mTLS| P[parking-service]
    G -->|mTLS| N[notification-service]
    P -->|"mTLS, port 50051"| U
    U -->|mTLS| UD[(user-db)]
    P -->|mTLS| PD[(parking-db)]
    P -->|mTLS| C[(redis-cache)]
    N -->|mTLS| ND[(notification-db)]
    U & P & N -->|mTLS| R[(redis)]
```

These arrows are the only connections allowed. Each one is checked twice, by two independent systems:

| Layer | Question it answers | If the answer is no |
|---|---|---|
| NetworkPolicy | Does this pod have the right to reach this port? | The connection never arrives |
| mTLS (Istio) | Is it encrypted, and does the caller have a certificate from this cluster? | Refused |
| AuthorizationPolicy (Istio) | Is this identity, a Kubernetes service account, allowed here? | Refused |
| Password | Does it know the password of this database, or of Redis? | Refused |

So taking over one service does not open the databases of the others.

- **Istio** adds a small proxy to each pod. The application code does not change: the proxies encrypt, check
  the identities and renew the certificates. It uses about 470 MiB of memory in total on this cluster.
- **Docker Desktop ignores network policies.** `k8s/addons/network-policies.yaml` installs the Kubernetes
  project's `kube-network-policies`, which applies them.
- **Secrets**: `scripts/setup_cluster.py` creates a random password for each database, for Redis and for the
  administrator, and the login keys, directly in the cluster. None is in Git. Only `user-service` receives the
  private key.
- **RBAC**: each component has its own service account, without any right on Kubernetes. Two roles exist for
  people and tools: `viewer` reads the state and the logs, `deployer` updates the four deployments. Neither
  can read the secrets.
- **Containers**: no root user, no privileges, read-only disk. Trivy scans the images and the Kubernetes files
  on every pull request.

[`scripts/security_test.py`](../scripts/security_test.py) checks all this on the running cluster. Temporary pods
try every connection, with one protection missing at a time: a stranger, a pod with the right label but no
encryption, and one with encryption but the wrong identity. It also tries to act without a login, with a modified
token, and on someone else's data.

## 10. Known limits

- **A reservation made at the very moment its user is deleted can survive.** If the deletion happens between the
  gRPC check and the end of the reservation, a few milliseconds, the event can be processed too early.
- **An event is announced after a short delay.** Just after deleting a vehicle, its reservation can still be
  visible for a moment.
- **A forgotten password cannot be reset, nor changed**, because the application sends no email and does not check
  addresses.
- **Logging out does not cancel the current access token.** A copy of it would work until it expires, 15 minutes at
  most. The same goes for a removed administrator right. This is the price of not asking `user-service` each time.
- **Someone can block another person's login** for 15 minutes by typing 10 wrong passwords. People already logged in
  are not affected.
- **Profiles made before version 3 have no password**, so nobody can log in to them. Create a new account with
  another email.
- **The HTTPS certificate is self-signed**, so browsers show a warning. A public domain would get a real one.
- **Secrets are not encrypted inside the cluster's own storage.** RBAC prevents reading them, but an
  administrator of the machine can.
- **The three services share one Redis password**, and outgoing connections to the internet are not filtered.
