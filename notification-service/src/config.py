"""Configuration lue dans les variables d'environnement."""
import os

# Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
RECONNECT_DELAY = float(os.getenv("RECONNECT_DELAY", "2"))

EVENT_PATTERN = "reservation.*"  # tous les événements de réservation

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : notification-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://notification_service:dev@127.0.0.1:5435/notifications"
)
