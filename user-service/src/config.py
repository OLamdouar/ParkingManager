"""Configuration lue dans les variables d'environnement."""
import os

# Port du serveur gRPC, utilisé par les autres services (l'API REST reste sur 8001)
GRPC_PORT = int(os.getenv("GRPC_PORT", "50051"))

# Redis transporte les événements (Streams). Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
EVENT_STREAM = "user-events"  # lu par parking-service

# Boîte d'envoi des événements : attente entre deux vérifications, et après un échec
OUTBOX_POLL_DELAY = float(os.getenv("OUTBOX_POLL_DELAY", "1"))
OUTBOX_RETRY_DELAY = float(os.getenv("OUTBOX_RETRY_DELAY", "2"))

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : user-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://user_service:dev@127.0.0.1:5433/users"
)

# Clé publique qui vérifie les jetons de connexion (voir auth.py)
JWT_PUBLIC_KEY_FILE = os.getenv("JWT_PUBLIC_KEY_FILE", "/etc/jwt/public/public.pem")

# Connexion. La clé privée signe les jetons : seul ce service la possède.
JWT_PRIVATE_KEY_FILE = os.getenv("JWT_PRIVATE_KEY_FILE", "/etc/jwt/private/private.pem")
ACCESS_TTL = int(os.getenv("ACCESS_TTL", "900"))  # jeton : 15 minutes
SESSION_TTL = int(os.getenv("SESSION_TTL", str(30 * 24 * 3600)))  # sans revenir : 30 jours
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true") == "true"  # cookies envoyés en HTTPS seulement
COOKIE_PATH = os.getenv("COOKIE_PATH", "/api")  # chemin de l'API vu par le navigateur

# Après trop d'échecs, un compte refuse toute connexion pendant un moment
MAX_LOGIN_FAILURES = int(os.getenv("MAX_LOGIN_FAILURES", "10"))
LOGIN_FAILURE_WINDOW = int(os.getenv("LOGIN_FAILURE_WINDOW", "900"))

# Compteurs, dans un Redis en mémoire (redis-cache). Sans réglage : celui des événements
COUNTERS_URL = os.getenv("COUNTERS_URL", REDIS_URL)
# Protection contre les robots. « off » : pour les tests de charge, où tout vient de la même adresse
RATE_LIMITS = os.getenv("RATE_LIMITS", "on") == "on"
# Nombre d'essais et durée en secondes, par adresse IP. Large : une école entière peut partager une adresse.
LOGIN_LIMIT = (60, 600)
REGISTER_LIMIT = (20, 3600)
# Calcul demandé au navigateur avant une inscription : 2^17 essais en moyenne. 0 : aucun.
PROOF_BITS = int(os.getenv("PROOF_BITS", "17"))
PROOF_TTL = 600

# Compte administrateur, créé au démarrage s'il n'existe pas
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
