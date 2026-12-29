import grpc
import pytest

from src.generated import user_pb2, user_pb2_grpc
from src.grpc_server import start_server
from src.schemas import Registration, VehicleIn
from src.services.accounts import register
from src.services.vehicles import add_vehicle


@pytest.fixture
def stub():
    """Client relié à un vrai serveur gRPC sur un port libre."""
    server, port = start_server(0)
    with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
        yield user_pb2_grpc.UserServiceStub(channel)
    server.stop(grace=None).wait()


def list_vehicles(stub, user_id):
    return stub.ListVehicles(user_pb2.ListVehiclesRequest(user_id=user_id), timeout=5)


def test_list_vehicles(stub):
    uid = register(
        Registration(name="Omar", email="omar@example.com", password="mot-de-passe-test")
    ).id
    add_vehicle(uid, VehicleIn(plate="AB-123-CD", vehicle_type="car"))
    add_vehicle(uid, VehicleIn(plate="MOTO-1", vehicle_type="motorcycle"))
    result = list_vehicles(stub, uid).vehicles
    assert [(v.plate, v.vehicle_type, v.user_id) for v in result] == [
        ("AB-123-CD", user_pb2.VEHICLE_TYPE_CAR, uid),
        ("MOTO-1", user_pb2.VEHICLE_TYPE_MOTORCYCLE, uid),
    ]


def test_user_without_vehicles_returns_an_empty_list(stub):
    uid = register(
        Registration(name="Omar", email="omar@example.com", password="mot-de-passe-test")
    ).id
    assert len(list_vehicles(stub, uid).vehicles) == 0


def test_unknown_user_returns_not_found(stub):
    with pytest.raises(grpc.RpcError) as exc:
        list_vehicles(stub, 999)
    assert exc.value.code() == grpc.StatusCode.NOT_FOUND
    assert exc.value.details() == "Utilisateur introuvable"
