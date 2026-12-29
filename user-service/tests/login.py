"""Connexion dans les tests : de vrais jetons, signés avec une clé créée pour l'occasion."""
import os
import tempfile
import time
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

KEY = Ed25519PrivateKey.generate()
_folder = Path(tempfile.mkdtemp(prefix="parking-test-"))
(_folder / "public.pem").write_bytes(
    KEY.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
)
os.environ["JWT_PUBLIC_KEY_FILE"] = str(_folder / "public.pem")
(_folder / "private.pem").write_bytes(
    KEY.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
)
os.environ["JWT_PRIVATE_KEY_FILE"] = str(_folder / "private.pem")


def token(user_id: int, admin: bool = False, key=KEY, algorithm="EdDSA", **claims) -> str:
    content = {
        "iss": "user-service",
        "sub": str(user_id),
        "admin": admin,
        "exp": time.time() + 60,
        **claims,
    }
    return jwt.encode(content, key, algorithm=algorithm)


def as_user(user_id: int, admin: bool = False) -> dict:
    """En-têtes d'une personne connectée."""
    return {"Cookie": f"access_token={token(user_id, admin)}"}
