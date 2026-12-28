# Arquitectura

## Decisiones

| Decisión | Motivo |
| --- | --- |
| Sistema separado de suite-tarjeta | Aislar la disponibilidad de tarjetas y del diario Riva+ |
| Monolito modular: una API, una base, un esquema por módulo | Volumen de un municipio; un solo despliegue; los módulos se pueden separar después |
| Mismo stack y versiones que suite-tarjeta | Portar presupuesto, flota y habilitaciones sin reescribirlos |
| Proveedor de identidad único (OIDC) para ambas suites | Un usuario y una baja para los dos sistemas. Keycloak, realm `rivadavia`, cliente `suite-municipal-web` |
| Mismo servidor que suite-tarjeta | Decisión del municipio; riesgo aceptado. Mitigación: contenedores con límites de CPU y memoria, bases separadas, despliegues independientes |
| Sin Redis ni colas por ahora | No hay un problema concreto que lo justifique |

## Módulos previstos

Base (identidad, roles, auditoría, configuración) → registro de proveedores → presupuesto → compras
y contrataciones → contabilidad → tesorería → flota y habilitaciones → migración desde suite-tarjeta.

## Capas

```
src/municipal/
  config.py                     configuración por variables de entorno
  main.py                       creación de la app y rutas de salud
  shared/domain/                reglas comunes sin dependencias: dinero, tiempo
  shared/infrastructure/        base de datos, tipos de columna, logs
  shared/api/                   errores uniformes
  modules/<modulo>/domain/      reglas del módulo, sin SQLAlchemy ni FastAPI
  modules/<modulo>/application/ casos de uso
  modules/<modulo>/infrastructure/ modelos y repositorios
  migrations/                   Alembic
```

## Auditoría

`auditoria.evento` registra usuario, instante, acción, entidad e identificador, más datos adicionales.
Es de solo agregado: el rol de la API solo tiene `SELECT` e `INSERT`, y un trigger rechaza `UPDATE`,
`DELETE` y `TRUNCATE` incluso para el dueño de la tabla. El evento se graba en la misma transacción
que la operación auditada.

## Base de datos

- Roles: `municipal_migrator` (DDL, Alembic) y `municipal_app` (API, sin DDL).
- Importes `NUMERIC(18, 2)`; instantes `timestamptz`.
- Identificadores UUID v7 generados en Python (ordenables por tiempo).

## Ingreso y permisos

- El login y la recuperación de contraseña los hace **Keycloak** (OIDC, código + PKCE). Ni la API ni
  el frontend ven contraseñas.
- El servidor de Next.js guarda los tokens en una cookie cifrada (A256GCM) y `httpOnly`; el
  navegador no puede leerlos. `src/proxy.ts` renueva el token antes de que venza. El ID token va en
  otra cookie (`/auth`), solo para cerrar la sesión de Keycloak sin pantalla de confirmación.
- La API valida cada token (firma con las claves públicas de Keycloak, emisor, audiencia
  `suite-municipal-api`, vencimiento) y toma los roles del cliente `suite-municipal-web`. Los roles de
  otras suites no dan acceso.
- Roles y permisos (`modules/identidad/domain/actor.py`): `usuario` → ingresar; `administrador` →
  ingresar, configurar y consultar todos los expedientes; `registro_proveedores` → ingresar y revisar el registro de proveedores; `contabilidad` → ingresar y
  mantener el plan de cuentas y los clasificadores (consultarlos solo requiere ingresar); `presupuesto` →
  ingresar y actuar como Hacienda en la preparación del presupuesto; `expedientes` → ingresar y actuar como
  Mesa de Entradas (carátulas, oficinas e integrantes, desarchivo); `antenas` → solo operar Antenas, sin
  `ingresar`: es para la empresa de afuera, y ninguna otra ruta le responde. La interfaz oculta lo que no corresponde, pero el control real es de la API.


### Cuentas de los comercios

- El portal (`/mi-cuenta`, comercio.rivadavia.gob.ar) usa otro realm, `comercios`: el comercio se registra solo y
  sus tokens no sirven en el sistema interno, ni al revés (otro emisor y otra audiencia). Cookies propias,
  limitadas a `/mi-cuenta`.
- La contraseña se elige recién después de confirmar el correo: nadie puede dejar armada una cuenta con el correo
  de otro. Por eso una solicitud de habilitación se muestra a la cuenta con el mismo correo.
- El CUIT no se verifica al presentar. La página nunca muestra lo que el municipio tiene cargado de ese CUIT.
- `infra/keycloak/armar_realm_comercios.py` arma los dos realms (desarrollo y servidor) y copia el tema `comercio`.
- Los recursos de la web salen de `/m1908/_next`: el sitio de Comercio ya usa `/_next`.
- Código: `modules/portal` junta lo de una cuenta; `modules/declaraciones` tiene la declaración jurada. Lo que
  siga (cotizaciones, compras y licitaciones) se suma a `modules/portal`, con la misma cuenta.

## Registro de proveedores

- Esquema `proveedores`: `documento_requerido` y `rubro` (configurables), `proveedor` (un CUIT, una
  fila), `proveedor_rubro` y `archivo` (papeles en la base, `bytea`; al reemplazar uno, el anterior
  queda como no vigente). La app no tiene permiso de `DELETE` salvo en `proveedor_rubro`.
- El proveedor **no tiene cuenta** (decisión del municipio, 02/12/2026). Presenta un formulario
  público y sigue el trámite con un enlace personal: se guarda solo el hash SHA-256 del token, vence
  y se reemplaza con cada correo.
- Presentar un CUIT ya registrado no cambia nada y avisa al correo registrado; la respuesta es la
  misma, para no revelar qué CUIT están inscriptos.
- Los papeles se validan por contenido (PDF, JPG, PNG), tamaño y vencimiento. Viajan en base64 desde
  el servidor de Next para no sumar dependencias para `multipart`.
- Los correos se mandan después del commit; si fallan, el trámite queda igual y el error va al log
  (sin destinatario).
- Los estados y pasos son una propuesta de esta etapa, aceptada para avanzar; se ajustan cuando el
  municipio confirme su circuito.


## Contabilidad: plan de cuentas y clasificadores

- Esquema `contabilidad`: `sector`, `objeto_gasto`, `partida` y `cuenta`. La app lee, crea y
  modifica; no borra (se da de baja).
- **Fuente de los datos cargados**: suite-tarjeta, rama `produccion`
  (`migrations/data/contable_ejecucion_2025_2026.csv`, presupuesto y ejecución oficiales 2025/2026):
  151 partidas de gastos con su asignación directa/compartida y sector, los 6 objetos del gasto y
  los 9 sectores. Copia en `migrations/data/partidas_gasto_2025_2026.csv` (sin importes: la
  ejecución histórica se trae con presupuesto).
- Estructura del código de partida, tal como aparece en esos datos: 11 dígitos, 1 = recursos,
  2 = gastos, los primeros 5 dígitos del gasto = objeto del gasto. La base lo controla con
  restricciones `CHECK`. Los nombres de los niveles intermedios no están en la fuente y no se
  inventaron. suite-tarjeta muestra el código de dos formas distintas; acá se usa `2-01-01-01-01-01`
  (coincide con el agrupamiento por objeto del gasto) y se aceptan ambas al escribirlo.
- **Recursos**: suite-tarjeta solo tiene algunos códigos agrupados por fuente, sin denominación
  oficial; no se cargaron. Se agregan desde la pantalla.
- En suite-tarjeta, «plan de cuentas» es la lista de partidas (`importar_partidas`, doc
  `estado-modulo-contable.md`); acá se muestra con ese nombre.
