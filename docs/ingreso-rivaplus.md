# Ingreso con el usuario de Riva+

Decisión del municipio (09/12/2026): **una sola plataforma de usuarios**. Las personas entran a 1908
con el **mismo DNI y la misma contraseña de Riva+**. Reemplaza al Keycloak propio que tenía 1908.

## Cómo funciona

```
Navegador ──DNI+contraseña──▶ portal (Next, servidor) ──▶ API 1908 ──firma Ed25519──▶ Riva+
                                                          │                       («¿son correctos?»)
                                                          ◀── sí: id, nombre, correo / no
                                    ◀── tokens de 1908 ───┘ (roles de identidad.usuario)
```

1. La pantalla `/ingresar` manda DNI y contraseña al servidor de Next (acción de servidor). El
   navegador nunca habla con la API ni con Riva+.
2. La API controla los intentos (5 fallidos por DNI en 10 minutos) y pregunta a Riva+ en
   `POST /api/integracion/v1/gestion/verificar-credencial`, con `Authorization: ApiKey …` y firma
   RFC 9421 Ed25519 (etiqueta `riva-integracion-v1`), como las demás integraciones de Riva+.
   Riva+ no abre una sesión: solo contesta si es correcto, y en ese caso devuelve id, nombre y correo.
3. 1908 guarda o actualiza a la persona en `identidad.usuario` (DNI, nombre, correo, roles,
   activo). **No guarda la contraseña.** Devuelve tokens propios (ver `docs/arquitectura.md`).
4. Los roles de 1908 se asignan en **Configuración → Usuarios**. Quien entra por primera vez queda
   sin roles ("Sin acceso"). `MUNICIPAL_ADMINISTRADORES_DNI` fija administradores por DNI para el
   primer ingreso.
5. La recuperación de contraseña es la de Riva+ (`/recuperar`).

Si Riva+ no responde, nadie puede ingresar a 1908 (quien ya estaba adentro sigue hasta que vence su
sesión). Los dos sistemas están en el mismo servidor, así que no se suma un riesgo nuevo.

## Lo que hace Riva+

El endpoint lo agrega el agente de suite-tarjeta (este proyecto no escribe en suite-tarjeta). Se le
pasan solo valores **públicos**: el sha256 de la API key y la clave pública Ed25519. Si esas
variables no están cargadas, el endpoint responde 404 y Riva+ sigue igual.

## Credencial

- `python -m municipal.modules.identidad.rivaplus generar`: crea la API key y la clave privada
  (salida estándar, para el `.env` de 1908) y muestra los valores públicos para Riva+.
- `python -m municipal.modules.identidad.rivaplus publicos`: vuelve a mostrar los públicos.
- `python -m municipal.modules.identidad.rivaplus probar`: manda un DNI de prueba con una clave al
  azar. Si la firma está bien, Riva+ contesta "no válido" y la prueba termina bien.

En el servidor de pruebas, `instalar.sh` la genera una sola vez (ver `docs/servidor-pruebas.md`).

## Usuarios de prueba

Con `MUNICIPAL_USUARIOS_PRUEBA=true`, los DNI `99000001` a `99000009` se comprueban contra
`identidad.usuario_prueba` (clave con scrypt) en lugar de Riva+. Son ficticios y sirven para
desarrollo, las pruebas automáticas y el servidor de pruebas con datos DEMO. **Nunca en producción.**

## Antes de producción

- Credencial propia de producción (no reutilizar la de pruebas) y `MUNICIPAL_SESION_SECRETO` al azar.
- `MUNICIPAL_USUARIOS_PRUEBA=false`.
- Riva+ con el endpoint publicado y, si se quiere, lista de IP de origen permitidas.
- Revisar con Asesoría Letrada el tratamiento del DNI (Ley 25.326): 1908 lo guarda para asignar roles
  y lo muestra enmascarado; los logs nunca lo registran.
