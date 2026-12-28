"""Stockage en mémoire pour l'instant.

Il sera remplacé plus tard par la base de données ; seuls les modules de
`services/` l'utilisent, donc les routes ne changeront pas.
"""
import threading
from itertools import count

from src.schemas import Parking, Reservation, Spot

parking_ids = count(1)
spot_ids = count(1)
reservation_ids = count(1)
parkings: dict[int, Parking] = {}
spots: dict[int, Spot] = {}
reservations: dict[int, Reservation] = {}

# Verrou : empêche deux requêtes simultanées d'obtenir la même place
# (sinon deux utilisateurs pourraient réserver la dernière place en même temps).
# Ne jamais faire d'appel réseau en le tenant.
lock = threading.RLock()
