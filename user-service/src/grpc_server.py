"""Serveur gRPC : l'API interne, appelée par les autres services.

Il tourne dans le même processus que l'API REST et utilise la même logique métier.
"""
import logging
from concurrent import futures

import grpc
from sqlalchemy.exc import OperationalError

from src.errors import NotFoundError
from src.generated import user_pb2, user_pb2_grpc
from src.schemas import VehicleType
from src.services import vehicles

logger = logging.getLogger("user")

VEHICLE_TYPES = {
    VehicleType.car: user_pb2.VEHICLE_TYPE_CAR,
    VehicleType.motorcycle: user_pb2.VEHICLE_TYPE_MOTORCYCLE,
}


class UserServicer(user_pb2_grpc.UserServiceServicer):
    def ListVehicles(
        self, request: user_pb2.ListVehiclesRequest, context: grpc.ServicerContext
    ) -> user_pb2.ListVehiclesResponse:
        try:
            found = vehicles.list_vehicles(request.user_id)
        except NotFoundError as exc:
            context.abort(grpc.StatusCode.NOT_FOUND, exc.detail)
        except OperationalError:
            context.abort(grpc.StatusCode.UNAVAILABLE, "Base de données indisponible")
        return user_pb2.ListVehiclesResponse(
            vehicles=[
                user_pb2.Vehicle(
                    id=v.id,
                    user_id=v.user_id,
                    plate=v.plate,
                    vehicle_type=VEHICLE_TYPES[v.vehicle_type],
                )
                for v in found
            ]
        )


def start_server(port: int) -> tuple[grpc.Server, int]:
    """Démarre le serveur et renvoie aussi le port utilisé (utile avec `port=0`)."""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    user_pb2_grpc.add_UserServiceServicer_to_server(UserServicer(), server)
    bound_port = server.add_insecure_port(f"0.0.0.0:{port}")
    server.start()
    logger.info("Serveur gRPC démarré sur le port %s", bound_port)
    return server, bound_port