- **Cuentas patrimoniales** (tabla `cuenta`, para los asientos futuros): no existen en suite-tarjeta
  (revisadas todas las ramas en GitHub y la copia local). Quedan vacías; se carga a mano o se importa
  de un CSV (todo o nada, superiores primero, detecta repetidas, círculos y cuentas debajo de una
  imputable). Código y cuenta superior no se cambian después de crear la cuenta.
- Búsqueda de partidas sin distinguir tildes: se filtra en Python (son cientos de filas) para no
  depender de la extensión `unaccent`.

## Contabilidad: libro diario, mayor y balance de sumas y saldos

- Tablas `contabilidad.asiento`, `asiento_linea` y `numerador_asiento` (migración
  `0025_libro_diario`). Reglas en `contabilidad/domain/asientos.py`; casos de uso en
  `application/diario.py`; API en `api/diario.py` (`/api/v1/contabilidad/asientos`, `/mayor`,
  `/balance`, `/tesoreria/pendientes`, `/tesoreria/pasar`).
- Partida doble: dos líneas o más, cada una al Debe o al Haber (`CHECK` en la base), Debe = Haber,
  una cuenta no se repite del mismo lado. La línea apunta a una cuenta patrimonial imputable **o** a
  una partida (como los vínculos contables).
- Ejercicio = año calendario de la fecha; número correlativo por ejercicio con un contador
  bloqueado durante la transacción (igual que los expedientes). Se numera en el orden de registro.
- **Inmutable**: la aplicación (`municipal_app`) solo puede insertar líneas y asientos, y solo puede
  cambiar las columnas de anulación del asiento (permiso por columna). Anular = contraasiento
  (`origen = 'contraasiento'`, `anula_id`) con fecha de hoy (o la del original, si es posterior); el
  contraasiento no se anula.
- **Desde Tesorería**: `bancos.application.contable.propuestas()` arma los asientos propuestos del
  libro banco (ver «Asientos propuestos»). Al pasarlos se vuelven a armar en el servidor (no se
  toman del navegador); solo pasan los completos y balanceados, con la fecha del movimiento y
  `movimiento_id`. Índice único parcial: un movimiento tiene a lo sumo un asiento vigente. Si dos
  líneas van a la misma cuenta del mismo lado (por ejemplo, dos retenciones a una cuenta), se suman.
- Mayor: saldo anterior = todo lo registrado antes de «desde» (no hay cierre de ejercicio todavía).
  Saldo = Debe − Haber (positivo deudor). El balance agrupa por cuenta en el período.
- **Quién**: registra y anula la oficina de Contaduría (`gasto.configuracion.oficina_contaduria`);
  consultan Contaduría, Auditoría, el rol `contabilidad` y los administradores.
- Pendiente: cierre y apertura de ejercicio, asiento de refundición, asientos automáticos de
  presupuesto (preventiva, compromiso, devengado) y de caja.


## Preparación del presupuesto

Llevado desde suite-tarjeta (módulo de preparación del presupuesto), adaptado y sin copiar
pantallas. Código en `modules/presupuesto`; pantallas en `app/(privado)/presupuesto`.

- Esquema `presupuesto`: `ejecucion_historica`, `partida_sector` (sectores de cada partida
  compartida), `responsable`, `catalogo` (tipos, rubros, unidades y frecuencias), `ejercicio`,
  `necesidad`, `proyeccion_sector`, `proyeccion_linea` y `cierre`. En `cierre` la app solo puede leer
  y agregar (cada cierre es una versión guardada con su consolidado en JSON).
- **Datos cargados**: crédito vigente y ejecución 2025/2026 de las 151 partidas, del mismo archivo
  oficial de suite-tarjeta (`migrations/data/ejecucion_gastos_2025_2026.csv`; vigente 2026 total
  $ 36.475.747.610,00). Catálogos iniciales iguales a los de suite-tarjeta.
- **Quién es quién**: Hacienda = rol `presupuesto` de Keycloak. El responsable de un sector se
  habilita en la app con su correo (una persona, un sector). El correo solo cuenta si Keycloak lo
  marca como verificado (`email_verified`), para que nadie pueda hacerse pasar por responsable
  cambiando su correo.
- **Circuito**: Hacienda abre el ejercicio con una pauta (%). El sector carga necesidades
  (borrador → enviada → aprobada con partida, o devuelta con motivo). Cada sector tiene una
  proyección por partida: en las directas la base sugerida es el crédito vigente del año anterior
  más la pauta; en las compartidas no hay sugerido (la historia está consolidada) y el sector carga
  un monto propio justificado. A la base se suman las necesidades aprobadas. Al enviar, las bases
  quedan fijas. Hacienda aprueba o devuelve, ve el consolidado (por partida, sector y objeto del
  gasto), cierra (no se puede con proyecciones o necesidades sin revisar) y puede reabrir con
  motivo. Todo pasa por `auditoria.evento`.
- **Diferencias con suite-tarjeta, a propósito o pendientes**: aprobación en un solo nivel
  (suite-tarjeta tiene secretario y Hacienda); las compartidas arrancan habilitadas para los seis
  sectores del Ejecutivo y se cambian en Configuración. Todavía no están: tijera, simulación,
  ingresos y equilibrio, seguimiento de la ejecución, exportar a planilla o PDF, renglones y datos de
  obra, invitaciones y avisos.

## Expedientes y pases

Etapa 6 del circuito del expediente de compra. Código en `modules/expedientes`; pantallas en
`app/(privado)/expedientes`.

- Esquema `expedientes`: `oficina` (código y nombre), `integrante` (correo de la persona y su
  oficina; una persona puede estar en varias), `expediente`, `actuacion`, `adjunto` y `pase`. En
  `actuacion` y `adjunto` la app solo puede leer y agregar: lo que entra al expediente no se modifica
  ni se borra (lo controla la base, no solo la API).
- **Número** (pedido del 07/12/2026): lo da el sistema, correlativo por año y desde 1 cada 1 de
  enero (año según `America/Argentina/San_Juan`). Contador `expedientes.numerador` (una fila por
  año) tomado con `SELECT … FOR UPDATE` dentro de la misma transacción que crea el expediente: dos
  carátulas simultáneas reciben números distintos y, si una falla, el rollback devuelve el número
  (sin huecos). Un expediente anterior se registra con su número (`numero_automatico = false`); el
  automático lo saltea. Mesa de Entradas puede fijar el próximo número para seguir al sistema
  anterior. Número, letra y año siguen siendo únicos. La letra del número automático es la de la
  oficina iniciadora (`expedientes.oficina.letra`, migración 0026: hasta 6 letras, de entrada el
  código de cada oficina; la cambia Mesa de Entradas). Si una oficina no tiene (código con
  números), se escribe. Cambiarla no toca los expedientes ya registrados.
- **Dictado**: botón `Dictado` (Web Speech API del navegador, `es-AR`, una frase por vez). Sin
  dependencias ni servicios nuevos; si el navegador no la trae o la página no es https, el botón no
  se muestra. El audio lo procesa el proveedor del navegador (Google o Apple). Un expediente que ya viene en papel se
  registra con sus fojas, y la foliatura sigue desde ahí.
- **Quién es quién**: Mesa de Entradas = rol `expedientes` de Keycloak. El resto actúa por su oficina:
  Mesa de Entradas suma a cada persona con su correo, que solo cuenta si Keycloak lo marca como
  verificado (igual que los responsables del presupuesto).
- **Circuito**: solo la oficina que tiene el expediente agrega actuaciones (con PDF/JPG/PNG, el tipo
  se controla por el contenido del archivo), da pase o archiva. Cada actuación toma folios
  consecutivos. El pase deja el expediente «en pase» hasta que la oficina de destino lo recibe (a lo
  sumo un pase pendiente, por índice único). Un pase equivocado lo anula la oficina que lo dio o Mesa
  de Entradas, con motivo; la providencia queda con su foja. Desarchiva solo Mesa de Entradas. Cada
  acción bloquea el expediente (`FOR UPDATE`) y queda en `auditoria.evento`.
