# Database schemas

Part of the [architecture documentation](ARCHITECTURE.md).

Each service creates its missing tables at startup from its `src/models.py`. The SQL below is the
equivalent of those models. A new column in an existing table must be added by hand: see the list of `ALTER TABLE` in
each `src/db.py`.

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
        varchar code UK "ticket"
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

## user-db (database `users`)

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

## parking-db (database `parkings`)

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
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('car', 'motorcycle')),
    -- ticket: 12 random characters
    code         VARCHAR(12) NOT NULL UNIQUE DEFAULT upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))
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

## notification-db (database `notifications`)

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
