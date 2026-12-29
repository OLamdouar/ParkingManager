"""Configuration lue dans les variables d'environnement."""
import os

# Port du serveur gRPC, utilisé par les autres services (l'API REST reste sur 8001)
GRPC_PORT = int(os.getenv("GRPC_PORT", "50051"))

# Base PostgreSQL de ce service. Dans Docker Compose et Kubernetes : user-db:5432
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+psycopg://user_service:dev@127.0.0.1:5433/users"
)