- **Quién ve qué** (confirmado por el municipio el 02/12/2026): Mesa de Entradas y los
  administradores (rol `administrador`, permiso `consultar_expedientes`) ven y buscan todos, con su
  estado; el administrador solo consulta, no actúa. Cada integrante ve los que pasaron por sus
  oficinas (iniciadora, actual, o un pase desde o hacia ella); un expediente ajeno responde «no
  existe». Quien no integra ninguna oficina ni tiene esos roles no participa.
- **Oficinas iniciales**: las 10 que aparecen en el expediente 8192-D-2026 (Intendencia, Secretaría de
  Gobierno, Secretaría de Hacienda, Dirección de Compras, Oficina de Suministro, Contaduría,
  Auditoría Municipal, Asesoría Letrada, Tesorería Municipal y Dirección de Educación, Empleo y
  Juventud). Mesa de Entradas las corrige y agrega las que falten.

## Compras: pedido, presupuestos y cuadro comparativo

Etapa 7 del circuito del expediente de compra. Código en `modules/compras`; pantallas en
`app/(privado)/compras` y la sección «Pedido de compra» del expediente.

- Esquema `compras`: `configuracion` (una fila: oficina de Compras y máximo de presupuestos por
  cuadro, por defecto `COMP` y 6), `articulo` (catálogo con código único), `numerador` (último
  número de pedido por año), `pedido` (uno por expediente), `pedido_item`, `presupuesto` (con una
  copia del CUIT y el nombre del proveedor al cargarlo) y `precio` (presupuesto × ítem).
- **Número de pedido**: lo da suite-municipal, correlativo por año, con el numerador bloqueado
  (`FOR UPDATE`) para que dos pedidos simultáneos no repitan número.
- **Estados**: `borrador` → `confirmado` → `adjudicado`; reabrir vuelve a `confirmado`. Arma y
  confirma el pedido la oficina que tiene el expediente; al confirmar se agrega como actuación
  foliada («Pedido n.º X/AAAA. Se solicita: …»). Cotiza, adjudica y reabre solo la oficina de
  Compras configurada, y solo mientras el expediente está en esa oficina (recibido).
- **Montos**: cantidades `NUMERIC(14,3)`, precio unitario `NUMERIC(18,4)` (como el cuadro real) e
  importe de cada línea redondeado a centavos (mitad hacia arriba). Se aceptan números con coma
  decimal y puntos de miles («1.800,50»).
- **Reglas**: solo cotizan proveedores inscriptos (se vuelve a controlar al adjudicar); un proveedor
  una vez por pedido; fecha del presupuesto no futura. Cada ítem se adjudica al menor precio salvo
  que se elija otro presupuesto con motivo (mínimo 10 caracteres). Al adjudicar, el cuadro con el
  total por proveedor se agrega al expediente; reabrir exige motivo y deja una constancia sin fojas.
- **Quién ve qué**: los pedidos siguen la visibilidad del expediente (cada oficina, los que pasaron
  por ella; Mesa de Entradas y administradores, todos, el administrador sin actuar). La
  configuración la cambian los administradores; el catálogo de artículos, Compras o un
  administrador.
- **Pedido de precios** (`application/cotizacion.py`): `solicitud` (plazo y condiciones, una por
  pedido), `invitacion` (proveedor, hash del enlace, respuesta) y `presupuesto_archivo` (el original).
  El plazo que se carga en la pantalla es hora local; se guarda como instante.
- **Precios cerrados**: lo que carga el proveedor con su enlace es un `presupuesto` con
  `origen = 'proveedor'`. `servicio._presupuestos` lo deja afuera mientras corre el plazo; de ahí leen
  el pedido, el cuadro, los archivos y la adjudicación. Tampoco va el precio a la auditoría ni lo
  devuelve el enlace. Quien administra la base puede verlo: no está cifrado.
- **Enlace personal** `/cotizar/<token>`: solo se guarda el hash; deja de servir al generar otro. La
  parte pública (`/api/v1/publico/cotizaciones`) no muestra el valor estimado, la justificación ni las
  observaciones. El registro de accesos de la API tapa los enlaces personales.
- **Correo**: además de `MUNICIPAL_CORREO_MODO`, hace falta `configuracion.invitar_por_correo`
  (apagado de entrada; lo prende un administrador).
- **Renglón desierto** (`pedido_item.desierto`): solo si nadie lo cotizó; reabrir el cuadro lo limpia.
- **Tipos de contratación** (`domain/contratacion.py`, `application/contratacion.py`, migración
  `0055_tipos_contratacion`): la lista es la misma `gasto.forma_contratacion` de la preventiva.
  `tipo_regla` guarda los valores por tipo y fecha «rigen desde»; `contratacion`, el tipo elegido en
  cada pedido, con el motivo si no es el sugerido. Rige la versión vigente el día de la elección.
  La preventiva tiene que llevar el tipo que eligió Compras.
- **Controles**: con algún tope cargado, adjudicar exige tipo; lo que no se cumple pide un motivo o, si
  `tipo_regla.impide_adjudicar`, no deja (migración `0057_reglas_adaptables`, que suma también
  `tipo_regla.norma`). Sin topes no se controla nada. No hay importes precargados.
- **Pliegos** (`pliego`): archivo con SHA-256 y constancia en el expediente. Obligatorio antes de pedir
  precios si el tipo lo lleva; después solo se agregan aclaraciones. El proveedor lo baja con su token.
- **Garantías** (`garantia`): de oferta o cumplimiento; las registra y devuelve Compras aunque el
  expediente esté en otra oficina.
- **Pedidos parecidos**: misma oficina y mismo rubro o artículo en `configuracion.dias_repetidos` días.
  Solo entre pedidos que la persona puede ver.
- **Informes** (`domain/informes.py`, `application/informes.py`, `api/informes.py`, migración
  `0056_compras_informes`): gasto, demoras, ficha del proveedor y último precio pagado se calculan al
  consultar, sin tablas propias, y solo con los expedientes que la persona puede ver. La migración suma
  `configuracion.aviso_suba_pct` y `gasto.orden_compra.entregar_antes` (opcional; las órdenes
  anteriores quedan sin medir).
- **Excel**: `shared/domain/excel.py` arma los .xlsx; lo usan los informes y el libro banco.
- Pendiente de la norma 3322/2022: cargar los valores desde Configuración.

## Gasto: preventiva, intervenciones y decreto

Etapa 8 del circuito del expediente de compra. Código en `modules/gasto`; pantallas en
`app/(privado)/gasto` y la sección «Autorización del gasto» del pedido adjudicado.

- Esquema `gasto`: `configuracion` (una fila: qué oficina hace cada paso; por defecto `CONT`,
  `SHAC`, `AUD`, `LEG` e `INT`), `forma_contratacion`, `numerador` (por tipo y año: preventiva e
  intervención), `afectado_previo` (por partida y año), `preventiva`, `linea_preventiva` (partida,
  saldo al emitir e importe), `intervencion`, `dictamen` y `decreto`. Líneas, intervenciones,
  dictámenes y decretos solo se insertan (no se modifican ni se borran).
- **Pasos**: preventiva (Contaduría) → factibilidad financiera (Hacienda) → intervención
  preventiva (Auditoría) → dictamen (Asesoría Letrada) → decreto (Intendencia). Cada paso lo hace
  la oficina configurada mientras tiene el expediente recibido, y se agrega como actuación foliada.
  La factibilidad admite 0 fojas porque va sobre la hoja de la preventiva. Una intervención
  observada vuelve el trámite a Auditoría; un dictamen «no corresponde» deja el paso en Asesoría.
