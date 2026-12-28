"""Stockage en mémoire : seules les dernières notifications sont conservées."""
import threading
from itertools import count

from src.schemas import Notification

notification_ids = count(1)
notifications: list[Notification] = []

# Le listener Redis écrit depuis son propre thread pendant que l'API lit.
lock = threading.Lock()
