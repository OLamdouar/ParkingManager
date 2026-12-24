import pytest

from app import main


@pytest.fixture(autouse=True)
def published_events(monkeypatch):
    """Par défaut, aucun test ne contacte un vrai Redis : les événements sont capturés."""
    events = []
    monkeypatch.setattr(
        main, "publish_event", lambda event_type, data: events.append((event_type, data))
    )
    return events
