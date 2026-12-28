import pytest

from src.clients import event_bus


@pytest.fixture(autouse=True)
def published_events(monkeypatch):
    """Par défaut, aucun test ne contacte un vrai Redis : les événements sont capturés."""
    events = []
    monkeypatch.setattr(
        event_bus, "publish_event", lambda event_type, data: events.append((event_type, data))
    )
    return events
