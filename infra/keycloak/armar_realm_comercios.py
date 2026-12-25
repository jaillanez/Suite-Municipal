"""Arma los realms del portal del comercio (cuentas de comercios, separadas de las del municipio).

Toma del realm municipal las reglas de seguridad y los textos en castellano, y cambia lo propio: el
comercio se registra solo, con su correo, y tiene que confirmarlo.

- realm-comercios.json: desarrollo.
- ../pruebas/keycloak/realm-comercios.json y ../pruebas/themes: servidor. La dirección, el secreto y el correo salen de
  variables de entorno al importar; acá no hay ninguna clave.

Uso (desde la raíz del repo):  python3 infra/keycloak/armar_realm_comercios.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

AQUI = Path(__file__).resolve().parent
COMUNES = (
    "enabled",
    "sslRequired",
    "resetPasswordAllowed",
    "rememberMe",
    "duplicateEmailsAllowed",
    "bruteForceProtected",
    "failureFactor",
    "permanentLockout",
    "maxFailureWaitSeconds",
    "waitIncrementSeconds",
    "passwordPolicy",
    "accessTokenLifespan",
    "ssoSessionIdleTimeout",
    "ssoSessionMaxLifespan",
    "actionTokenGeneratedByUserLifespan",
    "internationalizationEnabled",
    "supportedLocales",
    "defaultLocale",
)
TEXTOS = {
    "doRegister": "Crear una cuenta",
    "noAccount": "¿Todavía no tenés cuenta?",
    "registerTitle": "Crear la cuenta de tu comercio",
    "firstName": "Nombre",
    "lastName": "Apellido",
    "missingFirstNameMessage": "Escribí tu nombre.",
    "missingLastNameMessage": "Escribí tu apellido.",
    "invalidEmailMessage": "El correo no está bien escrito.",
    "emailExistsMessage": "Ese correo ya tiene una cuenta. Ingresá, o recuperá la contraseña.",
    "usernameOrEmail": "Correo",
    "missingUsernameMessage": "Escribí tu correo.",
    "invalidUserMessage": "Correo o contraseña incorrectos.",
    "accountTemporarilyDisabledMessage": "Correo o contraseña incorrectos.",
    "accountDisabledMessage": "La cuenta está desactivada. Consultá en la Dirección de Comercio.",
    "emailInstruction": "Escribí tu correo y te mandamos un enlace para crear una contraseña nueva.",
    "updatePasswordTitle": "Elegí tu contraseña",
    "updatePasswordMessage": "Elegí una contraseña de 10 letras o números, o más. No puede ser tu correo.",
    "confirmEmailAddressVerificationHeader": "Confirmá tu correo",
    "confirmEmailAddressVerification": "¿{0} es tu correo?",
    "error-user-attribute-required": "Falta completar este dato.",
}


def armar(municipal: dict, *, nombre: str, sitio: str, secreto: str, correo: dict) -> dict:
    return {
        "realm": "comercios",
        "displayName": nombre,
        **{k: municipal[k] for k in COMUNES},
        "loginTheme": "comercio",
        "registrationAllowed": True,
        "registrationEmailAsUsername": True,
        "loginWithEmailAllowed": True,
        "verifyEmail": True,
        "localizationTexts": {"es": {**municipal["localizationTexts"]["es"], **TEXTOS}},
        "smtpServer": correo,
        "clients": [
            {
                "clientId": "portal-comercio",
                "name": nombre,
                "enabled": True,
                "protocol": "openid-connect",
                "publicClient": False,
                "secret": secreto,
                "standardFlowEnabled": True,
                "directAccessGrantsEnabled": False,
                "implicitFlowEnabled": False,
                "serviceAccountsEnabled": False,
                "baseUrl": f"{sitio}/mi-cuenta",
                "redirectUris": [f"{sitio}/mi-cuenta/volver"],
                "webOrigins": [sitio],
                "attributes": {
                    "pkce.code.challenge.method": "S256",
                    "post.logout.redirect.uris": f"{sitio}/mi-cuenta",
                },
                "protocolMappers": [
                    {
                        "name": "audiencia-portal",
                        "protocol": "openid-connect",
                        "protocolMapper": "oidc-audience-mapper",
                        "config": {
                            "included.custom.audience": "portal-comercio-api",
                            "access.token.claim": "true",
                            "id.token.claim": "false",
                        },
                    }
                ],
            }
        ],
    }


def escribir(destino: Path, realm: dict) -> None:
    destino.write_text(json.dumps(realm, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Escrito {destino}")


def main() -> None:
    municipal = json.loads((AQUI / "realm-rivadavia.json").read_text(encoding="utf-8"))
    correo = {**municipal["smtpServer"], "fromDisplayName": "Rivadavia Conecta"}
    escribir(
        AQUI / "realm-comercios.json",
        armar(
            municipal,
            nombre="Rivadavia Conecta",
            sitio="http://localhost:3000",
            secreto="solo-desarrollo-no-usar-en-produccion",
            correo=correo,
        ),
    )
    sitio = "${PORTAL_COMERCIO_URL}"
    servidor = armar(
        municipal,
        nombre="Rivadavia Conecta",
        sitio=sitio,
        secreto="${PORTAL_COMERCIO_CLIENT_SECRET}",
        # La bandeja simulada: no entrega afuera. Para abrirlo al público va el correo real.
        correo={**correo, "host": "m1908-correo", "port": "1025"},
    )
    # Se importa apagado: instalar.sh lo prende solo si el .env tiene PORTAL_COMERCIO_ISSUER.
    servidor["enabled"] = False
    # El ingreso también se ve bajo la dirección del portal, no la de gestión.
    servidor["attributes"] = {"frontendUrl": f"{sitio}/kc"}
    escribir(AQUI.parent / "pruebas" / "keycloak" / "realm-comercios.json", servidor)
    tema = Path("themes") / "comercio"
    shutil.copytree(AQUI / tema, AQUI.parent / "pruebas" / tema, dirs_exist_ok=True)


if __name__ == "__main__":
    main()
