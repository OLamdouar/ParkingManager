"""Configuration lue dans les variables d'environnement."""
import os

# Port du serveur gRPC, utilisé par les autres services (l'API REST reste sur 8001)
GRPC_PORT = int(os.getenv("GRPC_PORT", "50051"))
