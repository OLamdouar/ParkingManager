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
