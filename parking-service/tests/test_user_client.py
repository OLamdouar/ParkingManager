"""Appels au service Utilisateurs, avec un vrai serveur gRPC local."""
import time
from concurrent import futures

import grpc
import pytest
from fastapi.testclient import TestClient

from src import config
from src.clients import user_client
from src.generated import user_pb2, user_pb2_grpc
from src.main import app
from tests.login import as_user

client = TestClient(app, headers=as_user(1, admin=True))


class FakeUserService(user_pb2_grpc.UserServiceServicer):
    """L'identifiant de l'utilisateur choisit le comportement du serveur."""

    def ListVehicles(self, request, context):
        if request.user_id == 404:
            context.abort(grpc.StatusCode.NOT_FOUND, "Utilisateur introuvable")
        if request.user_id == 499:
            context.abort(grpc.StatusCode.CANCELLED, "arrêt")
        if request.user_id == 500:
            context.abort(grpc.StatusCode.INTERNAL, "boom")
        if request.user_id == 503:  # indisponible deux fois, puis répond
            self.failures = getattr(self, "failures", 0) + 1
            if self.failures <= 2:
                context.abort(grpc.StatusCode.UNAVAILABLE, "base arrêtée")
        if request.user_id == 504:
            time.sleep(1)
        vehicle_type = 99 if request.user_id == 99 else user_pb2.VEHICLE_TYPE_MOTORCYCLE
        return user_pb2.ListVehiclesResponse(
            vehicles=[
                user_pb2.Vehicle(
                    id=1, user_id=request.user_id, plate="MOTO-1", vehicle_type=vehicle_type
                )
            ]
        )


def start_fake_server(port=0):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    user_pb2_grpc.add_UserServiceServicer_to_server(FakeUserService(), server)
    port = server.add_insecure_port(f"127.0.0.1:{port}")
    server.start()
    return server, port


@pytest.fixture
def user_service(monkeypatch):
    server, port = start_fake_server()
    monkeypatch.setattr(config, "USER_SERVICE_GRPC_ADDR", f"127.0.0.1:{port}")
    monkeypatch.setattr(config, "USER_SERVICE_TIMEOUT", 0.5)
    monkeypatch.setattr(user_client, "_channel", None)
    yield server, port
    user_client.get_channel().close()
    server.stop(grace=None).wait()


def reserve(user_id):
    pid = client.post(
        "/parkings", json={"name": "Centre", "address": "1 rue A", "motorcycle_spots": 1}
    ).json()["id"]
    return client.post(
        f"/parkings/{pid}/reservations", json={"vehicle_id": 1}, headers=as_user(user_id)
    )


def test_reservation_uses_the_vehicle_returned_by_grpc(user_service):
    r = reserve(user_id=1)
    assert r.status_code == 201
    assert r.json()["plate"] == "MOTO-1"
    assert r.json()["vehicle_type"] == "motorcycle"


@pytest.mark.parametrize(
    "user_id, expected",
    [
        (404, 404),  # NOT_FOUND
        (499, 503),  # service arrêté pendant l'appel
        (500, 502),  # erreur interne du service
        (504, 503),  # délai dépassé
        (99, 502),  # type de véhicule inconnu de ce service
    ],
)
def test_grpc_errors_become_http_errors(user_service, user_id, expected):
    assert reserve(user_id).status_code == expected


def test_unavailable_service_is_retried(user_service, monkeypatch):
    monkeypatch.setattr(config, "USER_SERVICE_TIMEOUT", 3)
    assert reserve(503).status_code == 201


def test_service_down_returns_503_then_recovers(user_service):
    server, port = user_service
    first = reserve(user_id=1)
    assert first.status_code == 201
    client.delete(f"/reservations/{first.json()['id']}")
    server.stop(grace=None).wait()
    r = reserve(user_id=1)
    assert r.status_code == 503
    assert "indisponible" in r.json()["detail"]

    restarted, _ = start_fake_server(port)
    try:
        deadline = time.time() + 10
        status = None
        while status != 201 and time.time() < deadline:
            status = reserve(user_id=1).status_code
            time.sleep(0.1)
        assert status == 201
    finally:
        restarted.stop(grace=None).wait()
