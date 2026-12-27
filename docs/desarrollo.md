# Desarrollo local

## Requisitos

- [uv](https://docs.astral.sh/uv/) (instala Python 3.14 automáticamente).
- Node.js 22 o superior y pnpm 10 (`corepack enable` lo activa con la versión de `package.json`).
- Docker.

## Servicios de desarrollo

```bash
docker compose -f infra/docker-compose.yml up -d
```

| Servicio | Puerto | Para qué |
| --- | --- | --- |
| PostgreSQL 18.6 | 5433 | Base `municipal` (5433 para no chocar con suite-tarjeta en 5432) |
| Keycloak | 8080 | Proveedor de identidad. Consola: `http://localhost:8080/admin` (admin / admin_dev, solo desarrollo) |
| Mailpit | 8025 (web), 1025 (SMTP) | Recibe los correos de Keycloak y de la API; no envía nada afuera |

PostgreSQL crea los roles `municipal_migrator` (dueño del esquema, lo usa Alembic) y `municipal_app` (lo usa la API, sin
permisos de DDL). Las contraseñas de `infra/sql/00-roles.sql` son solo para desarrollo.

Keycloak importa el realm `rivadavia` desde `infra/keycloak/realm-rivadavia.json` la primera vez
que arranca. Para volver a importarlo: `docker compose -f infra/docker-compose.yml rm -sf keycloak`
y levantarlo de nuevo.

### Usuarios de prueba

Solo existen en el realm de desarrollo. Datos ficticios, dominio `rivadavia.test`.

| Usuario | Contraseña | Roles en suite-municipal |
| --- | --- | --- |
| `admin.prueba` | `Prueba-Admin-2026` | administrador, usuario, registro_proveedores, contabilidad, presupuesto, expedientes |
| `usuario.prueba` | `Prueba-Usuario-2026` | usuario |
| `revisor.prueba` | `Prueba-Revisor-2026` | usuario, registro_proveedores |
| `contador.prueba` | `Prueba-Contador-2026` | usuario, contabilidad |
| `hacienda.prueba` | `Prueba-Hacienda-2026` | usuario, presupuesto (Hacienda) |
| `sector.prueba` | `Prueba-Sector-2026` | usuario (se lo habilita como responsable de un sector desde Presupuesto → Configuración) |
| `mesa.prueba` | `Prueba-Mesa-2026` | usuario, expedientes (Mesa de Entradas) |
| `antenas.prueba` | `Prueba-Antenas-2026` | antenas (empresa inspectora: solo ve Antenas) |
| `compras.prueba` | `Prueba-Compras-2026` | usuario (Mesa de Entradas lo suma a una oficina desde Expedientes → Oficinas e integrantes) |
| `sin.acceso` | `Prueba-SinAcceso-2026` | ninguno (ve "Sin acceso") |

Tras 5 intentos fallidos Keycloak bloquea el usuario por unos minutos. Para desbloquearlo:
consola de Keycloak → realm `rivadavia` → Users → el usuario → desbloquear.

### Correo de recuperación de contraseña

La recuperación la hace Keycloak: en la pantalla de ingreso, "¿Olvidaste tu contraseña?", se
escribe el usuario o el correo y Keycloak responde siempre el mismo mensaje (no revela si la cuenta
existe). El correo llega a **Mailpit**: abrir `http://localhost:8025`, abrir el mensaje y seguir el
enlace. El enlace es de un solo uso y vence a los 30 minutos (`actionTokenGeneratedByUserLifespan` del realm). La nueva
contraseña tiene que cumplir la política: 10 caracteres o más, distinta del usuario, del correo y de
las 3 anteriores. Keycloak la guarda con hash; nunca se ve ni se registra en texto plano.

En producción se configura el SMTP real del realm (servidor, usuario y contraseña) desde la consola
de Keycloak o por variables del despliegue, nunca en este repositorio.

Los textos del ingreso y de los correos de Keycloak están en castellano rioplatense en
`localizationTexts` del realm. Para cambiarlos: editar `infra/keycloak/realm-rivadavia.json` y correr
`python3 infra/pruebas/preparar_realm.py`. En desarrollo hay que volver a importar el realm; en el
servidor los carga `instalar.sh` en cada actualización, sin tocar usuarios ni claves.

### Correos del registro de proveedores

La API manda los avisos a los proveedores (enlace de seguimiento, observaciones, inscripción) por
SMTP. En desarrollo, con `MUNICIPAL_CORREO_MODO=smtp` y el puerto 1025, llegan a **Mailpit**
(`http://localhost:8025`) y no salen a ningún lado. Con `MUNICIPAL_CORREO_MODO=desactivado` (valor
por defecto) no se manda nada y solo queda una línea en el log, sin el destinatario. Para probar el
recorrido: cargar al menos un rubro en Configuración, presentar el formulario en
`http://localhost:3000/proveedores`, abrir el correo en Mailpit y seguir el enlace.

En producción el envío real se activa **solo con autorización**, con el SMTP del municipio por
variables seguras (`MUNICIPAL_SMTP_HOST`, `_PORT`, `_USUARIO`, `_PASSWORD`, `_STARTTLS`,
`MUNICIPAL_CORREO_REMITENTE`).

## Backend

```bash
cd apps/api
cp .env.example .env
uv sync --group dev
uv run alembic upgrade head
uv run uvicorn municipal.main:app --reload
```

- Salud: `GET http://localhost:8000/health` y `GET http://localhost:8000/health/db`.
- Documentación de la API: `http://localhost:8000/docs` (no se publica en producción).

## Frontend

```bash
pnpm install                       # desde la raíz del repositorio
cp apps/web/.env.example apps/web/.env.local   # completar SESSION_SECRET (openssl rand -base64 48)
pnpm --filter @municipal/web dev   # http://localhost:3000
```

El frontend es Next.js. El navegador nunca recibe los tokens: el servidor de Next hace el login con
Keycloak (código + PKCE), guarda los tokens en una cookie cifrada y `httpOnly`, y llama a la API con
ellos. La API vuelve a validar cada token y aplica los permisos.

| Variable (`apps/web/.env.local`) | Para qué |
| --- | --- |
| `APP_URL` | URL pública del frontend (arma la dirección de retorno del login) |
| `MAPA_IMAGENES_URL` | Imágenes del mapa (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`). Vacía, no hay mapa |
| `API_URL` | URL de la API, vista desde el servidor de Next |
| `OIDC_ISSUER` | Realm de Keycloak |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | Cliente `suite-municipal-web`. El secreto del realm de desarrollo no sirve en producción |
| `SESSION_SECRET` | Clave para cifrar la cookie de sesión (32 caracteres o más, al azar) |

## Pruebas y controles

```bash
cd apps/api
uv run ruff check src tests && uv run ruff format --check src tests
uv run mypy src
uv run pytest            # las pruebas de integración necesitan la base con las migraciones

pnpm --filter @municipal/web lint
pnpm --filter @municipal/web typecheck
pnpm --filter @municipal/web test
pnpm --filter @municipal/web build
```

Las pruebas de integración de la API escriben en la base configurada en `MUNICIPAL_DATABASE_URL`
(dejan los valores como estaban). Pendiente: una base `municipal_test` separada de la de desarrollo.

### Prueba de punta a punta

Con los servicios, la API (`:8000`) y el frontend (`:3000`) levantados:

```bash
node apps/web/e2e/recorrido.cjs
```

Idioma, con el navegador en inglés (fechas día/mes/año, adjuntos, avisos e ingreso en castellano;
recorre las pantallas del menú y no guarda nada): `node apps/web/e2e/idioma.cjs`.

Duración de la sesión (renovación, guardar con la sesión terminada y volver a ingresar):
`node apps/web/e2e/sesion.cjs`. Las pantallas privadas nuevas se agregan al `matcher` de
`apps/web/src/proxy.ts`; si falta una, ahí la sesión no se renueva y `proxy.test.ts` falla.

El asistente de IA se prueba con un servicio FALSO (nunca con el real): un servidor local que
responda como `/chat/completions` (por ejemplo en `127.0.0.1:8099`) y la API arrancada con
`MUNICIPAL_IA_BASE_URL=http://127.0.0.1:8099` y `MUNICIPAL_IA_API_KEY=cualquiera`:

```bash
E2E_DB_URL=postgresql://municipal_migrator:...@localhost:5433/municipal node apps/web/e2e/asistente.cjs
```

Y el registro de proveedores (necesita la API con `MUNICIPAL_CORREO_MODO=smtp`):

```bash
node apps/web/e2e/proveedores.cjs
```

Configura un papel y un rubro de prueba, inscribe un proveedor desde el formulario público con un
PDF, lee el enlace en Mailpit, observa, corrige, inscribe, prueba permisos y la vista en celular, y
al final desactiva el papel y el rubro de prueba.

Y contabilidad:

```bash
node apps/web/e2e/contabilidad.cjs
```

Recorre partidas (búsqueda y filtros), objetos del gasto y sectores, importación de cuentas patrimoniales
(planilla con error y correcta), alta y baja de cuentas, modo consulta y vista en celular. Borra las
cuentas `PRUEBA-E2E` al terminar con `docker compose exec db psql`.

Si el realm de Keycloak ya estaba importado antes de esta etapa, falta el usuario `contador.prueba` y
el rol `contabilidad`: volver a importarlo (ver arriba).

Y el libro diario, mayor y balance de sumas y saldos:

```bash
node apps/web/e2e/diario.cjs
```

Crea las oficinas `PRBC` (Contaduría, `contador.prueba`) y `PRBU` (Auditoría, `usuario.prueba`),
cuentas patrimoniales y una cuenta de banco «PRUEBA-E2E» con un débito ya cargado. Contaduría
registra un asiento a mano (primero uno que no balancea), pasa al diario el asiento propuesto del
débito, anula el asiento manual con contraasiento y revisa el mayor y el balance; Auditoría consulta
sin registrar. Al terminar borra todo y deja la configuración y la numeración como estaban. Sin
Docker para la base, pasar `E2E_DB_URL=postgresql://postgres@localhost:5433/municipal`.

Y preparación del presupuesto:

```bash
node apps/web/e2e/presupuesto.cjs
```

Hacienda abre el ejercicio 2027 de prueba y habilita a `sector.prueba` en Servicios; el sector carga
una necesidad, Hacienda la devuelve, el sector corrige y reenvía, Hacienda la aprueba; el sector
carga un monto propio y envía su proyección; Hacienda la aprueba, revisa el consolidado, cierra,
ve la versión guardada y reabre. También prueba un usuario sin sector y la vista en celular. Se
niega a correr si ya hay algún ejercicio cargado y al terminar borra el ejercicio 2027 de prueba
(con `docker compose exec db psql`, o con `psql` directo si se define `E2E_DB_URL`). Necesita los
usuarios `hacienda.prueba` y `sector.prueba` y el rol `presupuesto`: si el realm se importó antes,
volver a importarlo.

Firma electrónica e integridad: `node apps/web/e2e/firma.cjs` (mismos usuarios; crea y borra
oficinas PRBA/PRBB, el expediente 99902-ZZZ y las claves de firma de prueba, y deja la firma opcional).

Notas con formato y descargas: `E2E_DB_URL=... node apps/web/e2e/notas.cjs` (mesa.prueba y
compras.prueba; necesita la API con el servicio de IA FALSO local; crea y borra la oficina PRBA y el
expediente 99904-ZZZ y deja el asistente como estaba).

Recorridos por tipo de trámite (necesita `E2E_DB_URL` o la base en Docker):

```bash
node apps/web/e2e/flujos.cjs
```

Crea por SQL las oficinas `PRBA`/`PRBB` (con `compras.prueba` y `contador.prueba`) y un tipo de
trámite de prueba `PRBFLU` de 3 pasos; registra 99902-ZZZ-2026 con ese tipo y 99903-ZZZ-2026 sin
tipo, y recorre: pase bloqueado hasta la nota, pase solo a la oficina que sigue, devolución con
motivo, aprobación y fin del recorrido; da tipo al expediente sin tipo y revisa la pestaña de
recorridos. Se niega a correr si ya existen esos datos y al terminar los borra.

Y expedientes:

```bash
node apps/web/e2e/expedientes.cjs
```

Mesa de Entradas crea las oficinas de prueba `PRBA` y `PRBB`, suma a `compras.prueba` y a
`contador.prueba`, y registra la carátula 99901-ZZZ (año actual) con 2 fojas en papel; Compras agrega
el pedido con un PDF (fs. 3 a 5), da un pase equivocado, lo anula y da el pase a Contaduría;
Contaduría lo recibe y lo archiva; Mesa de Entradas lo busca y lo desarchiva. Prueba también un
usuario sin oficina y la vista en celular. Se niega a correr si ya existen esas oficinas o expedientes
con letra ZZZ, y al terminar los borra. Necesita los usuarios `mesa.prueba` y `compras.prueba` y el rol
`expedientes`: si el realm se importó antes, volver a importarlo.

Y compras:

```bash
node apps/web/e2e/compras.cjs
```

Prepara por SQL las oficinas de prueba `PRBA` («PRUEBA-E2E Secretaría», con `contador.prueba`) y
`PRBB` («PRUEBA-E2E Compras», con `compras.prueba`) y cuatro proveedores ficticios `PRUEBA-E2E`
(CUIT inventados; tres inscriptos y uno sin inscribir). El administrador pone `PRBB` como oficina de
Compras con 3 presupuestos; Mesa de Entradas carátula 99902-ZZZ; la Secretaría arma el pedido, lo
confirma y da el pase; Compras recibe, agrega el artículo `ZZ-E2E-01`, carga tres presupuestos,
corrige uno, adjudica un artículo a otro que el menor precio con motivo, reabre y vuelve a adjudicar.
Controla importes del cuadro, la foliatura en la base, quién ve qué y la vista en celular. Se niega a
correr si ya hay datos de prueba y al terminar los borra y deja la configuración de compras y el
número de pedido del año como estaban.

El pedido de precios, con los mismos cuidados (no manda correos):

```bash
node apps/web/e2e/cotizacion.cjs
```

Los tipos de contratación, con topes ficticios, pliego y garantías:

```bash
node apps/web/e2e/contratacion.cjs
```

Y la autorización del gasto:

```bash
node apps/web/e2e/gasto.cjs
```

Prepara por SQL ocho oficinas de prueba (`PRBA` a `PRBH`, una por paso, cada una con un usuario
de prueba; Suministro usa `revisor.prueba`), un proveedor ficticio `PRUEBA-E2E` y la partida ficticia 29999999901 con $ 100.000 de
crédito vigente. El administrador asigna las oficinas; se carátula 99903-ZZZ y se adjudica un pedido
de $ 50.000; Contaduría carga $ 30.000 afectados antes del sistema, fija el próximo número y emite la
preventiva (primero con una suma mal, que la app rechaza sin borrar lo cargado); Hacienda da la
factibilidad; Auditoría observa y después interviene favorable con salvedades; Asesoría Letrada
dictamina y la Intendencia registra el decreto. Después Compras prueba una orden
mensual (se conforma un mes y se anula) y hace la definitiva, con su PDF; Suministro registra una
entrega parcial con mercadería rechazada; Compras agrega la factura (primero con cantidad y precio que
no coinciden) y Contaduría emite el compromiso de lo entregado.
Controla la foliatura en la base, la vista en celular
y la consola. Se niega a correr si ya hay datos de prueba y al terminar los borra y deja la
configuración y la numeración como estaban.

Y la orden de pago con Tesorería:

```bash
node apps/web/e2e/tesoreria.cjs
```

También prueba los informes de Compras: gasto y su Excel, demoras, ficha del proveedor y último precio
pagado con el aviso de suba.

Usa las mismas oficinas de prueba que `gasto.cjs` y agrega `PRBI` («PRUEBA-E2E Tesorería», con
`hacienda.prueba`, que también está en Hacienda). Lleva un pedido de $ 60.000 hasta el compromiso de su
primera entrega de $ 50.000 (expediente 99904-ZZZ; al final llega la segunda y se paga aparte); Tesorería carga dos retenciones con valores **ficticios** («PRUEBA-E2E
Ingresos Brutos» 2,5 %, concepto y condición «General»; «PRUEBA-E2E Ganancias» con el concepto 78,
inscripto 2 % con $ 224.000 no sujetos y no inscripto por escala de dos tramos, vigentes desde hoy),
agrega a Ingresos Brutos una versión desde mañana (copia la regla y se cambia al 3 % sin IVA; la de
hoy se cierra sola y queda en el historial), carga la ficha del proveedor (Ganancias, inscripto,
concepto 78), una cuenta y un CUIT de agente inventado; Contaduría fija el próximo número (4487 o más) y emite la orden de pago, que se
revisa en la vista para imprimir; Auditoría hace la intervención concomitante; Tesorería paga con
cheque (con la fecha de ayer no hay versiones vigentes; con la de hoy retiene $ 1.250 de IIBB y
$ 0 de Ganancias; si elige «No inscripto» la escala da $ 9.000; neto $ 48.750), revisa el certificado de retención y agrega el recibo. Contaduría ve retenciones,
versiones e historial sin botones para cambiarlos; otra oficina no las ve.
Controla los listados, la base, la vista en celular y la consola. Se niega a correr si ya hay datos
de prueba y al terminar los borra y deja la configuración y la numeración como estaban.

Y caja, bancos y conciliación:

```bash
node apps/web/e2e/bancos-caja.cjs
```

Crea las oficinas `PRBI` (Tesorería, `hacienda.prueba`) y `PRBC` (Contaduría, `contador.prueba`) y
dos cuentas «PRUEBA-E2E». Tesorería configura una caja y dos conceptos, abre los libros, transfiere y
carga una comisión; abre la caja, cobra en efectivo y con cheque, anula un recibo, deposita y cierra
con un faltante; concilia la cuenta con un extracto pegado (pares automáticos e intereses desde el
renglón) y la cierra. Contaduría consulta sin operar y vincula cuentas patrimoniales y una partida
de recursos. Al terminar borra todo y restaura la configuración, la tolerancia, la numeración de
recibos y los vínculos de los tipos de movimiento.

Recaudación por canal (necesita `E2E_DB_URL` o la base en Docker, y un mes sin recaudación por
canal cargada):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/recaudacion.cjs
```

Con las mismas oficinas `PRBI` y `PRBC`, una cuenta «PRUEBA-E2E» y una conciliación abierta:
Tesorería agrega un canal que acredita el neto, pega un extracto con botón de pago (comisión e IVA)
y el canal nuevo, registra la recaudación de una vez, carga el bruto y revisa el listado de
comisiones del mes y su descarga. Contaduría consulta. Al terminar borra todo.

Tarjetas con cuenta puente (necesita `E2E_DB_URL` o la base en Docker, sin cobros ni liquidaciones
de tarjeta cargados y sin vínculos de la cuenta puente):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/tarjetas.cjs
```

Con las oficinas `PRBI` y `PRBC`, una cuenta «PRUEBA-E2E» con una acreditación de Mastercard ya
registrada y cuentas patrimoniales inventadas: Tesorería carga dos cobros del día y dos
liquidaciones (una mal sumada primero), ve el saldo del puente y las vincula con la acreditación;
Contaduría pasa los cobros al diario. Al terminar borra todo y deja la configuración como estaba.

Boletas de Rentas en la caja (necesita `E2E_DB_URL`; sin un concepto con código de boleta 03):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/caja-boletas.cjs
```

Con la oficina `PRBJ`: carga en Configuración el concepto con código 03 y un posnet, abre la caja,
lee dos boletas ficticias con el «lector» (escribe los 50 números y Enter) y las cobra en efectivo,
comprueba que no se cobran dos veces, cobra otra con tarjeta (pasa a Tarjetas) y un concepto a mano
por transferencia. Al terminar borra todo.

Aranceles de Rentas y su cobro en la caja (necesita `E2E_DB_URL`; sin rubros asignados):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/rentas-aranceles.cjs
```

Con las oficinas `PRBA`, `PRBB` y `PRBT` y una norma ficticia que ya rige: Rentas liquida dos aranceles,
otra oficina liquida y anula lo suyo desde el celular, y Tesorería cobra la primera por su número, una
sola vez; después, con el DNI, cada oficina ve lo que ya pagó. Al terminar borra todo.

Contribuyentes de Rentas (necesita `E2E_DB_URL` y `uv`; sin informes subidos):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/rentas-contribuyentes.cjs
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/rentas-registro.cjs
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/comercio.cjs
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/portal-comercio.cjs
```

Arma tres Excel ficticios con la forma de los reales, los sube, busca, abre un inmueble, revisa los
planes, comprueba quién entra y los borra. La de Comercio usa las oficinas `PRBR` y `PRBC`: comprueba que
comparten la ficha y qué ve y carga cada una. La del portal crea dos cuentas de comercio en el realm
`comercios`, lee sus correos en Mailpit (`E2E_CORREO_URL`, por defecto `http://localhost:8025`) y las cuentas
quedan en el Keycloak de desarrollo.

Colectores (necesita `E2E_DB_URL` o la base en Docker, sin vínculos de `colector:efectivo` ni de los
ramos):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/colectores.cjs
```

Tesorería da de alta un colector (un porcentaje fuera de rango se rechaza primero), carga una
rendición en efectivo y otra depositada en una cuenta «PRUEBA-E2E», revisa la comisión del período
y anula la depositada; Contaduría pasa la rendición en efectivo al diario. Al terminar borra todo.

Parte diario (necesita `E2E_DB_URL` o la base en Docker, sin vínculos de los ramos):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/parte.cjs
```

Con una cuenta «PRUEBA-E2E» y tres transferencias recibidas ya registradas: Tesorería carga el parte
del día, confirma dos créditos (falta uno) y después el tercero; Contaduría pasa el asiento al
diario. Al terminar borra todo.

Y los archivos del Banco San Juan y del sistema anterior:

```bash
node apps/web/e2e/extractos-banco.cjs
```

Tesorería abre el libro de una cuenta «PRUEBA-E2E», importa dos veces el libro banco en Excel
(`e2e/datos/libro-banco-prueba.xlsx`; la segunda no repite nada), crea la conciliación de octubre,
sube el resumen en PDF (`e2e/datos/resumen-banco-prueba.pdf`: dos quincenas y un renglón del 30/09)
y concilia sola. Los dos archivos son **ficticios**: copian el formato de los reales de octubre de
2026, que no se suben al repositorio. Se arman desde `tests/unit/test_bancos_resumen_pdf.py`.

Y Flota:

```bash
node apps/web/e2e/flota.cjs
```

Prepara por SQL las oficinas `PRBFL` («PRUEBA-E2E Flota», con `usuario.prueba`) y `PRBCO`
(«PRUEBA-E2E Consulta», con `contador.prueba`). El administrador elige las oficinas y el teléfono;
Flota agrega la sede «PRUEBA-E2E Corralón», da de alta la patente ficticia ZZ 901 EE (dos veces: no
se duplica), la confirma, carga una VTV vencida, una lectura y un pedido que después resuelve, importa
una planilla patrimonial CSV (con una fila mala), imprime el QR y abre la página pública sin sesión.
La oficina de consulta mira sin botones para operar. Al terminar borra todo y deja la configuración de
Flota como estaba.

Y Habilitaciones (necesita Mailpit):

```bash
node apps/web/e2e/habilitaciones.cjs
```

Prepara por SQL las oficinas `PRBHC` («PRUEBA-E2E Comercio», con `usuario.prueba`) y `PRBHQ`
(«PRUEBA-E2E Consulta hab», con `contador.prueba`). El administrador elige las oficinas; Comercio pega
calles y carga un rubro con requisito; un vecino ficticio pide la habilitación desde `/habilitacion`
con papeles PDF, recibe el enlace en Mailpit, adjunta lo que le piden; Comercio aprueba, emite la
provisoria, registra una inspección con observaciones y otra conforme con acta, otorga la definitiva y
registra un decreto con número 9xxxxx; se abre el certificado con QR y la verificación pública. La
oficina de consulta mira sin botones. Al terminar borra todo y deja la configuración como estaba.

Y las inspecciones, con el inspector sin señal:

```bash
node apps/web/e2e/inspecciones.cjs
```

Usa datos ficticios que borra al terminar. Comercio arma una ruta; el inspector baja los datos, se corta la
conexión, hace la visita con foto y firma, vuelve la conexión y se comprueba que llegó una sola vez. También
revisa la credencial y que otro usuario no pueda entrar. Los recorridos de Comercio, Habilitaciones e
Inspecciones comparten la configuración: correrlos de a uno.

`recorrido.cjs` recorre en un navegador real: página pública, protección del área privada, mostrar/ocultar
contraseña, ingreso de cada usuario de prueba, edición de la configuración (administrador), modo
lectura (usuario), pantalla "Sin acceso", salida, y la recuperación de contraseña completa leyendo
el correo en Mailpit (pide el enlace, verifica que la respuesta no revela si el correo existe, cambia
la contraseña, comprueba que el enlace no se puede reusar). Crea un usuario descartable para la
recuperación y lo borra al terminar. Solo acepta direcciones `localhost`. Usa Playwright, que no es
dependencia del proyecto: instalarlo aparte (`npx playwright@1 install chromium` y
`NODE_PATH` apuntando a esa instalación) o correrlo donde ya esté disponible. Las capturas quedan en
`apps/web/e2e/resultados/` (no se suben al repositorio).

Antenas (la empresa sube su planilla, completa datos, inspecciona, emite boletas y arma un plan; la caja
cobra; el administrador configura; computadora y celular):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/antenas.cjs
```

Usa `datos/torres-prueba.xlsx` (ficticia), copia la OTA 2027 en una norma que ya rige y al terminar borra todo. No
corre si la base ya tiene antenas. El mapa necesita `MAPA_IMAGENES_URL`; las imágenes las simula. Si el realm se importó
antes, faltan el rol `antenas` y el usuario `antenas.prueba`.

Correo de liquidaciones (necesita `E2E_DB_URL` o la base en Docker, y la API con
`MUNICIPAL_CIFRADO_CLAVE`):

```bash
E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/correo.cjs
```

No se conecta a ningún correo: el servidor es inventado y los correos de la bandeja se insertan en
la base. Tesorería configura el correo (contraseña cifrada), prueba la conexión (tiene que fallar),
baja un adjunto, descarta un correo y revisa otro. Al terminar borra todo y restaura la
configuración del correo.

### Correo de liquidaciones en desarrollo

La lectura usa IMAP con TLS (`imaplib` de la biblioteca estándar) y solo lee. Las pruebas usan un
buzón simulado (`imap.abrir_buzon` se reemplaza en `tests/integration/test_bancos_correo_db.py`).
Para probar contra un correo real, cargá sus datos en Tesorería → Configuración y usá «Probar
conexión» y «Leer ahora». La lectura diaria corre dentro de la API, cada minuto se fija si toca;
se prende con `MUNICIPAL_CORREO_LECTURA_PROGRAMADA=true` (en desarrollo, apagada). Con varios
procesos de la API no se lee dos veces (candado en la base).

## Variables de entorno

Todas llevan el prefijo `MUNICIPAL_`. Ver `apps/api/.env.example`.

| Variable | Para qué |
| --- | --- |
| `MUNICIPAL_ENVIRONMENT` | `dev`, `test`, `staging` o `prod`. En `prod` se oculta la documentación de la API |
| `MUNICIPAL_DEBUG` | Logs en nivel DEBUG |
| `MUNICIPAL_DATABASE_URL` | Conexión de la API (rol `municipal_app`) |
| `MUNICIPAL_DATABASE_MIGRATOR_URL` | Conexión de Alembic (rol `municipal_migrator`) |
| `MUNICIPAL_CORS_ORIGINS` | Orígenes del frontend permitidos, en formato JSON |
| `MUNICIPAL_MUNICIPIO_TIMEZONE` | Zona horaria del municipio |
| `MUNICIPAL_OIDC_ISSUER` | Realm del proveedor de identidad; la API valida que los tokens vengan de ahí |
| `MUNICIPAL_OIDC_AUDIENCE` | Audiencia que tienen que traer los tokens (`suite-municipal-api`) |
| `MUNICIPAL_OIDC_CLIENTE_ROLES` | Cliente de Keycloak cuyos roles dan acceso a suite-municipal |
| `MUNICIPAL_OIDC_JWKS_URL` | Opcional: dirección de las claves públicas, si no es la de Keycloak |
| `MUNICIPAL_WEB_URL` | URL pública del frontend; arma los enlaces que se mandan por correo |
| `MUNICIPAL_CORREO_MODO` | `smtp` o `desactivado` (por defecto) |
| `MUNICIPAL_CORREO_REMITENTE` | Remitente de los correos |
| `MUNICIPAL_SMTP_HOST` / `_PORT` / `_USUARIO` / `_PASSWORD` / `_STARTTLS` | Servidor de correo. En desarrollo, Mailpit (`localhost:1025`) |
| `MUNICIPAL_PROVEEDORES_ENLACE_DIAS` | Vigencia del enlace de seguimiento del proveedor (60) |
| `MUNICIPAL_PROVEEDORES_ARCHIVO_MAX_MB` | Tamaño máximo de cada papel adjunto (5) |
| `MUNICIPAL_FLOTA_FOTO_MAX_MB` | Tamaño máximo de cada foto o documento de Flota (10) |
| `MUNICIPAL_FLOTA_QR_BASE_URL` | Dirección que llevan los QR del parabrisas. Vacía: `MUNICIPAL_WEB_URL` + `/f`. Una vez impresos, no cambiarla |
| `MUNICIPAL_HABILITACIONES_ENLACE_DIAS` | Vigencia del enlace de seguimiento de la solicitud de habilitación (180) |
| `MUNICIPAL_HABILITACIONES_ARCHIVO_MAX_MB` | Tamaño máximo de cada papel o acta de Habilitaciones (8) |
| `MUNICIPAL_COMERCIO_OIDC_ISSUER` / `_JWKS_URL` / `_AUDIENCE` | Cuentas del portal del comercio (realm `comercios`). Sin emisor, el portal está apagado |
| `PORTAL_URL` / `PORTAL_OIDC_ISSUER` / `PORTAL_OIDC_CLIENT_ID` / `PORTAL_OIDC_CLIENT_SECRET` (web) | Dirección pública del portal y su cliente en Keycloak. Sin emisor, `/mi-cuenta` no existe |
| `MUNICIPAL_DERIVACIONES_CLAVE` | Clave con la que Riva+ manda reclamos a inspeccionar (secreta: solo en el `.env` del servidor). Vacía: el envío está apagado |
| `MUNICIPAL_RENTAS_ARCHIVO_MAX_MB` | Tamaño máximo de cada documento de un contribuyente, un inmueble o un comercio (10) |
| `MUNICIPAL_EXPEDIENTES_ARCHIVO_MAX_MB` | Tamaño máximo de cada archivo de una actuación (10). Hasta 10 archivos y 30 MB por actuación |
| `MUNICIPAL_IA_API_KEY` | Clave del servicio de IA del asistente de expedientes (secreta: solo en el `.env` del servidor, nunca en el código). Vacía: el asistente no responde |
| `MUNICIPAL_IA_BASE_URL` | Dirección del servicio, compatible con OpenAI (`https://api.deepseek.com`). Solo https, salvo `http://127.0.0.1:` o `http://localhost:` para un servicio falso local |
| `MUNICIPAL_IA_MODELO` | Modelo (`deepseek-chat`) |
| `MUNICIPAL_IA_TIMEOUT_SEGUNDOS` | Espera máxima de cada pedido (60) |
| `MUNICIPAL_CIFRADO_CLAVE` | Clave con la que se cifran las contraseñas guardadas desde la aplicación (la del correo de liquidaciones). Secreta: solo en el `.env` del servidor. Se genera con `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Si se pierde o se cambia, hay que volver a cargar la contraseña del correo. Vacía: no se pueden guardar contraseñas |
| `MUNICIPAL_CORREO_LECTURA_PROGRAMADA` | `true` prende la lectura diaria del correo de liquidaciones dentro de la API (por defecto `false`). La hora se elige en Tesorería → Configuración |
| `MUNICIPAL_CORREO_IMAP_TIMEOUT_SEGUNDOS` | Espera máxima de la conexión con el correo (30) |

## Migraciones

```bash
uv run alembic revision -m "descripcion"   # crear (escribir upgrade y downgrade a mano)
uv run alembic upgrade head                 # aplicar
uv run alembic downgrade -1                 # volver una atrás
```
