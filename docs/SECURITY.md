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
