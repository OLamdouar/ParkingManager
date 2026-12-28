"""Configuration lue dans les variables d'environnement."""
import os

# Adresse du service Utilisateurs. Dans Docker Compose et Kubernetes : http://user-service:8001
USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://localhost:8001")
USER_SERVICE_TIMEOUT = float(os.getenv("USER_SERVICE_TIMEOUT", "3"))

# Redis sert de bus d'événements. Dans Docker Compose et Kubernetes : redis://redis:6379/0
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