- **Saldo de la partida**: crédito vigente del año (`presupuesto.ejecucion_historica`) − lo
  afectado antes del sistema (lo carga Contaduría) − preventivas vigentes. Se controla con un
  bloqueo por partida (`pg_advisory_xact_lock`) para que dos preventivas simultáneas no pasen el
  saldo. Las líneas tienen que sumar exactamente el total adjudicado del pedido.
- **Numeración**: preventivas e intervenciones correlativas por año; Contaduría y Auditoría pueden
  fijar el próximo número para seguir la numeración que usan hoy (nunca por debajo de uno ya usado).
  El número de decreto lo escribe Intendencia (lo da el registro de decretos).
- **Anulación**: Contaduría anula con motivo antes del decreto; libera el saldo y deja una
  constancia sin fojas. Compras no puede reabrir un cuadro con preventiva vigente.
- La «Cuenta 617301-0032 RIVADAVIA CAPACITA» de la
  preventiva real es el código de la partida en el sistema contable actual: no se registra aparte.

## Gasto: orden de compra, entregas, facturas y compromiso

Después del decreto. Código en `modules/gasto` (`domain/orden_compra.py`, `domain/recepcion.py`,
`application/recepcion.py`); pantalla: sección «Orden de compra, entregas y compromiso» del pedido.
Migraciones `0010_recepcion` y `0053_orden_compra`.

- **Tablas** en `gasto`: `orden_compra` (una vigente por proveedor y preventiva, numeración propia por
  año), `orden_compra_linea` (copia de lo adjudicado), `orden_compra_vencimiento` (meses de un servicio),
  `remito` y `remito_linea` (aceptado, rechazado y motivo), `factura` y `factura_linea`, `compromiso`
  (varios por preventiva) y `compromiso_linea` (una factura está en un solo compromiso). Nada se
  borra: se anula con motivo.
- **Quién**: Compras hace la orden y agrega la factura; Suministro registra las entregas; Contaduría
  emite el compromiso. Siempre con el expediente recibido en su oficina y como actuación foliada.
- **Reglas**: no se recibe más de lo pedido y lo rechazado sigue pendiente. La factura cubre una o más
  entregas y tiene que coincidir en cantidad, precio unitario y total; el último tramo de cada
  renglón se lleva los centavos del redondeo. El compromiso toma lo facturado sin comprometer y la suma nunca
  pasa la preventiva. Un servicio mensual (2 a 60 meses) exige que la cantidad se divida justo.
- **Etapas**: `etapa_actual` dice qué falta y `asistente.domain.circuito.combinar` la junta con la de
  Tesorería: primero avanza lo ya entregado, después se espera el resto.
- **Datos anteriores**: la migración crea la orden de las compras que ya tenían remito.
- **Límites**: cerrar una orden con menos de lo pedido no libera la preventiva; un servicio que cruza
  de año no se reparte entre ejercicios.

## Tesorería: orden de pago, intervención concomitante y pago

Etapas 10 y 11 del circuito, después del compromiso. Código en `modules/tesoreria`; pantallas en
`app/(privado)/tesoreria` y la sección «Orden de pago y pago» del pedido. Migración `0011_tesoreria`.

- Cada compromiso tiene su orden de pago. Con más de uno, la API pide `compromiso_id` para no actuar sobre
  otro (`GET /tesoreria/pedidos/{id}?compromiso=` elige cuál se ve).
- Esquema `tesoreria`: `configuracion` (oficina de Tesorería, por defecto `TES`; CUIT e inscripción
  del municipio como agente de retención), `numerador` (orden de pago y certificado, por año),
  `cuenta` (cuentas del municipio), `tipo_retencion` (nombre, organismo y estado) con sus
  versiones en `retencion_version` (ver «Retenciones por vigencia»),
  `orden_pago` y `linea_orden` (una por factura del compromiso, con cheque o transferencia),
  `pago` (uno vigente por línea; neto = importe − retenciones, controlado en la base) y `retencion`
  (copia los parámetros del tipo al momento del pago; certificado numerado si el importe es mayor a
  cero).
- La intervención concomitante usa la tabla `gasto.intervencion` con `caracter = 'concomitante'` y
  `orden_pago_id`, y la misma numeración que la preventiva.
- **Quién**: Contaduría emite y anula la orden; Auditoría interviene; Tesorería paga, anula pagos y
  agrega recibos. Siempre con el expediente recibido en su oficina y como actuación foliada.
- **Retención sugerida**: según la regla de la versión vigente para su concepto y la condición del
  proveedor (ver «Reglas por concepto y condición»), entre 0 y la base del pago. Se calcula con un bloqueo por
  proveedor (`pg_advisory_xact_lock`) para que dos pagos simultáneos no se pisen. Un importe distinto
  del sugerido exige motivo y queda registrado.
- El CUIT del agente no va al registro de eventos ni a los logs.
- **Retenciones por vigencia** (migración `0019_retenciones_vigencias`, 07/12/2026): la alícuota,
  el mínimo mensual, la base de cálculo (`total`, `sin_iva` o `iva`) y la norma están en
  `retencion_version`, con `desde` y `hasta` (vacío = sin fin). Reglas en
  `tesoreria/domain/reglas.py` y servicio en `tesoreria/application/retenciones.py`:
  - Agregar una versión desde una fecha cierra la última el día anterior (bloqueo `FOR UPDATE` de
    la retención para que dos cambios no se superpongan). Dos versiones nunca valen el mismo día.
  - Una versión usada en pagos no cambia alícuota, mínimo, base ni inicio; su fin no puede dejar
    afuera sus pagos. Sin uso, se corrige o se borra.
  - El pago busca la versión vigente a su fecha; `retencion` guarda `version_id`, `base_calculo` y
    copia alícuota y mínimo. Si una versión vigente usa `sin_iva` o `iva`, el pago exige
    `importe_sin_iva` (se guarda en `pago`) y el acumulado del mes se suma en esa base.
  - `GET /pedidos/{id}/lineas/{linea}/retenciones?fecha=…&importe_sin_iva=…` recalcula para otra
    fecha sin guardar nada.
  - Historial: los eventos `tesoreria.retencion.*` de `auditoria.evento`
    (`GET /retenciones/tipos/{id}/historial`).
  - Ven (sin cambiar) Tesorería, Contaduría, Auditoría y administradores; cambian Tesorería o un
    administrador.
  - La migración crea una versión por retención existente, base «total», desde el primer pago que
    la usó o el día en que se cargó, y vincula las retenciones ya practicadas.
