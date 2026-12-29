"""Client gRPC du service Utilisateurs (contrat : proto/user.proto)."""
import json
import threading
from typing import Optional

import grpc

from src import config
from src.errors import NotFoundError, UpstreamError, UpstreamUnavailableError
from src.generated import user_pb2, user_pb2_grpc
from src.schemas import VehicleType

VEHICLE_TYPES = {
    user_pb2.VEHICLE_TYPE_CAR: VehicleType.car,
    user_pb2.VEHICLE_TYPE_MOTORCYCLE: VehicleType.motorcycle,
}

# Par défaut, gRPC peut attendre 20 s une adresse qui ne répond plus, puis jusqu'à
# 2 minutes avant de retenter une connexion perdue. On réessaie vite pour repartir dès que le service Utilisateurs revient,
# même si son adresse IP a changé (conteneur recréé).
#
# retryPolicy : ListVehicles est une lecture, la répéter est sans risque. gRPC refait jusqu'à
# 4 essais, de plus en plus espacés, sans jamais dépasser USER_SERVICE_TIMEOUT au total.
SERVICE_CONFIG = {
    "methodConfig": [
        {
            "name": [{"service": "parkingmanager.user.v1.UserService", "method": "ListVehicles"}],
            "retryPolicy": {
                "maxAttempts": 4,
                "initialBackoff": "0.2s",
                "maxBackoff": "1s",
                "backoffMultiplier": 2,
                "retryableStatusCodes": ["UNAVAILABLE"],
            },
        }
    ]
}
CHANNEL_OPTIONS = [
    ("grpc.service_config", json.dumps(SERVICE_CONFIG)),
    ("grpc.min_reconnect_backoff_ms", 1000),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 2000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]

_channel: Optional[grpc.Channel] = None
_channel_lock = threading.Lock()


def get_channel() -> grpc.Channel:
    """Connexion partagée : elle est réutilisée par tous les appels."""
    global _channel
    with _channel_lock:
        if _channel is None:
            _channel = grpc.insecure_channel(
                config.USER_SERVICE_GRPC_ADDR, options=CHANNEL_OPTIONS
            )
        return _channel


def fetch_user_vehicles(user_id: int) -> list[dict]:
    """Appel gRPC au service Utilisateurs : UserService.ListVehicles."""
    stub = user_pb2_grpc.UserServiceStub(get_channel())
    try:
        response = stub.ListVehicles(
            user_pb2.ListVehiclesRequest(user_id=user_id),
            timeout=config.USER_SERVICE_TIMEOUT,
            # Attend la reconnexion (dans la limite du timeout) au lieu d'échouer aussitôt.
            # Indispensable : sous Linux, la connexion n'avance que pendant un appel en
            # attente. Sans cela, le client reste bloqué après un redémarrage du service.
            wait_for_ready=True,
        )
    except grpc.RpcError as exc:
        if exc.code() == grpc.StatusCode.NOT_FOUND:
            raise NotFoundError("Utilisateur introuvable") from exc
        if exc.code() in (
            grpc.StatusCode.UNAVAILABLE,
            grpc.StatusCode.DEADLINE_EXCEEDED,
            grpc.StatusCode.CANCELLED,  # le service s'est arrêté pendant l'appel
        ):
            raise UpstreamUnavailableError("Service Utilisateurs indisponible") from exc
        raise UpstreamError("Réponse inattendue du service Utilisateurs") from exc
    return [
        {
            "id": v.id,
            "user_id": v.user_id,
            "plate": v.plate,
            "vehicle_type": VEHICLE_TYPES.get(v.vehicle_type),
        }
        for v in response.vehicles
    ]
