"""Génère le code gRPC Python de chaque service à partir de proto/.

Le code généré est commité : les images Docker n'ont pas besoin de protoc.
Nécessite grpcio-tools (dans requirements-dev.txt des services).
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Fichiers .proto nécessaires à chaque service
SERVICES = {
    "user-service": ["user.proto"],
    "parking-service": ["user.proto"],
}

for service, protos in SERVICES.items():
    service_dir = ROOT / service
    out_dir = service_dir / "src" / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "__init__.py").touch()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            # Chemin virtuel : les imports générés deviennent « from src.generated import ... »
            f"-Isrc/generated={ROOT / 'proto'}",
            "--python_out=.",
            "--grpc_python_out=.",
            *[f"src/generated/{name}" for name in protos],
        ],
        cwd=service_dir,
        check=True,
    )
    print(f"{service} : {', '.join(protos)}")
