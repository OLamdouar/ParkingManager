# notification-service explained

Part of the [architecture documentation](ARCHITECTURE.md).

**In one sentence:** it listens to Redis, turns each reservation event into a readable sentence, saves
it in its database, and lets the frontend read the list.

It does not send emails, SMS or push messages. A "notification" is a row in a table, shown on the
Notifications page of the application.

## Two parts in one program

| Part | What it does | File |
|---|---|---|
| **Listener** | Runs in a background thread, reads the stream, **writes** notifications | [`services/listener.py`](../notification-service/src/services/listener.py) |
| **REST API** | Answers the frontend, **reads** notifications | [`routes/notifications.py`](../notification-service/src/routes/notifications.py) |

The two parts share only the database. This is why there is no `POST /notifications` route: the only
way to create a notification is to publish an event on Redis.

## What happens to an event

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

## Read and unread

The service does not know what has been read. The browser remembers the last notification id seen
by each user (`localStorage`), and counts those with a higher id as unread. On another browser or
device, they therefore all appear unread again.

## Why Streams and not Pub/Sub

The first version used Redis Pub/Sub, which works like a live radio broadcast: whoever is listening receives
the message, and Redis keeps no copy. An event published while `notification-service` was stopped was lost,
and two pods would each have saved every notification. A stream keeps its events, and a consumer group shares
them between the pods.

## Try it by hand

With Docker Compose running, publish an event yourself, without making a reservation. It appears in the logs, and
in the notifications of user 1. In Bash:

```bash
docker compose exec redis redis-cli XADD reservation-events '*' payload '{"event":"reservation.created","reservation_id":1,"parking_name":"Centre","spot_number":1,"vehicle_type":"car","plate":"AB-123-CD","user_id":1}'
docker compose logs notification-service
```
