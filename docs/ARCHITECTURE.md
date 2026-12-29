# ParkingManager: architecture and API

ParkingManager lets a user register vehicles (cars or motorcycles), find a parking, reserve a spot,
cancel the reservation, and read a notification about each of those two events.

1. [The services](#1-the-services)
2. [How the services talk to each other](#2-how-the-services-talk-to-each-other)
3. [Operation by operation](#3-operation-by-operation)
4. [notification-service explained](#4-notification-service-explained)
5. [Routes](#5-routes)
6. [Database schemas](#6-database-schemas)
7. [When something is down](#7-when-something-is-down)
8. [Errors, time limits and retries](#8-errors-time-limits-and-retries)
9. [Known limits](#9-known-limits)

## 1. The services

There are **3 microservices** (Python 3.12, FastAPI). Each has its own PostgreSQL database. The other
containers support them, which makes 9 containers in Docker Compose.

| Microservice | Responsible for | Port | Database |
|---|---|---|---|
| `user-service` | Users and their vehicles | 8001 (REST), 50051 (gRPC) | `user-db` |
| `parking-service` | Parkings, spots, reservations | 8000 | `parking-db` |
| `notification-service` | Notifications about reservations | 8002 | `notification-db` |

| Supporting container | Role | Port on your machine |
|---|---|---|
| `gateway` (nginx) | Single entry point: sends each request to the right service | 8080 |
| `frontend` (React) | Web interface | through the gateway |
| `redis` | Carries events from `parking-service` to `notification-service` | 6379 |
| `user-db`, `parking-db`, `notification-db` | One PostgreSQL database per service | 5433, 5434, 5435 |

```mermaid
flowchart LR
    B[Browser] -->|"HTTP :8080"| G[gateway]
    G -->|"/"| F[frontend]
    G -->|"/api/users, /api/vehicles"| U[user-service]
    G -->|"/api/parkings, /api/spots, /api/reservations"| P[parking-service]
    G -->|"/api/notifications"| N[notification-service]
    P -->|"gRPC ListVehicles"| U
    P -->|"publishes events"| R[(redis)]
    R -->|"delivers events"| N
    U --> UD[(user-db)]
    P --> PD[(parking-db)]
    N --> ND[(notification-db)]
```

On Kubernetes, an Ingress replaces the gateway and applies the same `/api` rules.
`user-service`, `parking-service` and `frontend` run 2 pods each; `notification-service` runs only 1
([why](#why-only-one-pod)).

## 2. How the services talk to each other

| From | To | Technology | Waits for an answer? | Used for |
|---|---|---|---|---|
| Browser | All 3 services, through the gateway | REST (JSON) | Yes | Everything the user does |
| `parking-service` | `user-service` | gRPC | Yes, 3 seconds at most | Checking the user and vehicle before reserving |
| `parking-service` | `notification-service` | Redis Pub/Sub | No | Announcing a reservation or cancellation |

These are the only two links between services. `user-service` never calls another service, and
`notification-service` never calls one either. No service reads another service's database.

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

| Channel | Published when |
|---|---|
| `reservation.created` | A reservation has been saved |
| `reservation.cancelled` | A reservation has been cancelled |

Both carry the same fields:

```json
{
  "event": "reservation.created",
  "timestamp": "2026-12-24T10:00:00+00:00",
  "reservation_id": 1,
  "parking_id": 1,
  "parking_name": "Centre",
  "spot_id": 2,
  "spot_number": 2,
  "user_id": 1,
  "vehicle_id": 1,
  "plate": "AB-123-CD",
  "vehicle_type": "car"
}
```

The event contains everything needed to write the notification, so `notification-service` does not
have to ask another service for the parking name or the plate.

## 3. Operation by operation

Only **two operations** involve more than one microservice:

| Operation | Services involved | gRPC | Redis event |
|---|---|---|---|
| **Reserve a spot** | parking, user, notification | Yes | `reservation.created` |
| **Cancel a reservation** | parking, notification | No | `reservation.cancelled` |
| Manage users and vehicles | user | No | None |
| Manage parkings and spots, see availability | parking | No | None |
| List reservations | parking | No | None |
| Read notifications | notification | No | None |

### Reserve a spot

`POST /api/parkings/{parking_id}/reservations` with `{"user_id": 1, "vehicle_id": 1}`

```mermaid
sequenceDiagram
    participant B as Browser
    participant P as parking-service
    participant U as user-service
    participant D as parking-db
    participant R as redis
    participant N as notification-service
    B->>P: POST /parkings/1/reservations
    P->>D: Does the parking exist?
    P->>U: gRPC ListVehicles(user_id)
    U-->>P: The user's vehicles
    P->>D: Lock a free spot, mark it reserved, save the reservation
    P->>R: Publish reservation.created
    P-->>B: 201 with the reservation
    R->>N: Deliver the event
    N->>N: Save the notification in notification-db
```

1. `parking-service` checks that the parking exists (otherwise 404).
2. It gets the user's vehicles over gRPC. If `vehicle_id` is not among them, it returns 404.
3. In one database transaction, it checks that the vehicle has no reservation yet, takes the free spot
   with the lowest number for that vehicle type, marks it `reserved` and saves the reservation. If
   there is no free spot, or the vehicle already has a reservation, it returns 409.
4. After the transaction is saved, it publishes `reservation.created`.

Two people cannot get the same spot: the query uses `FOR UPDATE SKIP LOCKED`, so a second request
skips a spot that another request is already taking.

### Cancel a reservation

`DELETE /api/reservations/{reservation_id}`

1. In one transaction, `parking-service` sets the spot back to `free` and deletes the reservation.
2. It publishes `reservation.cancelled`.
3. `notification-service` saves a notification.

`user-service` is not involved: the plate was copied into the reservation when it was made.

## 4. notification-service explained

**In one sentence:** it listens to Redis, turns each reservation event into a readable sentence, saves
it in its database, and lets the frontend read the list.

It does not send emails, SMS or push messages. A "notification" is a row in a table, shown on the
Notifications page of the application.

### Two parts in one program

| Part | What it does | File |
|---|---|---|
| **Listener** | Runs in a background thread, receives events, **writes** notifications | [`services/listener.py`](../notification-service/src/services/listener.py) |
| **REST API** | Answers the frontend, **reads** notifications | [`routes/notifications.py`](../notification-service/src/routes/notifications.py) |

The two parts share only the database. This is why there is no `POST /notifications` route: the only
way to create a notification is to publish an event on Redis.

### What happens to an event

1. **Startup.** `main.py` creates the table if needed, then starts the listener thread.
2. **Subscription.** The listener subscribes to the pattern `reservation.*`, which matches both channels.
3. **Reception.** When `parking-service` publishes, Redis immediately passes the message to the listener.
   The listener calls `handle_event(channel, message)`.
4. **Transformation.** `handle_event` reads the JSON and `build_message` writes the sentence:
   - created: `Réservation n°1 confirmée : place 2 (car) du parking « Centre » pour le véhicule AB-123-CD.`
   - cancelled: `Réservation n°1 annulée : place 2 (car) du parking « Centre » (véhicule AB-123-CD) est de nouveau libre.`
5. **Storage.** It saves one row in `notifications`, including the complete original event in `data`.
6. **Display.** The frontend calls `GET /api/notifications?user_id=1` every 5 seconds. The service
   never contacts the browser, so a new notification can take about 5 seconds to appear.

The frontend writes its own title from `data` for these two events, so `message` is mainly seen
through the API.

### Read and unread

The service does not know what has been read. The browser remembers the last notification id seen
by each user (`localStorage`), and counts those with a higher id as unread. On another browser or
device, they therefore all appear unread again.

### What Redis Pub/Sub does and does not do

Pub/Sub works like a live radio broadcast: whoever is listening receives the message, and Redis
keeps no copy.

- If `notification-service` is stopped, events published meanwhile are **lost for good**.
- `parking-service` does not know whether anyone received the event.
- If Redis stops, the listener tries to reconnect every 2 seconds.
- If `notification-db` is down when an event arrives, the event is lost and an error is logged.
- A message that is not valid JSON, or has a field of the wrong type, is ignored with a warning.

Redis Streams would keep each message until it is processed. That covers a stopped `notification-service`,
but not a Redis that is down when `parking-service` publishes: the event would also have to be saved in
`parking-db` first, then published from there (outbox pattern).

### Why only one pod

Pub/Sub sends each message to **every** subscriber. With two pods, each would save the event and every
notification would appear twice.

### Try it by hand

With Docker Compose running, publish an event yourself, without making a reservation. In Bash:

```bash
docker compose exec redis redis-cli PUBLISH reservation.created '{"event":"reservation.created","reservation_id":1,"parking_name":"Centre","spot_number":1,"vehicle_type":"car","plate":"AB-123-CD","user_id":1}'
curl http://localhost:8002/notifications
docker compose logs notification-service
```

## 5. Routes

Through the gateway, add `/api` in front: `/parkings` becomes `http://localhost:8080/api/parkings`.
Directly on a service, there is no prefix: `http://localhost:8000/parkings`.

- Every service also has `GET /health` (used by Docker and Kubernetes) and interactive documentation at
  `/docs`. Both are only reachable on the service's own port, not through the gateway.
- Errors have the form `{"detail": "..."}`. Any route can return 422 (invalid data) or 503 (the
  service's database is down), so the tables list only the other errors.
- `limit` (1 to 1000) and `offset` paginate a list. Without `limit`, the whole list is returned.
- There is no authentication.

### user-service (port 8001)

| Method | Route | Description | Success | Errors |
|---|---|---|---|---|
| POST | `/users` | Create a user: `name`, `email` | 201 | 409 email already used |
| GET | `/users` | List users (`limit`, `offset`) | 200 | |
| GET | `/users/{user_id}` | Get a user | 200 | 404 |
| PATCH | `/users/{user_id}` | Change `name` and/or `email` | 200 | 404, 409 email already used |
| DELETE | `/users/{user_id}` | Delete a user and their vehicles | 204 | 404 |
| POST | `/users/{user_id}/vehicles` | Add a vehicle: `plate`, `vehicle_type` | 201 | 404, 409 plate already registered |
| GET | `/users/{user_id}/vehicles` | List a user's vehicles | 200 | 404 |
| GET | `/vehicles/{vehicle_id}` | Get a vehicle | 200 | 404 |
| DELETE | `/vehicles/{vehicle_id}` | Delete a vehicle | 204 | 404 |

`vehicle_type` is `car` or `motorcycle`. Emails are stored in lower case and plates in upper case.

It also exposes the gRPC method `ListVehicles` on port 50051, for other services only.

### parking-service (port 8000)

| Method | Route | Description | Success | Errors |
|---|---|---|---|---|
| POST | `/parkings` | Create a parking and its spots: `name`, `address`, `car_spots`, `motorcycle_spots` | 201 | |
| GET | `/parkings` | List parkings (`limit`, `offset`) | 200 | |
| GET | `/parkings/{parking_id}` | Get a parking | 200 | 404 |
| PATCH | `/parkings/{parking_id}` | Change `name` and/or `address` | 200 | 404 |
| DELETE | `/parkings/{parking_id}` | Delete a parking, its spots and its reservations | 204 | 404 |
| GET | `/parkings/{parking_id}/availability` | Total and free spots per vehicle type | 200 | 404 |
| GET | `/parkings/{parking_id}/spots` | List spots (`vehicle_type`, `status`, `limit`, `offset`) | 200 | 404 |
| GET | `/spots/{spot_id}` | Get a spot | 200 | 404 |
| PATCH | `/spots/{spot_id}` | Change `status`: `free`, `occupied` or `reserved` | 200 | 404, 409 freeing a spot that has a reservation |
| POST | `/parkings/{parking_id}/reservations` | **Reserve a spot**: `user_id`, `vehicle_id` | 201 | 404, 409, 502, 503 |
| GET | `/parkings/{parking_id}/reservations` | List a parking's reservations (`limit`, `offset`) | 200 | 404 |
| GET | `/reservations` | List reservations (`user_id`, `limit`, `offset`) | 200 | |
| GET | `/reservations/{reservation_id}` | Get a reservation | 200 | 404 |
| DELETE | `/reservations/{reservation_id}` | **Cancel a reservation** | 204 | 404 |

The two routes in bold are the ones that publish an event. The number of spots cannot be changed after
a parking is created.

### notification-service (port 8002)

| Method | Route | Description | Success | Errors |
|---|---|---|---|---|
| GET | `/notifications` | List notifications, oldest first (`user_id`, `event`, `limit`, `offset`) | 200 | |
| GET | `/notifications/{notification_id}` | Get a notification | 200 | 404 |

## 6. Database schemas

Each service creates its missing tables at startup from its `src/models.py`. The SQL below is the
equivalent of those models. An existing table is never modified: after changing a model, the
development databases must be erased with `docker compose down -v`.

```mermaid
erDiagram
    users ||--o{ vehicles : "owns"
    parkings ||--o{ spots : "contains"
    parkings ||--o{ reservations : "has"
    spots ||--o| reservations : "is held by"
    users {
        int id PK
        varchar name
        varchar email UK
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
    id    SERIAL PRIMARY KEY,
    name  VARCHAR(100) NOT NULL,
    email VARCHAR(200) NOT NULL UNIQUE
);

CREATE TABLE vehicles (
    id           SERIAL PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    plate        VARCHAR(15) NOT NULL UNIQUE,
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('car', 'motorcycle'))
);
CREATE INDEX ix_vehicles_user_id ON vehicles (user_id);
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
```

- `UNIQUE` on `spot_id` and `vehicle_id` means one reservation per spot and one per vehicle.
- The table only holds current reservations: cancelling one deletes its row.
- New spots start as `free`. The application sets this, not a database default.

### notification-db (database `notifications`)

```sql
CREATE TABLE notifications (
    id        SERIAL PRIMARY KEY,
    event     VARCHAR(100) NOT NULL,
    user_id   INTEGER,        -- id from user-db, no foreign key
    message   TEXT NOT NULL,
    timestamp VARCHAR(50),    -- ISO date of the event, stored as text
    data      JSONB NOT NULL  -- the complete original event
);
CREATE INDEX ix_notifications_event ON notifications (event);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);
```

## 7. When something is down

| Stopped | Effect |
|---|---|
| `user-service` | New reservations fail with 503. Cancelling, parkings and notifications still work. |
| `notification-service` | Reservations work. Their notifications are never created. |
| `redis` | Reservations work, possibly a little slower. Their notifications are never created. |
| `parking-service` | Parkings and reservations are unavailable. Users, vehicles and past notifications still work. |
| `user-db` | Users and vehicles return 503, and so do new reservations. |
| `parking-db` | Parkings, spots and reservations return 503. |
| `notification-db` | Notifications return 503. Events that arrive meanwhile are lost. |

`/health` only shows that the web server responds. It checks neither the database, nor Redis, nor the
listener.

## 8. Errors, time limits and retries

How the application behaves today.

| Where | Time limit | Automatic retry |
|---|---|---|
| Browser → gateway | None set in the frontend | Reads: once, except after a 4xx error. Writes: never |
| Gateway → service | 2 seconds to connect | Docker Compose: no. Kubernetes: the Ingress tries another pod for reads (its default setting) |
| `parking-service` → `user-service` (gRPC) | 3 seconds in total by default | The connection is retried within that time, the call itself is not |
| `parking-service` → Redis | 1 second to connect, 1 second to answer | No: the event is lost and a warning is logged |
| `notification-service` → Redis | 2 seconds to connect | Yes, every 2 seconds |
| Service → its database | 3 seconds to connect | No: the service returns 503 |

In the interface:

- A failed action shows its error in a toast, or inside the form that sent it.
- A page that cannot load its data shows an error, with a button to try again on most pages.
- Some failures are **not** shown, see the known limits below.

## 9. Known limits

**Data**

- **Deleting a user or vehicle does not cancel its reservations.** `parking-service` is not informed, so the
  spots stay reserved. The interface avoids this for vehicles: it does not offer to delete one that has a
  reservation. The API does not check.
- **Deleting a parking notifies nobody.** Its reservations disappear with it, but no
  `reservation.cancelled` event is published.
- **Events can be lost**, as explained in [section 4](#what-redis-pubsub-does-and-does-not-do). The user is
  not told: only the services' logs show it.
- **`notification-service` cannot run more than one pod** ([why](#why-only-one-pod)).

**Interface**

- **Two screens can keep loading forever:** the profile page when `user-service` is down, and the reservation
  form when the user's reservations cannot be loaded.
- **A failed background refresh is not shown** on most pages: the previous data stays on screen.
- **Only one toast is visible at a time:** a new one replaces the previous one.
- **Repeating a reservation gives a misleading error.** If the first request worked but its response was
  lost, the second one returns 409 "Ce véhicule a déjà une réservation". The spot is not reserved twice.

**Security**

- **There is no login.** Anyone can read or cancel any reservation. Choosing a profile in the frontend is
  not a secure login.
- **The cluster is not secured yet:** no HTTPS, RBAC or network policies, and development passwords.
