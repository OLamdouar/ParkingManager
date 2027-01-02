# ParkingManager: mini report

**Distributed programming project, Master MLSD, January 2027**
Achraf Aouam. The first version was written with Omar Lamdouar (see [Who did what](#who-did-what)).
Live site: <https://parkingmanager.duckdns.org>
Code: <https://github.com/OLamdouar/ParkingManager>
Images: <https://hub.docker.com/u/achrafstdioh>

> Draft. Still to add: my Google labs screenshots.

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

### The ticket

Each reservation has a ticket with a QR code, drawn by the browser itself, so it also appears without a network. At the
entrance, an administrator scans it with a phone and sees whether it is valid. A cancelled ticket is refused at once. The
code is random, so nobody can make up a ticket from a reservation number.

| The driver's ticket | Checked at the entrance | After cancelling |
|---|---|---|
| <img src="images/ticket.png" alt="Ticket with its QR code" width="240"> | <img src="images/ticket-valid.png" alt="Valid ticket" width="240"> | <img src="images/ticket-refused.png" alt="Refused ticket" width="240"> |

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
    P -->|reads, counters| C[(Redis, in memory)]
    U -->|counters| C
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
| Cloud deployment (bonus) | Google Kubernetes Engine, `terraform/`, `gke/`, see [section 8](#8-in-the-cloud) |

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

### Against bots

When tickets for a match go on sale, one person with a script must not take all the spots. A server cannot know whether a
human is behind a request, so the aim is to make cheating slow and expensive:

- **Limits counted in Redis**, shared by all the pods: 60 logins per 10 minutes and 20 sign-ups per hour for an address,
  20 reservation requests per 10 minutes for an account.
- **5 current reservations per account** at most, even with simultaneous requests.
- **A proof of work at sign-up**: the browser must find a number that gives a hash starting with 17 zero bits. It takes a
  fraction of a second on a computer, once. A script has to pay it for every account.
- **`robots.txt`** for honest robots. Others ignore it.

I wrote a script that behaves like a bot. Out of 30 simultaneous reservations for 100 free spots, it gets 5. Inventing a
different IP address for each request does not help. The first version failed this test: 68 logins passed instead of 60.
The counters were in the Redis that writes every event to disk, which was too slow during a burst, so they moved to the
in-memory one.

### In the cluster

Only the connections the application needs are allowed. For example, `parking-service` can reach its own
database, the two Redis and the gRPC port of `user-service`, and nothing else.

- **HTTPS** at the gateway. Online, the certificate comes from Let's Encrypt, so browsers trust it. On my machine, it is
  self-signed.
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
policies by default, which I only found by testing them, so the project installs the component that applies them. Google's
cluster applies them by itself.

## 6. Tests and continuous integration

The Python tests run against a real PostgreSQL. They cover the routes, the login and
everyone's rights, the gRPC errors, the events and the simultaneous reservations. GitHub Actions runs them on every pull request, with the frontend tests, a check
of the Kubernetes files, the build of the images, and a scan of both for known security flaws.

## 7. Load tests

I wanted to know what more cores, more pods, autoscaling and the cache each bring. [k6](https://k6.io) simulated the
users, on two situations:

- **An ordinary day**: 4 new people per second for 3 minutes, spread over 46 parkings.
- **A stadium event**: tickets for a match go on sale. Within 10 seconds, arrivals go from 5 to 40 people per second and
  stay there for 2 minutes. They all look for one of the 1,200 spots near the stadium.

People keep arriving at the same rate even when the application slows down, as in real life. All the setups run the same
version of the application, from the same starting data. Only the configuration changes.

### Results

**On an ordinary day, every setup is enough**: no errors, about 40 requests per second, and 95% of the answers in less
than 0.23 seconds. One pod would do.

**The stadium event separates them:**

| | Setup | Successful requests per second | Failed requests | Half the answers within | 95% within | CPU `parking-service` (cores) | CPU `parking-db` (cores) |
|---|---|---|---|---|---|---|---|
| A1 | Docker, 1 core | 96 | 56.6% | 6.2 s | 9.2 s | 1.0 | 0.17 |
| A2 | Docker, 2 cores | 288 | 0.0% | 3.3 s | 5.1 s | 2.0 | 0.31 |
| A3 | Docker, 3 cores | 378 | 0.0% | 1.0 s | 1.9 s | 2.9 | 0.43 |
| B1 | Kubernetes, 1 pod | 137 | 66.7% | 2.4 s | 8.0 s | 1.0 | 0.16 |
| B2 | Kubernetes, 2 pods | 268 | 3.8% | 3.0 s | 5.2 s | 2.0 | 0.29 |
| B4 | Kubernetes, 4 pods | 419 | 0.0% | 0.01 s | 0.07 s | 2.2 | 0.43 |
| C | Autoscaling, 2 to 6 pods | 304 | 2.9% | 2.7 s | 5.4 s | 2.5 | 0.35 |
| D | Autoscaling and cache | 419 | 0.0% | 0.003 s | 0.05 s | 1.1 | 0.14 |

![Successful and failed requests for each setup](images/load-setups.png)

- **More cores and more pods help, up to a point.** One core fails most requests. With two or three, answers
  take seconds. Four pods answer everyone at once, using 2.2 cores out of the 4 they may use.
- **Security has a cost.** On Kubernetes, Istio encrypts and checks the traffic, which takes 0.6 to 1.4 cores during the
  spike. With 2 cores for `parking-service`, Docker answers 288 requests per second and Kubernetes 268.
- **Autoscaling reacts too late for this spike.** It serves only 14% more requests than 2 fixed pods. The extra pods arrive
  about 95 seconds after the start of a spike that lasts 120: about 65 seconds to measure the load and decide, then about
  30 to start the pods. It suits traffic that rises over several minutes. Before a known event, it is better to raise the
  minimum number of pods.
- **The cache changes the most.** With the same autoscaling, half the answers take 0.003 seconds instead of 2.7,
  no request fails, and the database uses 60% less CPU. In this situation people mostly read the same four parkings.

![The stadium event second by second](images/load-timeline.png)

**No spot was ever reserved twice**: 50 runs, 2.1 million requests, and after each one the script compared the
confirmations received, the database and the notifications.

### What the tests helped me fix

The tests were also the first time the application met real traffic. They revealed five faults, all fixed:

| Fault | Fixed in |
|---|---|
| `user-service` ran out of memory when many people logged in at once | 3.0.1 |
| The HTTPS gateway ran out of memory during the spike | 3.0.1 |
| Kubernetes restarted pods that were busy but healthy | 3.0.1 |
| Notifications were saved one by one, more slowly than they arrived | 3.0.2 |
| Database connections were closed and reopened all the time under load | 3.0.3 |

No error message pointed to the last one. But the same setup, 4 pods, answered in 0.48 seconds in one run and 0.01 in
the next. With busy pods, each new burst opened extra database connections and closed them just after. PostgreSQL had opened
63,000 connections. After the fix, runs of the same setup give almost the same result, and with autoscaling the database
uses 0.35 core instead of more than 1.

### Limits of these tests

- Everything, including k6, runs on one laptop with 8 cores. It cannot show what several machines would give.
- For the stadium event, each setup ran twice with version 3.0.3 (B4 and C three times). The ordinary day ran twice per
  setup with 3.0.2, before the last fault was fixed. That fault only appears under heavy load.
- When too many people were already waiting, k6 could not add new ones: about 470 of 5,900 with autoscaling, 700 with 2
  pods. The slowest setups would do even worse with everyone.

All the measurements are in [`load-tests/results`](../load-tests/results).

## 8. In the cloud

The application is online at <https://parkingmanager.duckdns.org>, on Google Kubernetes Engine.

**The infrastructure is code.** Terraform creates everything: the private network, the cluster (2 machines, more if needed),
a fixed IP address, the image registry, the access for GitHub, and a budget alert. `terraform destroy` removes it, and the
same files can create it again.

**The same Kubernetes files run on my laptop and on Google Cloud.** `gke/` only changes where the images come from and lets
GitHub update the services.

### Automatic deployment

Publishing a version only takes a Git tag. GitHub Actions does the rest, in about 3 minutes for version 3.1.0:

```mermaid
flowchart LR
    T["Git tag v3.1.0"] --> C["Tests and checks"]
    C --> I["Build and scan<br/>the 4 images"]
    I --> R["Google image<br/>registry"]
    R --> D["Replace the pods<br/>one by one"]
    D --> Q{"Pods ready and<br/>site answering?"}
    Q -->|yes| O["New version online"]
    Q -->|no| B["Previous version<br/>restored"]
```

- **No password to steal.** GitHub holds no Google key. It proves its identity with a token that lasts a few minutes, and
  Google only accepts it for a version tag of this repository.
- **Few rights.** In the cluster, GitHub can change the four services. It cannot read the secrets or touch the databases.
- **The site stays open** during an update: old pods only stop once the new ones are ready.

### Watching it react to a spike

`load-tests/online.py` sends 250 reads per second to the live site for 2 minutes, without creating anything, and records
what Kubernetes does:

![Requests, processor use and pods during the spike](images/online-spike.png)

- **No request failed**, out of 32,174. Half the answers took less than 18 ms and 95% less than 87 ms, network included.
- Processor use went above the limit of 70%, so Kubernetes added a third `parking-service` pod, ready about 55 seconds
  after the start of the spike.

Google also keeps these measurements and draws them in its console. `kubectl get hpa` and `kubectl top pods` show them in a
terminal.

### Limits

The cluster is in a single zone and each database has a single pod, to keep the cost low. If that zone fails, the site stops.

## 9. How to run it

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
