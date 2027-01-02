# Reliability

Part of the [architecture documentation](ARCHITECTURE.md).

1. [When something is down](#when-something-is-down)
2. [Why no event is lost](#why-no-event-is-lost)
3. [Errors, time limits and retries](#errors-time-limits-and-retries)

## When something is down

| Stopped | Effect |
|---|---|
| `user-service` | Nobody can log in, and new reservations fail with 503. People already logged in stay so until their token expires, 15 minutes at most: they can cancel, and see parkings and notifications. |
| `notification-service` | Everything else works. The notifications are created when it comes back. |
| `redis` | Everything works. The notifications and the cancellations caused by a deletion wait for its return. |
| `redis-cache` | Everything works, except the [limits against bots](SECURITY.md#bots) and on wrong passwords. Reads are answered by the database. |
| `parking-service` | Parkings and reservations are unavailable. Users, vehicles and past notifications still work. |
| `user-db` | Accounts, login and vehicles return 503, and so do new reservations. |
| `parking-db` | Parkings, spots and reservations return 503. The cache can still answer some reads for 5 seconds. |
| `notification-db` | Notifications return 503. New ones are created when it comes back. |

[`scripts/failure_test.py`](../scripts/failure_test.py) checks this table: it kills each component in turn while
reservations are made, then verifies that every expected event was received exactly once.

## Why no event is lost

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

## Errors, time limits and retries

**Rule:** a request is only repeated automatically when repeating it is safe. That means reads, the gRPC
call, and reservations thanks to their key. Errors 4xx are never retried, since the answer would be the same.

| Where | Time limit | Automatic retry |
|---|---|---|
| Browser → gateway | Reads 5 seconds, writes 10 seconds | Reads and reservations: twice, after 0.5 then 1 second. Other writes: no, a "Réessayer" button instead |
| Gateway → service | 2 seconds to connect | Docker Compose: no. Kubernetes: twice, only if the request never reached the service |
| `parking-service` → `user-service` (gRPC) | 3 seconds for all the attempts | Up to 4 attempts, from 0.2 to 1 second apart |
| `parking-service` → `redis-cache` | 0.3 second | No: it reads the database, and leaves the cache alone for 5 seconds |
| Services → `redis-cache` (counters) | 0.5 second | No: the request passes without being counted |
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