- **Reglas por concepto y condición** (migración `0020_retenciones_reglas`, 07/12/2026), tomado de
  la estructura de la RG 830 de ARCA, Anexo VIII (conceptos con código de régimen, alícuota para
  inscriptos y no inscriptos, monto no sujeto mensual, escalas e importe mínimo de retención). No
  se cargó ningún valor real: los carga Tesorería.
  - Tablas: `retencion_concepto` (código y nombre) y `retencion_condicion` por retención;
    `retencion_regla` por versión × concepto × condición (`modo` = `alicuota`, `escala` o
    `no_retiene`; alícuota; `minimo_no_sujeto` mensual; `minimo_retencion`; `tope` por pago;
    `base`); `retencion_tramo` (desde, hasta, fijo, porcentaje); `proveedor_retencion` (ficha:
    condición y concepto habitual del proveedor en cada retención); `retencion_exclusion`
    (certificado de exclusión: número, porcentaje, desde/hasta). La base pasó de la versión a la
    regla. La migración crea un concepto y una condición «General» por retención y una regla por
    versión con los valores que tenía.
  - Cálculo (`tesoreria/domain/reglas_retencion.py`, sin SQLAlchemy): sujeto = acumulado del mes
    (mismo proveedor, retención y concepto, con este pago) − no sujeto; impuesto del mes por
    alícuota o escala; menos lo ya retenido en el mes; menos el % del certificado de exclusión
    vigente; tope; cero si no llega al mínimo de retención; entre 0 y la base. El texto de la cuenta
    queda en `retencion.detalle` y en el certificado.
  - Al pagar, el concepto y la condición salen de lo elegido en el diálogo, si no de la ficha del
    proveedor, si no de la única opción. Si falta alguno o no hay regla para esa combinación, el
    pago no se registra. Una versión sin reglas equivale a «sin vigencia» (no se retiene y se
    avisa). Una versión nueva copia las reglas de la última; las reglas de una versión usada no
    cambian.
  - `retencion` guarda concepto, condición, modo, alícuota (vacía si es escala), monto no sujeto,
    mínimo, tope, % de exclusión y el detalle.
  - API: `…/retenciones/tipos/{id}/conceptos|condiciones`, `PUT …/versiones/{v}/reglas`,
    `DELETE …/reglas/{r}`, `GET /retenciones/proveedores?buscar=`, `PUT
    …/proveedores/{p}/fichas/{tipo}`, `POST|DELETE …/proveedores/{p}/exclusiones`; el cálculo
    acepta `eleccion=retención:concepto:condición`.
- **Pago por pago, base mínima y umbral** (migración `0021_retenciones_umbral`, 08/12/2026): la
  regla (y su copia en `retencion`) suma `acumula` (falso = cada pago por separado, sin restar lo
  retenido antes), `base_minima` por pago (si la base no la alcanza, no se retiene) y
  `umbral_mensual` (no se retiene mientras lo pagado en el mes no lo supere; superado, se retiene
  sobre todo el pago).
- **Valores de la normativa** (migración `0022_retenciones_normativa`, 08/12/2026): carga
  «Ingresos Brutos (DGR San Juan)» (Res. 1460-DGR-2002 y mod.; pago por pago, sin IVA, base mínima
  1.700 UT × $ 100 = $ 170.000; local / Convenio Multilateral 1 % / sin constancia el triple /
  exento), «Ganancias (ARCA)» (RG 830 Anexo VIII con montos RG 5423; conceptos 78, 94, 119, 25, 95,
  30, 31 y 32; escalas; mínimo $ 240) y «SUSS (ARCA)» (RG 2682, 1556 y 1769; queda **apagada**
  porque el balance del municipio solo muestra retenciones de IIBB y Ganancias). Las fuentes y lo
  no verificado quedan en las observaciones de cada versión. No toca retenciones con el mismo
  nombre; al volver atrás borra solo las que no se usaron. Las pruebas apagan las retenciones
  reales mientras corren y las vuelven a prender.
- Pendiente: IVA (solo si ARCA designó al municipio agente), Adicional Lote Hogar (sin norma
  vigente encontrada) y el «pagado» de la ejecución presupuestaria.

## Bancos, caja y conciliación bancaria

Código en `modules/bancos` y `modules/caja`; pantallas en `app/(privado)/tesoreria` (pestañas Caja,
Bancos y Conciliaciones). Migraciones `0012_bancos` y `0013_caja`.

- Esquema `bancos`: `configuracion` (días de tolerancia y diferencia máxima de las parejas casi
  iguales), `libro` (una fila por cuenta de
  `tesoreria.cuenta`: fecha de inicio y saldo del banco al comenzar ese día), `movimiento` (importe
  siempre positivo con sentido; origen manual, pago, caja, extracto o transferencia; los de pago y
  caja apuntan a su origen con índice único), `extracto` (período, saldos, foto al cerrar),
  `renglon` (importe con signo, vínculo único a un movimiento) y `extracto_pendiente` (partidas
  pendientes guardadas al cerrar).
- Esquema `caja`: `caja`, `concepto`, `numerador` (recibo por año), `sesion` (una abierta por caja y
  una por caja y día), `cobro` y `cobro_linea`, `deposito`.
- `PUT /conciliaciones/{id}/saldo-libro` corrige el saldo del libro al cierre del período moviendo el
  saldo inicial del libro (evento `bancos.libro.saldo_corregido`, con motivo); no se puede con una
  conciliación cerrada.
- El saldo inicial es el del **banco**; los cheques emitidos antes y no debitados se cargan como
  «cheque emitido antes del sistema». Así la primera conciliación cierra.
- Conciliación: saldo del libro − ingresos pendientes + egresos pendientes = saldo del extracto, y
  saldo inicial + renglones = saldo final. Cierra solo con todo conciliado y diferencia cero. Las
  conciliaciones se encadenan: la nueva empieza con el saldo final de la anterior. Una cuenta puede
  tener varias abiertas (migración `0054_conciliaciones_abiertas`), sin superponerse, y se cierran
  en orden. Con un período anterior abierto, lo automático de este no toma movimientos de esas
  fechas (`_del_periodo`); lo elegido a mano queda pendiente en el anterior
  (`_conciliados_despues`). No se
  cargan ni anulan movimientos con fecha dentro de un período ya conciliado.
- La conciliación es un **grupo** (`bancos.grupo`, migración `0014_conciliacion_grupos`): uno o
  más renglones con uno o más movimientos (nunca varios con varios) que suman exactamente lo mismo.
  Renglón y movimiento llevan `grupo_id`; desconciliar borra el grupo y libera todo.
- Automática: primero pares (mismo importe con signo y fechas a no más de la tolerancia; si hay más
  de un candidato y el comprobante no lo resuelve, no se aparea), después agrupamientos de hasta 4
  partes entre no más de 25 candidatos, solo si hay una única combinación posible.
- «Conciliar automáticamente» (`conciliar_automatico`) hace en una transacción: pares y grupos,
  comisiones e IVA de los canales (`_registrar_canales(solo_comisiones=True)`) y parejas casi
  iguales. Si el libro viene del sistema anterior (`_comisiones_en_libro_anterior`), las comisiones
  no se registran, porque ese libro las trae juntas más tarde («Comisiones Bancarias»): van a un
  grupo por período con `diferencia` y sin `canal_id` (`_comisiones_del_mes`), que se arrastra en
  `diferencias_canal` hasta compensarse. La pantalla usa solo ese botón; las rutas `registrar-comisiones` y `casi-iguales`
  siguen en la API.
- Grupos con **especie** (migración `0061_cobros_armados`, `bancos.grupo.especie`), lo que no es un
  renglón contra un movimiento:
  - `anulacion`: un movimiento del libro y su anulación, sin renglones (`domain/anulaciones.py`:
    mismo importe y expediente; el comprobante desempata).
  - `cobro`: un cobro con depósitos de varios períodos (`domain/cobros_armados.py`). Hay un grupo por
    conciliación, unidos por `cobro_id`; las diferencias de cada uno se compensan entre sí. Los
    depósitos anteriores al libro se guardan en `bancos.deposito_anterior`: no son renglones ni
    cambian saldos. Solo para canales que acreditan el total y tienen dos o más `tasas_comision`.
  - `repetido`: un cobro cargado dos veces; su diferencia es todo el importe y va a Diferencias.
  - Volver atrás la 0061 pide deshacer antes estos grupos: se niega si queda alguno.
- Sugerencias (`domain/sugerencias.py`, sin migración): `GET …/sugerencias` arma los pasos para cerrar y no
  guarda nada; la pantalla usa las acciones existentes. No interviene el asistente de IA.
- Planilla de Tesorería (`domain/planilla_conciliacion.py`, sin migración): `POST …/planilla` lee el Excel y
  dice qué se puede conciliar, sin guardar; `POST …/planilla/conciliar` lo vuelve a leer y concilia los
  cobros elegidos con los mismos grupos (`cobro`, o la comisión del canal en el período del depósito).
