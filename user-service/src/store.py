"""Stockage en mémoire pour l'instant.

Il sera remplacé plus tard par la base de données cloud ; seuls les modules de
`services/` l'utilisent, donc les routes ne changeront pas.
"""
import threading
from itertools import count

from src.schemas import User, Vehicle

user_ids = count(1)
vehicle_ids = count(1)
users: dict[int, User] = {}
vehicles: dict[int, Vehicle] = {}

# FastAPI exécute les routes dans plusieurs threads : le verrou rend atomiques les
# séquences « vérifier l'unicité puis écrire ».
lock = threading.RLock()
