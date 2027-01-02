# Security

Part of the [architecture documentation](ARCHITECTURE.md).

## Login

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

## Bots

A server only sees requests, and a script can send the same ones as a browser. So nothing here claims to recognise a human.
The aim is that cheating becomes slow and expensive, while a normal person notices nothing.

| Protection | Stops | Where |
|---|---|---|
| `robots.txt` | Honest robots, such as search engines. A malicious one ignores it. | `frontend/public/robots.txt` |
| 60 logins per 10 minutes and 20 sign-ups per hour, per IP address | Trying passwords on many accounts, creating accounts in bulk | `user-service/src/rate_limit.py` |
| A calculation before signing up | Creating accounts in bulk from many addresses | `user-service/src/services/proof.py` |
| 20 reservation requests per 10 minutes, per account | A script that keeps trying | `parking-service/src/rate_limit.py` |
| 5 current reservations per account | One person taking all the spots | `parking-service/src/services/reservations.py` |

**Shared counters.** Each request adds 1 to a counter in `redis-cache`, which deletes itself at the end of its period. Above
the limit, the answer is 429 with the time to wait. The counters are in Redis because each service runs several pods: with
one counter per pod, 4 pods would allow 4 times the limit. They use the in-memory Redis, not the one that carries the
events: that one writes everything to disk, and was too slow to count during a test attack.

**Per account when possible, per address otherwise.** A whole school can share one IP address, so the limits per address are
generous, and reservations are counted per account. The address is the last one in `X-Forwarded-For`, which the gateway
writes itself: inventing others changes nothing. Redis only stores a hash of it.

**The calculation (proof of work).** `user-service` gives the browser a signed question. The browser looks for a number such
that the SHA-256 hash of the question and the number starts with 17 zero bits. It has to try about 130,000 of them, in the
background. The server checks the answer with a single hash, and accepts it once.

```mermaid
sequenceDiagram
    participant B as Browser
    participant U as user-service
    participant R as redis-cache
    B->>U: GET /auth/challenge
    U-->>B: Signed question, valid 10 minutes
    B->>B: Try numbers until one fits
    B->>U: POST /auth/register + the number
    U->>R: Too many sign-ups from this address?
    U->>U: Signature and number correct? (one hash)
    U->>R: Already used?
    U-->>B: 201, account created
```

**If `redis-cache` stops**, requests pass without the counters. The calculation and the 5 reservations still apply.

[`scripts/bot_test.py`](../scripts/bot_test.py) behaves like a bot on the development setup: it creates accounts in bulk with
made-up addresses, sends 30 reservations at once and tries passwords on 70 accounts.

The rest of this page is about Kubernetes. Docker Compose is a development setup, with HTTP and simple passwords.

## Connections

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
    U & P -->|mTLS| C[(redis-cache)]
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
