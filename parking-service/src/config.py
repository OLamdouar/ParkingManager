"""Configuration lue dans les variables d'environnement."""
import os

# Adresse gRPC du service Utilisateurs (sans http://). Dans Docker Compose et Kubernetes : user-service:50051
USER_SERVICE_GRPC_ADDR = os.getenv("USER_SERVICE_GRPC_ADDR", "localhost:50051")
USER_SERVICE_TIMEOUT = float(os.getenv("USER_SERVICE_TIMEOUT", "3"))

# Redis sert de bus d'événements. Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : parking-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://parking_service:dev@127.0.0.1:5434/parkings"
)
