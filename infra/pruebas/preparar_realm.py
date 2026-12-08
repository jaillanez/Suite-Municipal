"""Arma keycloak/realm-pruebas.json a partir del realm de desarrollo.

El realm de pruebas del servidor es el MISMO de desarrollo (mismos usuarios de prueba y roles)
con tres diferencias:
- la dirección de retorno del login es la del servidor de pruebas;
- el secreto del cliente y la contraseña de los usuarios de prueba NO están en el archivo:
  Keycloak los toma de variables de entorno al importar (${PRUEBAS_...});
- el correo sale por la bandeja simulada del entorno (servicio «m1908-correo»), que no entrega afuera.

Uso (desde la raíz del repo):  python3 infra/pruebas/preparar_realm.py
"""

from __future__ import annotations

import json
from pathlib import Path

AQUI = Path(__file__).resolve().parent
ORIGEN = AQUI.parent / "keycloak" / "realm-rivadavia.json"
DESTINO = AQUI / "keycloak" / "realm-pruebas.json"
HOST = "https://${PRUEBAS_HOST}"


def armar(realm: dict) -> dict:
    realm = json.loads(json.dumps(realm))
    realm["displayName"] = "1908 · PRUEBAS"
    realm["smtpServer"] = {
        **realm.get("smtpServer", {}),
        "host": "m1908-correo",
        "port": "1025",
        "from": "no-responder@rivadavia.test",
        "fromDisplayName": "1908 PRUEBAS (correo simulado)",
    }
    for cliente in realm["clients"]:
        if cliente["clientId"] != "suite-municipal-web":
            continue
        cliente["secret"] = "${PRUEBAS_OIDC_CLIENT_SECRET}"
        cliente["redirectUris"] = [f"{HOST}/auth/callback"]
        cliente["webOrigins"] = [HOST]
        cliente.setdefault("attributes", {})["post.logout.redirect.uris"] = f"{HOST}/"
    for usuario in realm.get("users", []):
        for credencial in usuario.get("credentials", []):
            if credencial.get("type") == "password":
                credencial["value"] = "${PRUEBAS_CLAVE_USUARIOS}"
    return realm


def main() -> None:
    realm = armar(json.loads(ORIGEN.read_text(encoding="utf-8")))
    DESTINO.parent.mkdir(exist_ok=True)
    DESTINO.write_text(json.dumps(realm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Escrito {DESTINO}")


if __name__ == "__main__":
    main()
