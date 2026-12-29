"""Configuration lue dans les variables d'environnement."""
import os

# Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
EVENT_SOURCE_STREAM = "reservation-events"  # publié par parking-service
CONSUMER_GROUP = "notification-service"
RECONNECT_DELAY = float(os.getenv("RECONNECT_DELAY", "2"))
BLOCK_MS = 1000  # attente maximale d'un nouvel événement
CLAIM_IDLE_MS = int(os.getenv("CLAIM_IDLE_MS", "30000"))  # délai avant de reprendre l'événement d'un pod arrêté

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : notification-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://notification_service:dev@127.0.0.1:5435/notifications"
)

# Clé publique qui vérifie les jetons de connexion (voir auth.py)
JWT_PUBLIC_KEY_FILE = os.getenv("JWT_PUBLIC_KEY_FILE", "/etc/jwt/public/public.pem")
