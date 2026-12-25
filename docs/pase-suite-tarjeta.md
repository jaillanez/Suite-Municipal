# Pase de datos desde suite-tarjeta

Cómo se copian a 1908 los datos reales que hoy están en suite-tarjeta. El plan completo, para
leer sin tecnicismos, está en el documento «Plan para pasar Flota y Habilitaciones de suite-tarjeta
a 1908». Esta página es la guía técnica para correrlo.

| Módulo | Estado | Programa |
|---|---|---|
| Flota | No se copia: en suite-tarjeta eran datos de ejemplo (Jorge, 15/12/2026) | — |
| Comercio municipal (habilitaciones, padrón, callejero, rutas e inspector) | Listo y ensayado con datos ficticios | `python -m municipal.pase habilitaciones` |
| Contabilidad (presupuesto) | Falta decidir: 1908 todavía no guarda todo lo que usa suite-tarjeta | — |

## Reglas

- **suite-tarjeta solo se lee.** La conexión se abre en modo solo lectura y, además, el día del
  pase se usa un usuario de base que solo puede leer. Los archivos se leen de la carpeta del
  volumen `contenido` montada en solo lectura.
- **Todo o nada.** Lo que se escribe en 1908 va en una sola transacción. Si hay un error, no queda
  nada a medias.
- **Ensayo por defecto.** Sin `--aplicar`, el programa copia, verifica, muestra el informe y
  deshace todo. Con `--aplicar` guarda, y solo si la verificación dio bien.
- **Se puede volver atrás.** Cada fila copiada queda anotada en `pase.registro` (migración 0039)
  con su lote. `deshacer` borra solo lo de ese lote y restaura la configuración y los
  correlativos que había antes.
- **Sin datos personales en el informe ni en el log:** solo cantidades y avisos con ids.
- No se copia dos veces lo mismo: si se corre de nuevo, lo ya copiado se saltea. **No es un pase por
  diferencias:** si una fila ya copiada cambió después en suite-tarjeta, el cambio no pasa. Volver a
  correrlo sirve solo para traer solicitudes nuevas, mientras en el origen nadie atienda las que ya
  pasaron. No pisa lo que Comercio ya cambió en 1908.
- `deshacer` se niega a borrar si en 1908 ya se trabajó sobre lo copiado.

## Qué se copia de Habilitaciones