- Parejas casi iguales (migración `0049_conciliacion_canal`, `proponer_casi_iguales`): mismo día y
  signo, diferencia hasta `configuracion.tolerancia_importe`, sin dudas en ningún lado; al
  conciliar se agrega un movimiento `ajuste_ingreso`/`ajuste_egreso` (origen extracto) al grupo, que
  se anula si se desconcilia.
- Pistas (`_pistas`, en el detalle): para cada renglón suelto, el movimiento libre más parecido
  (mismo signo, 0 < diferencia ≤ tolerancia de importe, fechas dentro de la tolerancia de días),
  y lo mismo para cada movimiento pendiente (`pistas_libro`); `POST /con-ajuste` concilia esa
  pareja con su ajuste. Por canal con `frases_libro`, el total del banco y del libro de cada día
  (`DiaCanal`); `POST /canales/{id}?fecha=` concilia solo ese día y `POST /canales/{id}/elegidos`
  los lotes y cobros marcados en «Ver el día» (grupo de canal con su diferencia). El detalle trae
  `canal_libro` (canal de cada cobro pendiente) y `liquidaciones` (las últimas 10 de la bandeja
  por canal, buscando el nombre del canal en la carpeta o el asunto).
- Canal por el total del mes o del día: `canal.frases_libro` reconoce los cobros del libro; el grupo lleva
  `canal_id` y `diferencia` (libro − banco) y es la única excepción a «nunca varios con varios». El
  resumen resta la suma acumulada de esas diferencias de la cuenta hasta el período
  (`extracto.diferencias_canal` la guarda al cerrar). Si el período tiene movimientos importados
  del sistema anterior, «Registrar recaudación» se rechaza (duplicaría los cobros).
- Sumas dentro del canal: después de los pares y grupos de toda la cuenta, `_exactos_por_canal` repite
  la búsqueda solo entre los cobros de cada canal, con la tolerancia configurada y hasta 10 días. En
  la cuenta entera hay más de 25 candidatos por fecha y no se prueban sumas. En la pantalla,
  `proponerCombinacion` elige lo que «Ver el día» deja marcado; la suma aproximada nunca se marca
  sola: con los datos de 2026, importes al azar encuentran una a menos de $ 1.000 casi siempre.
- Comisión debitada junto a su depósito (migración `0060_comision_debitada`): `canal.tasas_comision`
  (sin IVA, solo si acredita el bruto). `domain/comision_lotes.py` busca, por día y canal, el depósito
  o el tramo de comprobantes consecutivos que da el porcentaje, con $ 0,50 de margen y solo sin
  dudas. Se calcula al leer: no guarda nada, no concilia y no toca el libro.
- Comisión por empresa (migración `0058_comision_por_canal`): `canal.porcentaje` (con IVA, solo si
  acredita el neto; vacío = varía o no se sabe) y `grupo.es_comision` (la `diferencia` del grupo es
  la comisión). `aparear_por_porcentaje` junta acreditación y cobro uno con uno, sin otro candidato,
  a no más de 10 días y con un margen de $ 1 o 0,005 % de lo cobrado (la empresa redondea cobro por
  cobro; `coincideComision` repite la regla en la pantalla). `GET /comisiones` suma los grupos por el
  mes del cobro en el libro y, si ese libro es importado, los compara con sus «Comisiones
  Bancarias» (`control`, `cargadas`), sin crear movimientos.
- Lectura del extracto (`bancos/domain/reglas.leer_extracto` y `planilla.leer_xlsx`): busca la fila
  de títulos en las primeras 40, saltea saldos y totales sueltos, y si hay columna «Saldo» controla
  que cada saldo sea el anterior más el importe (si no, no carga nada). El Excel se lee con la
  biblioteca estándar (ZIP + XML), sin dependencias nuevas, con límites de tamaño.
- Sugerencias por el concepto del banco (`sugerir_tipo`, `transferencia_propia`): solo preseleccionan
  el tipo en el formulario o avisan; Tesorería decide. Transferencia propia: el detalle trae el CUIT
  del municipio (`tesoreria.configuracion.cuit_agente`) y el concepto es de transferencia.
- **Resumen en PDF del Banco San Juan** (`domain/pdf.py` y `domain/resumen_banco.py`): el texto se
  saca con `pypdf` respetando columnas; se reconocen «Periodo del … al …», la cuenta, «SALDO DEL
  PERIODO ANTERIOR», cada movimiento con su saldo (el signo sale de si el saldo sube o baja; si no
  cierra, no se carga nada), la línea de detalle debajo y el saldo al cierre. Un PDF puede traer
  varios resúmenes (quincenas): se toman los del período de la conciliación, encadenados, y sus
  saldos tienen que coincidir con los de la conciliación. Límites: 20 MB, 400 hojas, sin cifrado.
  Se aceptan renglones hasta la tolerancia de días antes del período (el banco pone el 30/09 en el
  resumen de octubre).
- **Resumen en PDF del BBVA** (`domain/resumen_bbva.py`): ese PDF no se puede sacar por columnas,
  así que se usa el texto plano (`texto_pdf(..., columnas=False)`). Si el texto por columnas no es
  del San Juan y el plano dice «BBVA» y «Movimientos en cuentas», se lee como BBVA: por cada cuenta,
  «SALDO ANTERIOR», los movimientos (día/mes, origen D o C, concepto, importe con signo y saldo) y
  «SALDO AL dd DE MES». El año sale del final de la conciliación. Si trae varias cuentas, se toma la
  de la conciliación.
- **Resumen en PDF del Santander** (`domain/resumen_santander.py`): también sale del texto plano, si
  dice «Banco Santander» y «Fecha Comprobante Movimiento». Cada movimiento puede ocupar varios
  renglones (fecha, comprobante, concepto, detalle, importe y saldo); el signo sale del saldo, que
  puede ser deudor («-$ 50,00»). Si trae varias cuentas, se toma la de la conciliación. Período y
  saldos se controlan igual que en el del San Juan.
- **PDF del Banco Nación** (`domain/resumen_nacion.py`): texto plano, dos formatos. El estado de cuenta
  («RESUMEN DE EMISION … PERIODO: … AL …», una o más quincenas) se controla como el del San Juan; su
  período empieza el día del cierre anterior, así que se corre al día 1 si antes no hubo movimientos.
  «Últimos movimientos» no dice la cuenta ni el período: se toman los renglones de la conciliación, y
  sus saldos (el de cada renglón es el de antes del movimiento) tienen que ser los de ella.
- **Excel viejo (.xls)** (`planilla.leer_xls`, con `xlrd`): mismas filas de texto que el .xlsx. El
  Excel del Banco Nación trae el Saldo de antes de cada movimiento: `_controlar_saldos` acepta esa
  forma además de la habitual. Si la planilla dice el número de cuenta antes de los títulos (el
  Santander: «Cuenta corriente en Pesos Nro. …»), tiene que ser el de la conciliación. La fila que
  solo trae una fecha (la hora en que se bajó el archivo) se saltea.
- **Libro banco del sistema anterior** (`domain/libro_anterior.py`, `servicio.importar_libro`,
  migración `0016_libro_anterior`): Debe = ingreso, Haber = egreso; tipos «ingreso/egreso del libro
  banco anterior» y origen `importado`. Lo ya importado (fecha, comprobante, sentido e importe) no se
  repite; no entra nada antes del inicio del libro ni en un período conciliado.
- Apareo con datos reales (`reglas.proponer_pares` y `proponer_grupos`): si hay varios candidatos,
  desempata el nombre del proveedor (palabras en común entre el concepto del banco y el del libro);
  primero arma grupos de pagos al mismo proveedor (hasta 12) que el banco debita juntos.
