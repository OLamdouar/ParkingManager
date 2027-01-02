"""Calcul demandé avant de créer un compte, pour les scripts de test (voir user-service/src/services/proof.py)."""
import hashlib


def solve(question):
    start = hashlib.sha256(question["challenge"].encode())
    n = 0
    while True:
        attempt = start.copy()
        attempt.update(str(n).encode())
        if int.from_bytes(attempt.digest(), "big") >> (256 - question["bits"]) == 0:
            return {"challenge": question["challenge"], "solution": n}
        n += 1
