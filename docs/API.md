# Routes

Part of the [architecture documentation](ARCHITECTURE.md).

Through the gateway, add `/api` in front: `/parkings` becomes `http://localhost:8080/api/parkings`.
Directly on a service, there is no prefix: `http://localhost:8000/parkings`.

- Every service also has interactive documentation at `/docs`, and two checks used by Kubernetes. They are
  only reachable on the service's own port, not through the gateway.
  - `GET /health`: the web server responds. If it fails, the pod is restarted.
  - `GET /ready`: the database responds too. If it fails, the pod receives no requests but keeps running.
- Errors have the form `{"detail": "..."}`. Any route can return 422 (invalid data) or 503 (the
  service's database is down), so the tables list only the other errors.
- A 429 has a `Retry-After` header: the number of seconds to wait.
- `limit` (1 to 1000) and `offset` paginate a list. Without `limit`, the whole list is returned.
- **Who can call a route** is in the "Access" column. Without a valid login: 401. Logged in, but not allowed: 403.
  Someone else's reservation, vehicle or notification gives 404, so that its existence is not revealed. An
  administrator can do everything a user can, on everyone's data. See [Login](SECURITY.md#login).

## user-service (port 8001)

| Method | Route | Description | Access | Success | Errors |
|---|---|---|---|---|---|
| GET | `/auth/challenge` | Get the calculation to do before signing up, see [Bots](SECURITY.md#bots) | Everyone | 200 | |
| POST | `/auth/register` | Create an account (`name`, `email`, `password`, `proof`) and log in | Everyone | 201 | 403 calculation missing or wrong, 409 email already used, 429 too many sign-ups |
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

## parking-service (port 8000)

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
| POST | `/parkings/{parking_id}/reservations` | **Reserve a spot** for myself: `vehicle_id`, optional `Idempotency-Key` header | Logged in | 201 | 404, 409 no free spot, vehicle already parked or 5 current reservations, 429 too many requests, 502, 503 |
| GET | `/parkings/{parking_id}/reservations` | List a parking's reservations (`limit`, `offset`) | Admin | 200 | 404 |
| GET | `/reservations` | List my reservations (`limit`, `offset`; `user_id` for an administrator) | Logged in | 200 | |
| GET | `/reservations/{reservation_id}` | Get a reservation | Owner | 200 | 404 |
| GET | `/reservations/code/{code}` | Check a ticket, as at the entrance of the car park | Admin | 200 | 404 ticket not valid |
| DELETE | `/reservations/{reservation_id}` | **Cancel a reservation** | Owner | 204 | 404 |

The routes in bold publish events. The number of spots cannot be changed after
a parking is created.

## notification-service (port 8002)

| Method | Route | Description | Access | Success | Errors |
|---|---|---|---|---|---|
| GET | `/notifications` | List my notifications, oldest first (`event`, `limit`, `offset`; `user_id` for an administrator) | Logged in | 200 | |
| GET | `/notifications/{notification_id}` | Get a notification | Owner | 200 | 404 |