- **Asientos propuestos** (`bancos/domain/asientos.py`, `application/contable.py`): las cuentas
  contables no están en el código. Salen de `bancos.vinculo_contable` (migración
  `0015_vinculos_contables`): una fila por clave `banco:<id>`, `tipo:<tipo>` o `retencion:<id>`
  con una cuenta patrimonial imputable **o** una partida presupuestaria activa (migración
  `0017_vinculos_partidas`, decidido el 04/12/2026 porque el municipio no tiene plan patrimonial; la
  misma migración carga las 34 partidas de recursos de último nivel, sin importes). Ingreso: Debe banco, Haber tipo; egreso: al revés; pago:
  Debe «pago» por el bruto, Haber banco por el neto y cada retención; transferencia entre cuentas:
  Debe el banco que recibe, Haber el que manda (sale una vez, del lado que manda). Sin vínculo, la
  línea queda vacía y se avisa. Contaduría los pasa al libro diario (ver «libro diario»). Vinculan Tesorería,
  Contaduría o un administrador; lo ve quien ve Bancos.
- Bloqueo por cuenta (`pg_advisory_xact_lock`) en todo lo que mueve el libro.
- Para evitar importaciones circulares, Tesorería y Caja usan solo `bancos.application.registro`.
- **Quién**: Tesorería opera; Contaduría y Auditoría consultan; Tesorería o un administrador
  configura. El documento del contribuyente no va a los logs.


## Flota (vehículos y máquinas)

Traída de suite-tarjeta (rama `produccion`, módulo de flota), adaptada a este sistema. Código en
`modules/flota`; pantallas en `app/(privado)/flota` y la página pública del QR en `app/f/[codigo]`.
Migración `0023_flota`.

- Esquema `flota`: `configuracion` (fila única: oficina de Flota, oficinas de consulta, días de aviso
  por documento, críticos, completar con la póliza, teléfono), `catalogo` (sedes, áreas y tipos con
  sigla), `unidad` (dominio único normalizado, código QR de 10 caracteres que no cambia, código
  interno al confirmar), `procedencia` (de dónde salió cada dato y si se confirmó a mano), `evidencia`
  (fotos y PDF en la base), `documento`, `lectura`, `asignacion` (choferes), `legajo` (solo se
  agrega: el rol de la app no tiene UPDATE ni DELETE), `poliza_item`, `alta_idempotencia`,
  `correlativo` (código interno y pedidos, con `INSERT … ON CONFLICT … RETURNING`) y `pedido`.
- Acceso por oficina (`expedientes.integrante`): la de Flota y los administradores operan; las de
  consulta solo miran; solo un administrador cambia las oficinas.
- No se trajo: lectura de fotos con OCR, bot de WhatsApp, control previo al uso ni avisos
  automáticos (en suite-tarjeta no estaban activos en producción). Los orígenes `OCR_*`, `WHATSAPP`
  y `CHECKLIST` quedan para los datos que se migren.
- QR: `segno` genera el SVG en la API. La dirección es `MUNICIPAL_FLOTA_QR_BASE_URL/<código>`.

## Habilitaciones comerciales

Traída de suite-tarjeta (rama `produccion`), alcance elegido por el usuario el 2026-12-08: «trámite
completo, sin rutas», ampliado el 2026-12-25 con todo Comercio (ver el final de esta sección). Código en `modules/habilitaciones`; pantallas en `app/(privado)/habilitaciones`
y públicas en `app/habilitacion`, `app/habilitacion/seguimiento/[token]` y `app/verificar-habilitacion`.
Migración `0024_habilitaciones`.

- Esquema `habilitaciones`: `configuracion` (fila única: oficina de Comercio, de consulta, plazos,
  plantilla del decreto con versión, firmante), `calle`, `rubro` y `requisito`, `documento_requerido`
  (nombres únicos sin distinguir mayúsculas), `correlativo` (número de solicitud por año),
  `solicitud` (enlace de seguimiento guardado como hash sha256, con vencimiento), `solicitud_archivo`
  (papeles en la base, el anterior queda no vigente), `habilitacion` (código HAB-XXXX-XXXX para el QR),
  `inspeccion` (acta opcional), `decreto` (OTORGA o BAJA; uno nuevo puede dejar sin efecto al anterior)
  y los historiales. Historiales, inspecciones y decretos: el rol de la app no tiene UPDATE ni DELETE.
- Estados: la solicitud va recibida → en revisión / falta documentación → aprobada o rechazada (como
  en suite-tarjeta). La habilitación se guarda provisoria, con observaciones, definitiva o sin efecto;
  vencida y caducada se calculan al leer según la configuración.
- Interpretaciones: el número de decreto lo tipea el área al registrarlo (en suite-tarjeta era
  autonumerado), y se controla que no esté usado en este módulo ni en Gasto. Decreto y certificado son
  páginas imprimibles en lugar de PDF. Calles y rubros son listas configurables (en suite-tarjeta salen
  del callejero y de los comercios de su base); con la lista vacía, el formulario acepta texto libre.
- Acceso por oficina igual que Flota. El formulario público tiene un campo trampa (`apodo`) contra
  robots; los correos se mandan después de confirmar la transacción.
- Mudanza completa de Comercio (pedido del usuario, 2026-12-25; migración `0069`): padrón, callejero, rutas
  e inspector están en este mismo módulo. Pantallas en `app/(privado)/comercio` y `app/inspector`.
  - `padron` es el padrón comercial municipal. No es el listado de comercios adheridos a la tarjeta ni el
    `comercio` de Rentas; una solicitud y una habilitación se pueden unir a una fila del padrón.
  - `inspector` se reconoce por correo verificado y no necesita oficina. Solo accede a su ruta y sus visitas.
  - El paquete sin señal sale de una lista permitida de campos (actividad comercial y callejero) y su
    versión es la huella del contenido.
  - En el celular: `lib/inspector` guarda en IndexedDB una cola por inspector. Primero va la visita, con un id
    creado en el celular que evita duplicados, y después sus fotos. `app/inspector/sw.js` guarda la pantalla.
    El navegador habla con `app/inspector/api`, que solo deja pasar las rutas del inspector.
  - Reclamos: `/api/v1/integraciones/derivaciones/{id}` con la cabecera `X-Clave-Integracion`. El reclamo es de
    Riva+ y la visita es de 1908 (contrato en `docs/mudanza-comercio.md`).

## Rentas (valores de la OTA, calculadora y aranceles)

Código en `modules/rentas`; pantallas en `app/(privado)/rentas`. Migración `0063_rentas_valores`, que
siembra la OTA 2027 desde `migrations/data/rentas_ota_2027.csv`.

- Esquema `rentas`: `configuracion` (fila única: oficinas y criterios de cálculo), `norma` (OTA o
  decreto, con `vigente_desde` único), `concepto` (qué se fija y qué cantidades lleva; la app solo lo
  lee) y `valor` (norma × concepto, con su artículo).
- Vigencia: a una fecha rige, para cada concepto, el valor de la última norma que lo trae. Un decreto
  que sube la UTM es una norma con un solo valor.
- Fecha de trabajo (`domain/vigencia.py`): hasta el 31/12/2026 Rentas y Antenas usan el 01/01/2027, por
  pedido del usuario; después, la de hoy. Los recibos, los informes subidos y el resto del sistema usan
  siempre la fecha real.
- `concepto.multiplicadores`: nombres separados por `|`; el sufijo dice cómo se lee la cantidad (`#`
  entera, `^` por fracción, `$` importe en pesos, sin sufijo con decimales).
- Una norma confirmada no admite cambios de valores: es lo único que hace la marca. El número es
  opcional. La OTA 2027 queda confirmada desde la migración `0075_ota_confirmada`.
