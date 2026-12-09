"""Herramientas para la conexión con Riva+ (se usan en el servidor, no en la aplicación).

python -m municipal.modules.identidad.rivaplus generar
    Escribe en la salida estándar las dos variables SECRETAS de 1908 (para agregar al .env del
    servidor) y en la salida de errores los dos valores PÚBLICOS que hay que cargar en Riva+.
python -m municipal.modules.identidad.rivaplus publicos
    Vuelve a mostrar los valores públicos a partir de las variables ya cargadas.
python -m municipal.modules.identidad.rivaplus probar
    Manda a Riva+ un DNI de prueba con una contraseña al azar: si la firma está bien, Riva+
    contesta "no válido" y esta prueba termina bien.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import secrets
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from municipal.config import get_settings
from municipal.modules.identidad.domain.ingreso import IdentidadNoDisponible, IngresoLimitado
from municipal.modules.identidad.infrastructure.verificadores import (
    VerificadorRivaplus,
    cargar_privada,
)


def valores_publicos(api_key: str, privada_b64: str) -> tuple[str, str]:
    publica = cargar_privada(privada_b64).public_key().public_bytes_raw()
    return hashlib.sha256(api_key.encode()).hexdigest(), base64.b64encode(publica).decode()


def generar() -> None:
    api_key = secrets.token_urlsafe(32)
    privada = base64.b64encode(Ed25519PrivateKey.generate().private_bytes_raw()).decode()
    print(f"MUNICIPAL_RIVAPLUS_API_KEY={api_key}")
    print(f"MUNICIPAL_RIVAPLUS_CLAVE_PRIVADA={privada}")
    _mostrar_publicos(api_key, privada)


def _mostrar_publicos(api_key: str, privada: str) -> None:
    hash_clave, publica = valores_publicos(api_key, privada)
    print("Valores PÚBLICOS para Riva+ (no son secretos):", file=sys.stderr)
    print(f"  TARJETA_GESTION1908_CLAVE_HASH={hash_clave}", file=sys.stderr)
    print(f"  TARJETA_GESTION1908_CLAVE_PUBLICA={publica}", file=sys.stderr)


async def probar() -> int:
    v = VerificadorRivaplus(get_settings())
    if not v.configurado:
        print("Falta configurar MUNICIPAL_RIVAPLUS_URL, _API_KEY o _CLAVE_PRIVADA.")
        return 2
    try:
        resultado = await v.verificar("10000000", secrets.token_urlsafe(24))
    except IngresoLimitado:
        print("Riva+ aceptó la firma pero pidió esperar (cupo). Probá en unos minutos.")
        return 0
    except IdentidadNoDisponible as exc:
        print(f"Falló: {exc} Revisá el log de la API y la configuración de Riva+.")
        return 1
    print(
        "Riva+ respondió bien" + (" (no válido, como se esperaba)." if resultado is None else ".")
    )
    return 0


def main() -> None:
    accion = sys.argv[1] if len(sys.argv) > 1 else ""
    if accion == "generar":
        generar()
    elif accion == "publicos":
        s = get_settings()
        _mostrar_publicos(
            s.rivaplus_api_key.get_secret_value(), s.rivaplus_clave_privada.get_secret_value()
        )
    elif accion == "probar":
        sys.exit(asyncio.run(probar()))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
