"""Configuration lue dans les variables d'environnement."""
import os

# Adresse gRPC du service Utilisateurs (sans http://). Dans Docker Compose et Kubernetes : user-service:50051
USER_SERVICE_GRPC_ADDR = os.getenv("USER_SERVICE_GRPC_ADDR", "localhost:50051")
USER_SERVICE_TIMEOUT = float(os.getenv("USER_SERVICE_TIMEOUT", "3"))

# Redis transporte les événements (Streams). Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
EVENT_STREAM = "reservation-events"  # publié par ce service, lu par notification-service
EVENT_SOURCE_STREAM = "user-events"  # publié par user-service, lu par ce service
CONSUMER_GROUP = "parking-service"
RECONNECT_DELAY = float(os.getenv("RECONNECT_DELAY", "2"))
BLOCK_MS = 1000  # attente maximale d'un nouvel événement
CLAIM_IDLE_MS = int(os.getenv("CLAIM_IDLE_MS", "30000"))  # délai avant de reprendre l'événement d'un pod arrêté

# Cache des lectures, dans un Redis à part. Vide : pas de cache, tout est lu dans la base.
CACHE_URL = os.getenv("CACHE_URL", "")
CACHE_TTL = int(os.getenv("CACHE_TTL", "5"))  # secondes
CACHE_RETRY_DELAY = float(os.getenv("CACHE_RETRY_DELAY", "5"))  # pause après une panne du cache

# Boîte d'envoi des événements : attente entre deux vérifications, et après un échec
OUTBOX_POLL_DELAY = float(os.getenv("OUTBOX_POLL_DELAY", "1"))
OUTBOX_RETRY_DELAY = float(os.getenv("OUTBOX_RETRY_DELAY", "2"))

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : parking-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://parking_service:dev@127.0.0.1:5434/parkings"
)

# Clé publique qui vérifie les jetons de connexion (voir auth.py)
JWT_PUBLIC_KEY_FILE = os.getenv("JWT_PUBLIC_KEY_FILE", "/etc/jwt/public/public.pem")

# Compteurs, dans un Redis en mémoire (redis-cache). Sans réglage : celui des événements
COUNTERS_URL = os.getenv("COUNTERS_URL", REDIS_URL)
# Protection contre les robots. « off » : pour les tests de charge
RATE_LIMITS = os.getenv("RATE_LIMITS", "on") == "on"
RESERVATION_LIMIT = (20, 600)  # demandes par compte, et durée en secondes
MAX_ACTIVE_RESERVATIONS = int(os.getenv("MAX_ACTIVE_RESERVATIONS", "5"))  # en cours, par compte