- Las bonificaciones del artículo 7 van en cascada, una sobre el resultado de la otra (decisión del usuario,
  2026-12-28). El texto de la OTA dice «sobre la base imponible» y pone un tope del 40 %: por decisión del
  usuario no se aplica; es `configuracion.aplica_tope` (migración `0079_rentas_tope_vivienda`), en «no».
  Se redondea al final y, en un baldío, cada una va a la mitad antes de encadenarlas (migración
  `0078_baldio_mitad`); las dos cosas se pueden cambiar en Configuración.
- Interpretación pendiente de confirmar con Rentas: lo calculado con porcentaje no se redondea a $ 100, porque el artículo 3
  habla solo de UTM.
- Obra privada (`obra:privada`): si es la primera y única vivienda familiar se descuentan los m² de
  `obra:vivienda_exenta` (80, artículo 42), menos lo ya construido en una ampliación. Que se descuenten también
  cuando la obra supera los 80 m² es la lectura del usuario (2026-12-28).
- La calculadora no guarda datos ni consulta contribuyentes.
- Liquidaciones (`application/liquidaciones.py`, migración `0064_rentas_liquidaciones`): `liquidacion`
  y `liquidacion_linea` guardan el importe y los pasos como quedaron al emitir. La app no puede
  modificar una línea: se anula y se hace otra. `numerador` da el número por año dentro de la
  misma transacción (sin saltos).
- `objeto` y `objeto_numero`: nomenclatura (12 o 15 números), número de comercio o ninguno. El de
  comercio se escribe a mano: Habilitaciones solo tiene su código `HAB-…`.
- Código de barras propio (`domain/liquidacion.py`; dibujo en `lib/codigo-barras.ts`, Code 128 C sin
  dependencias): «1908» + año (4) + número (7) + verificador. La caja lo distingue de las boletas
  por el prefijo y el largo. Cobrarlo afuera necesita un convenio y el formato de cada empresa.
- El estado no se guarda: sale de `anulada`, `vence_el` y `caja.liquidacion_cobrada`.
- `POST /personas/historial`: cobros de la caja no anulados y liquidaciones por pagar de un documento;
  relaciona el DNI con el CUIT de la misma persona (`dni_de`). Es un POST para que el documento no
  quede en la dirección ni en los logs. Quien no ve todos los rubros recibe solo las líneas de los
  suyos. No consulta el sistema actual de Rentas.
- `rubro_oficina`: oficinas que liquidan cada rubro además de Rentas. El plazo (`dias_vencimiento`,
  30) es una propuesta: la ordenanza no fija uno.
- Caja: `caja.concepto_rubro` dice con qué concepto se cobra cada rubro (uno solo) y
  `caja.liquidacion_cobrada` (clave: la liquidación) impide cobrarla dos veces; se borra al anular el
  cobro. Cobrar y anular bloquean la fila de la liquidación. Caja usa la aplicación de Rentas;
  Rentas solo lee las tablas de Caja.
- Una boleta de un solo vencimiento cuyo importe coincide con un arancel fijo de «Servicios
  administrativos» vigente propone el concepto de ese rubro; antes se mira `concepto.importe_boleta`.
- Contribuyentes (`application/informes.py`, migración `0065_rentas_informes`): copia de los Excel del
  sistema actual (`informe` y, según el tipo, `informe_inmueble`, `informe_cuota` o `informe_plan`, que
  se borran con él). `domain/informes.py` reconoce el tipo por los títulos y cuenta los renglones que no
  entiende. Vale el informe de fecha más nueva por inmueble y por plan. Son datos personales reales: se
  busca por POST, el registro de eventos lleva solo tipo, fecha y cantidad, y Caja y las liquidaciones
  no los leen.
- Ficha de una persona o empresa (`application/fichas.py`, migración `0066_rentas_contribuyentes`): se arma
  en el momento con las tablas de Rentas, Caja, Habilitaciones y Proveedores, por DNI o CUIT; no copia
  datos. `contribuyente` guarda solo el documento, para que la dirección lleve un identificador y no el
  DNI, y `contribuyente_inmueble` quién confirmó que un inmueble es suyo. `domain/contribuyente.py`
  compara nombres: uno parecido se propone y nunca se une solo. Comercios y proveedor respetan el permiso
  de su módulo.
- Alta y edición (`application/registro.py`, `domain/registro.py`, migración `0067_rentas_registro`):
  `contribuyente` suma sus datos; `inmueble` va aparte de `informe_inmueble`, así un informe nuevo o borrado
  no lo toca; `comercio` es la inscripción de la OTA (art. 23) y se une a la solicitud de Habilitaciones sin
  copiar su nombre, rubro, domicilio, papeles ni inspecciones: se leen de ahí. Son obligatorios solo el
  documento y el nombre, la nomenclatura, o el nombre del comercio; `falta_*` calcula lo que resta. La
  condición ante el IVA es de la persona, y con ella `encuadre` dice cómo paga cada comercio la Tasa
  Comercial. Los domicilios van por partes, en JSONB. A quien carga se le ofrecen los trámites de esa persona aunque no vea
  ese módulo, para que no los repita. Nada se borra: baja con fecha y motivo, y `documento.quitado_en`.
  `cambio` guarda lo anterior y lo nuevo; `auditoria.evento`, solo qué campos. `version` evita pisar lo que
  cambió otro (409). Los archivos van en la base, como en Expedientes: entran en su copia de seguridad. El
  tipo se reconoce por el contenido y no se aceptan macros.
- Comercio (`app/(privado)/comercio`, migración `0068_rentas_comercio`): otra oficina sobre el mismo registro. Es la
  `oficina_comercio` de Habilitaciones, así no se elige dos veces. `Acceso` separa ver el registro, editar cada
  cosa y ver la deuda; `comercio_carga` y `comercio_ve_deuda` los cambia un administrador. Las fichas son las mismas
  páginas de Rentas, y `EnlaceRegistro` mantiene a cada oficina en su sección.
- Mapa (`components/Mapa.tsx`): Leaflet 1.9.4, el mismo de suite-tarjeta, y apagado sin `MAPA_IMAGENES_URL`. El
  servicio de imágenes ve la dirección de internet de quien abre el mapa, el sitio y la zona; no recibe
  nombres, documentos ni nomenclaturas. Por eso se pide recién al tocar «Marcar en el mapa».

## Antenas

Código en `modules/antenas`; pantallas en `app/(privado)/antenas`. Migración `0074_antenas`.
Para el municipio es una sección de Rentas (menú y pestañas); la empresa, que no entra a Rentas, la ve sola.

- Esquema `antenas`: `configuracion` (fila única: oficinas, qué puede hacer la empresa, vencimiento anual, planes),
  `documento` y `control` (papeles y puntos de inspección), `titular`, `antena`, `inspeccion`, `archivo`, `cargo`
  (lo que se debe), `boleta` y `boleta_cargo`, `plan` y `cuota`.
- Los importes y porcentajes salen de los valores de la OTA que carga Rentas; acá se configura solo cómo se aplican.
- La boleta es una `rentas.liquidacion`: tiene su número y código de barras, y la cobra la caja sin cambios. Mientras
  una boleta está a pagar, ese cargo no entra en otra. Armar un plan anula las boletas sin pagar de esa deuda; al dar de
  baja un plan, lo que faltaba pagar queda como un cargo nuevo.
- Tipo, lugar y altura pueden faltar (`que_falta`): la antena queda registrada y no se liquida.
- La planilla (`domain/planilla.py`) reconoce las columnas por su título y las torres por su código (eNB): volver a
  subirla agrega las nuevas y no pisa lo corregido.
- Permisos (`application/comun.py`): el rol `antenas` hace lo que marque la configuración; la oficina a cargo (Rentas, o la que se elija), todo;
  Rentas y las oficinas de consulta, solo ver. De fábrica, habilitar, anular y dar de baja planes es del municipio.