| suite-tarjeta | 1908 (`habilitaciones.`) | Cómo |
|---|---|---|
| `parametro` `hab_*` | `configuracion` | Solo los que cambió Comercio. `hab_provisoria_antes_de_inspeccion` no existe en 1908: si vale «no», avisa |
| `config_texto` `decreto_plantilla` | `configuracion.plantilla_decreto` | Solo si Comercio la cambió (versión distinta de `v1`) y usa datos que 1908 conoce |
| `tipo_documento` | `documento_requerido` | Si ya hay uno con el mismo nombre, se usa ese |
| rubros de `requisito_rubro`, `solicitud` y `habilitacion` | `rubro` | Todos los usados, para que nada quede fuera de la lista |
| `requisito_rubro` | `requisito` | |
| `calle` y `calle_variante` (callejero) | `calle` y `calle_variante` | Nombre canónico sin repetir, con sus formas de escribirla y las que faltan confirmar |
| `solicitud` | `solicitud` | Número nuevo de 1908 por año. Calle + cardinal («Calle (Oeste)»). El código SOL-… sigue abriendo el seguimiento |
| `solicitud_documento` + archivo | `solicitud_archivo` | Bytes desde `contenido/solicitud/<solicitud>/<documento>`. Si hay dos del mismo tipo, queda vigente el último |
| `solicitud_evento` | `solicitud_historial` | Con el nombre de quien actuó. Se agrega una línea «Copiada de suite-tarjeta» |
| `habilitacion` | `habilitacion` | Mismo código HAB-… (el del QR). «vencida» y «caducada» se guardan con el estado anterior: 1908 las calcula por la fecha |
| — | `solicitud` de reemplazo | 1908 pide una solicitud por habilitación; si en suite-tarjeta no había, se crea una aprobada que lo dice |
| `habilitacion_evento` | `habilitacion_historial` | |
| eventos «Inspección conforme / no conforme» + `parada_ruta`/`relevamiento` | `inspeccion` | Inspector = quien hizo el relevamiento. Sin acta (en suite-tarjeta no había archivo) |
| `decreto` | `decreto` | Según Comercio no hay; si aparece alguno, se copia y avisa |
| `padron_comercio` (con sus notas, fotos y cambios) | `padron`, `padron_nota`, `padron_foto`, `padron_cambio` | Todo el padrón comercial. La marca de adhesión a la tarjeta no se copia |
| `prospecto` (comercios relevados) | `padron` con `posible_nuevo`, más `padron_nota` | Grupo «A investigar»: solo los que no son un comercio del padrón. Si dos relevados son la misma inscripción, el segundo queda como nota en esa ficha. Pasan nombre, rubro, domicilio, ubicación, contacto, redes, procedencia y horarios (como nota). No pasan el CUIT (era provisorio), las promociones ni el seguimiento de captación |
| Usuarios con visitas, rutas o credencial de inspector | `inspector` | Por correo verificado. Sin correo pasa sin usuario y avisa: hay que cargárselo en Comercio → Inspecciones → Inspectores |
| `relevamiento` y `relevamiento_foto` | `relevamiento` y `relevamiento_foto` | Solo visitas municipales, con sus fotos y firma. Las de adhesión quedan en Riva+ y se cuentan en los avisos |
| `ruta` y `parada_ruta` | `ruta` y `parada` | Solo `TipoRuta.HABILITACION`. Dos rutas abiertas del mismo inspector y día: si es futura, error; si ya pasó, se cierra y avisa |
| Paradas de reclamos | `derivacion` | Solo los reclamos que ya están en una ruta, sin datos de quien reclamó |
| Lista de control, oficina de descargo y horas sin señal | `item_control` y `configuracion` | |

**Código SOL-… viejo:** se guarda la huella (sha256) del texto en `codigo_hash`,
así que `/habilitacion/seguimiento/SOL-XXXX-XXXX` abre el trámite, y la página
`/habilitacion/seguimiento?codigo=…` acepta el código como lo tipee la persona. Vence a los
`--enlace-dias` del pase (180; el guion del servidor usa 365) y no se pierde cuando 1908 renueva el
enlace del correo al pedir papeles.

**Interpretaciones propias, a confirmar si Comercio objeta:** se cargan las calles del callejero
de suite-tarjeta (con eso la lista de calles deja de ser texto libre); el requisito «checklist» se
copia como texto igual que uno de «documento».

## Cómo correrlo

```bash
cd apps/api
# Destino: la base de 1908 con el rol migrador (MUNICIPAL_DATABASE_MIGRATOR_URL), ya en 0069.
export PASE_ORIGEN_URL='postgresql://<usuario_solo_lectura>@<host>/<copia_de_tarjeta>'

# 1. Ensayo (no guarda nada). Deja el informe en la carpeta indicada.
uv run python -m municipal.pase habilitaciones --archivos /ruta/al/contenido --informe /tmp/pase

# 2. Pase real (solo el día del pase, con autorización).
uv run python -m municipal.pase habilitaciones --archivos /ruta/al/contenido --informe /tmp/pase --aplicar

# 3. Si hay que volver atrás (el número de lote sale al final del informe).
uv run python -m municipal.pase deshacer --lote <id> --aplicar
```

El informe compara, tabla por tabla, cuántas filas hay en suite-tarjeta y cuántas quedaron en
1908. Además comprueba que cada código HAB y SOL abra lo mismo, y que cada archivo sea idéntico
byte a byte (sha256). Si algo no coincide, no se guarda.

## Ensayo con una copia armada desde las migraciones de suite-tarjeta

Sin datos reales. Se repitió el 25/12/2026 con suite-tarjeta `produccion` 30da9a99 (alembic `zb6a9c4432b2`),
1.708 comercios inventados y un usuario de solo lectura; antes, el 15/12/2026 con 0aa9371:

1. PostgreSQL 16 con PostGIS. Base `tarjeta_copia` con `infra/sql/00-extensions.sql` y
   `01-roles.sql` de suite-tarjeta, y `alembic upgrade head` de suite-tarjeta (no se cambia nada
   en ese repositorio).
2. Datos ficticios: `uv run python tests/pase/copia_ficticia.py <url> /tmp/contenido-ficticio`.
3. Ensayo, pase guardado, segunda corrida (no duplica) y `deshacer` (deja todo como estaba).

La prueba automática `tests/integration/test_pase_habilitaciones.py` repite lo mismo en cada CI,
con las tablas de suite-tarjeta copiadas tal cual en `tests/pase/tarjeta_minima.sql`.

El ensayo con la **copia real** de producción se hace en una máquina de prueba, con autorización,
antes del día del pase. Ahí se van a ver las cantidades reales y cuánto tarda.

La matriz de funciones, las reglas distintas, los enlaces y el plan de corte están en
[mudanza-comercio.md](mudanza-comercio.md).

## En el servidor

`infra/pruebas/pase-comercio.sh` hace todos los pasos: `preparar` (copias de seguridad y una copia
aislada de Riva+), `prueba` (pase completo dos veces sobre una copia de 1908), `ensayo` (sobre 1908,
sin guardar), `aplicar --autorizado` y `limpiar`. No se conecta a la base de Riva+ más que para
sacar la copia. No deja aplicar si la prueba o el ensayo no dieron bien. Los enlaces de seguimiento
viejos duran 365 días (`ENLACE_DIAS`). Las copias de seguridad tienen datos personales.

`prueba --sin-decretos` deja en Riva+ las habilitaciones que tienen decreto de allá, junto con su
solicitud, papeles, historial, inspección y decreto. El informe las cuenta en la columna
«Excluidas» y el control da: copiadas + ya existían + excluidas = en suite-tarjeta. `ensayo` y
`aplicar` usan la misma opción que la última `prueba`. Las visitas y paradas se copian igual, sin el
vínculo. Para traerlas después, se repite todo desde `preparar` sin la opción: entran esos trámites
y sus paradas se vuelven a unir.

El pase no copia los datos que carga `sembrar_demo_pantallas.py` de suite-tarjeta (habilitaciones
marcadas `demo-pantallas` y su ruta). El del 25/12/2026 los trajo antes de conocerse la marca:
`pase-comercio.sh quitar-ejemplos` hace una copia de 1908, los saca sobre esa copia y cuenta sobre
1908 sin guardar. Con `--autorizado`, si dio lo mismo, los borra de 1908. No toca nada más y, si
alguien ya trabajó sobre ellos, no borra nada.

## Solicitudes repetidas

Si una persona cargó el mismo trámite varias veces, Comercio abre la que tiene que quedar y usa
«Unificar repetidas». Solo ofrece las abiertas con el mismo DNI. Las otras no se borran: apuntan a la
que queda (`solicitud.unificada_en_id`), que muestra los papeles y el historial de todas, y sus códigos
y enlaces abren esa. «Separar», en la ficha de la repetida, lo deshace mientras la que quedó no esté
aprobada. No se manda correo. Otra corrida del pase no las vuelve a traer.

Desde el servidor, por código: `bash pase-comercio.sh unificar SOL-… SOL-…` hace una copia de la base,
prueba sobre esa copia y después sobre 1908 sin guardar; con `--autorizado` lo guarda. Si no son del
mismo titular, corta sin guardar. Solo muestra códigos, números y cantidades.

## Papeles sumados después del pase

Si el titular suma un papel en suite-tarjeta a una solicitud que ya pasó, otra corrida lo agrega a esa
misma solicitud, aunque esté unificada en otra. Reemplaza al anterior del mismo papel, que queda como
historial, salvo que en 1908 haya uno más nuevo. No cambia el estado que puso Comercio: lo anota en el
historial y el informe avisa para que se revise. Deshacer ese lote deja los papeles como estaban.
