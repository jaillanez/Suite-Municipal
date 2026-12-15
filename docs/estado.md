# Estado de lo implementado

Actualizado: 01/12/2026 (registro de proveedores, contabilidad, presupuesto, expedientes y compras: 02/12/2026; autorización del gasto, recepción y compromiso: 03/12/2026; orden de pago y tesorería: 04/12/2026; extractos reales del Banco San Juan, libro banco anterior y asientos con partidas: 04/12/2026; extractos del BBVA, Santander y Banco Nación: 07/12/2026; numeración automática de expedientes: 07/12/2026; libro diario, mayor y balance de sumas y saldos: 08/12/2026; pantalla del expediente y asistente de IA: 09/12/2026; notas con formato y descargas en PDF y Word: 14/12/2026).

| Pieza | Estado |
| --- | --- |
| Backend FastAPI con configuración por entorno | Implementado |
| Salud de la API y de la base (`/health`, `/health/db`) | Implementado y probado |
| Errores uniformes en castellano, sin detalles técnicos al usuario | Implementado y probado |
| Logs JSON con redacción de contraseñas, tokens, CUIT, DNI y CBU | Implementado y probado |
| Importes en pesos con `Decimal` y formato `$ 1.234,56` | Implementado y probado |
| Fechas en hora de San Juan, formato dd/mm/aaaa | Implementado y probado |
| Auditoría de solo agregado (`auditoria.evento`) | Implementado y probado contra PostgreSQL |
| Migraciones Alembic con roles separados | Implementado; subida y bajada probadas |
| CI en GitHub Actions (API y frontend) | Configurado |
| Keycloak de desarrollo: realm `rivadavia`, roles, usuarios de prueba, política de contraseñas | Implementado |
| API: validación de tokens OIDC (firma, emisor, audiencia, vencimiento) y permisos por rol | Implementado y probado (unitarias y punta a punta con Keycloak real) |
| Configuración del municipio (nombre, provincia) editable por administradores, con auditoría | Implementado y probado contra PostgreSQL y de punta a punta |
| Frontend Next.js: página pública, login único, menú, dashboard, configuración, "Sin acceso" | Implementado y probado de punta a punta (escritorio y celular) |
| Mostrar/ocultar contraseña | Lo da la pantalla de Keycloak; probado |
| Recuperación de contraseña por correo (enlace de un solo uso, 30 min) | Keycloak; probado de punta a punta con Mailpit. Falta SMTP real para producción |
| Cierre de sesión (local y del proveedor de identidad) | Implementado y probado |
| Base de pruebas separada de la de desarrollo | Pendiente |
| Pantalla de ingreso con la identidad visual del municipio (tema de Keycloak) | Pendiente; hoy usa el tema estándar en castellano |
| Registro de proveedores: papeles exigidos y rubros configurables por administradores | Implementado y probado contra PostgreSQL |
| Registro de proveedores: formulario público sin cuenta, con papeles adjuntos (PDF/JPG/PNG) | Implementado y probado contra PostgreSQL |
| Registro de proveedores: seguimiento y corrección con enlace personal por correo | Implementado y probado contra PostgreSQL |
| Registro de proveedores: bandeja de revisión (inscribir, observar, rechazar, suspender), con auditoría | Implementado y probado contra PostgreSQL |
| Regla «solo un proveedor inscripto puede venderle al municipio» | Implementada (`esta_habilitado`); la van a usar compras y tesorería |
| Correo saliente (SMTP) | Implementado; en desarrollo va a Mailpit. **Envío real pendiente de autorización y SMTP del municipio** |
| Límite de envíos del formulario público (anti-abuso) | Pendiente antes de producción |
| Lista real de papeles y rubros del municipio | Pendiente: la carga el municipio desde Configuración |
| Contabilidad: plan de cuentas (partidas del presupuesto), objetos del gasto y sectores, con datos reales de suite-tarjeta | Implementado y probado contra PostgreSQL y de punta a punta |
| Contabilidad: cuentas patrimoniales para asientos (árbol, imputables, importación CSV) | Implementado y probado; vacío (no existen en suite-tarjeta), se usa con los asientos |
| Partidas de recursos | Cargadas las 34 de último nivel de la planilla «ejecutado al 27/11» (solo código y nombre, sin importes; migración 0017) |
| Clasificadores económico, por finalidad y función, y por fuente de financiamiento | No están en suite-tarjeta; pendiente de definir con Hacienda |
| Libro diario: asientos por partida doble a mano (cuentas patrimoniales o partidas), número correlativo por ejercicio, anulación con contraasiento; no se modifican ni se borran (también en la base) | Implementado y probado contra PostgreSQL y de punta a punta |
| Libro diario: pasar los asientos propuestos del libro banco (cobros, pagos con retenciones, débitos, créditos, transferencias) con la fecha del movimiento, una sola vez; aviso si Tesorería anula un movimiento ya asentado | Implementado y probado contra PostgreSQL y de punta a punta |
| Libro mayor por cuenta (saldo anterior y acumulado) y balance de sumas y saldos por período, imprimibles | Implementado y probado contra PostgreSQL y de punta a punta |
| Libro diario: Contaduría registra y anula; Auditoría, rol contabilidad y administradores consultan | Implementado y probado contra PostgreSQL y de punta a punta |
| Contabilidad: cierre y apertura de ejercicio, asientos automáticos del presupuesto (preventiva, compromiso, devengado) y de caja | Pendiente |
| Presupuesto: ejercicio y pauta, responsables por sector, catálogos y sectores de las compartidas | Implementado y probado contra PostgreSQL y de punta a punta |
| Presupuesto: necesidades de los sectores (cargar, enviar, aprobar con partida, devolver, anular) | Implementado y probado contra PostgreSQL y de punta a punta |
| Presupuesto: proyección por sector con base histórica 2026 real, pauta o monto propio | Implementado y probado contra PostgreSQL y de punta a punta |
| Presupuesto: consolidado, cierre con versión guardada y reapertura con motivo | Implementado y probado contra PostgreSQL y de punta a punta |
| Presupuesto: aprobación en dos niveles (secretario), tijera, simulación, ingresos, seguimiento, exportar | Pendiente (existen en suite-tarjeta) |
| Expedientes: carátula con número automático correlativo por año (desde 1 cada 1 de enero, seguro con varios usuarios a la vez); expedientes anteriores con su número; letra automática según la oficina iniciadora (de entrada, el código de la oficina; editable); oficinas e integrantes por correo; registro desde el celular con dictado del asunto | Implementado y probado contra PostgreSQL y de punta a punta |
| Expedientes: actuaciones foliadas con adjuntos PDF/JPG/PNG (no se modifican ni se borran) | Implementado y probado contra PostgreSQL y de punta a punta |
| Expedientes: pase, recepción, anulación de pase con motivo, archivo y desarchivo; bandeja y búsqueda | Implementado y probado contra PostgreSQL y de punta a punta |
| Expedientes: visibilidad por oficina; Mesa de Entradas y administradores consultan todos (el administrador solo lectura) | Implementado y probado contra PostgreSQL y de punta a punta |
| Expedientes: lista real de oficinas | Las 10 oficinas del expediente 8192-D-2026, confirmadas el 02/12/2026; Mesa de Entradas agrega las que falten |
| Expedientes: pantalla nueva con etapas de la compra, próximo paso, pase sugerido (oficina y providencia) y actuaciones en línea de tiempo | Implementado y probado contra PostgreSQL y de punta a punta |
| Asistente de IA: resumen del expediente y borradores de actuación y de pase; la persona revisa y confirma; DNI, CUIL, correos, teléfonos y CBU se ocultan antes de enviar; registro de cada pedido (costo y si se usó), tope mensual, interruptor y oficinas en Configuración; aviso de expediente parado | Implementado y probado con un servicio de IA falso (unitarias, PostgreSQL y punta a punta). **Apagado de entrada.** Servicio real (DeepSeek): falta la clave en el servidor y la validación de Asesoría Letrada (Ley 25.326: procesa fuera del país) |
| Expedientes: notas con formato (negrita, cursiva, subrayado, alineación, sangría, listas) y cada nota en PDF con membrete, para imprimir y en Word (copia para editar); el formato entra en la huella | Implementado y probado contra PostgreSQL y de punta a punta. Modelos de nota reales: esperan las fotos de expedientes |
| Expedientes: consulta por oficinas que no lo tienen, firma digital | Pendiente de decisión |
| Compras: pedido de la oficina en su expediente, con número propio correlativo por año, artículos y cantidades | Implementado y probado contra PostgreSQL y de punta a punta |
| Compras: catálogo de artículos con código, cargado por Compras; oficina de Compras y máximo de presupuestos configurables | Implementado y probado contra PostgreSQL y de punta a punta |
| Compras: presupuestos de proveedores inscriptos, cuadro comparativo con el menor precio por artículo | Implementado y probado contra PostgreSQL y de punta a punta |
| Compras: adjudicación por artículo (otro que el menor precio exige motivo), cuadro al expediente, reapertura con motivo | Implementado y probado contra PostgreSQL y de punta a punta |
| Compras: lista real de artículos con códigos | Pendiente: la puede cargar Compras desde la app o pasarla el municipio |
| Compras: montos de compra directa / concurso / licitación y mínimo de presupuestos (norma 3322/2022) | Pendiente: falta el texto de la norma; hoy no se controla |
| Gasto: imputación preventiva con número correlativo, una o varias partidas, control de saldo (crédito vigente − afectado antes del sistema − preventivas) | Implementado y probado contra PostgreSQL y de punta a punta |
| Gasto: factibilidad financiera de Hacienda, intervención de Auditoría (favorable, con salvedades u observada), dictamen de Asesoría Letrada y decreto | Implementado y probado contra PostgreSQL y de punta a punta |
| Gasto: anulación de la preventiva con motivo (libera el saldo); qué oficina hace cada paso, formas de contratación y numeración configurables | Implementado y probado contra PostgreSQL y de punta a punta |
| Gasto: lo afectado de cada partida antes del sistema | Opcional: el saldo sale de lo registrado en el sistema; si hace falta, Contaduría lo carga en **Gasto → Saldos por partida** |
| Gasto: dato «Cuenta 617301-0032 RIVADAVIA CAPACITA» de la preventiva real | Es el código de la partida en el sistema contable actual (mismo nombre que la partida 02/01/02/01/02/32); no se registra aparte |
| Gasto: remito conformado por proveedor (Suministro), factura (Compras, por lo autorizado en el decreto) y compromiso de gastos con numeración propia (Contaduría) | Implementado y probado contra PostgreSQL y de punta a punta |
| Gasto: anulación de remito y factura con motivo antes del compromiso | Implementado y probado contra PostgreSQL |
| Compras: norma 3322/2022 (montos por tipo de compra) | Pendiente: no está publicada en internet; se busca en el Boletín Oficial de San Juan (las ordenanzas 3305 a 3315 salieron en febrero de 2023) |
| Tesorería: orden de pago desde el compromiso (Contaduría), con numeración propia que sigue la actual (por ejemplo, 4487), importe en letras, cheque o transferencia por beneficiario y vencimiento | Implementado y probado contra PostgreSQL y de punta a punta |
| Tesorería: orden de pago imprimible para firmar (Contador, Secretario de Hacienda, Intendente) | Implementado y probado de punta a punta; la firma es en papel |
| Tesorería: intervención concomitante de Auditoría sobre la orden de pago (misma numeración que la preventiva) | Implementado y probado contra PostgreSQL y de punta a punta |
| Tesorería: pago por beneficiario con retenciones sugeridas según lo pagado en el mes, ajuste con motivo, neto, certificado de retención numerado y recibo del proveedor | Implementado y probado contra PostgreSQL y de punta a punta |
| Tesorería: anulación de la orden (sin pagos) y del pago (antes del recibo), con motivo | Implementado y probado contra PostgreSQL |
| Tesorería: listado de órdenes, retenciones del mes y configuración (cuentas del municipio, tipos de retención, CUIT de agente, numeración) | Implementado y probado de punta a punta |
| Tesorería: retenciones con versiones por vigencia (desde/hasta), base de cálculo por versión (total, sin IVA o solo IVA), norma, historial de cambios; cada pago usa y conserva la versión vigente a su fecha; Contaduría y Auditoría las ven sin cambiarlas | Implementado y probado contra PostgreSQL y de punta a punta |
| Tesorería: reglas de retención por concepto y condición del proveedor (estructura RG 830): alícuota o escala por tramos, monto no sujeto mensual, mínimo de retención, tope y base; ficha del proveedor y certificados de exclusión con vigencia | Implementado y probado contra PostgreSQL y de punta a punta |
| Tesorería: valores reales de cada retención: Ingresos Brutos San Juan (Res. 1460-DGR-2002, pago por pago con base mínima), Ganancias (RG 830 Anexo VIII, montos RG 5423) y SUSS (RG 2682, 1556 y 1769; cargado pero apagado), con la fuente en cada versión | Implementado (migraciones 0021 y 0022) y probado contra PostgreSQL y de punta a punta. Sin verificar: valor de la UT 2026, alícuotas de los conceptos 31 y 32 de Ganancias. No cargados: IVA (el municipio no es agente salvo designación de ARCA) y Adicional Lote Hogar |
| Tesorería: escalas de Ganancias por concepto, exclusiones por proveedor y otros regímenes que no sean alícuota + mínimo mensual | No implementado: hoy se resuelve con el ajuste manual con motivo |
| Tesorería: «pagado» de la partida en la ejecución presupuestaria | Pendiente; hoy el pago no modifica la ejecución |
| Bancos: libro banco por cuenta con saldo inicial, movimientos cargados por Tesorería (transferencias recibidas, depósitos, créditos y débitos del banco, cheques anteriores), transferencias entre cuentas propias y anulación con motivo | Implementado y probado contra PostgreSQL y de punta a punta |
| Bancos: los pagos a proveedores entran solos al libro (también los ya registrados, por migración) y no se anulan si ya están conciliados | Implementado y probado contra PostgreSQL |
| Caja: apertura con efectivo inicial, cobros en efectivo o cheque por concepto con recibo numerado e imprimible, anulación con motivo, depósito en el banco (entra solo al libro), cierre con arqueo y parte diario imprimible | Implementado y probado contra PostgreSQL y de punta a punta |
| Caja: configuración de cajas, conceptos de cobro y próximo número de recibo | Implementado y probado de punta a punta |
| Conciliación bancaria: extracto por período con saldos, renglones pegados o subidos (CSV o texto copiado de la planilla), conciliación automática por importe y fecha (tolerancia configurable, 5 días al empezar), manual, registro en el libro desde el renglón, partidas pendientes y cierre imprimible | Implementado y probado contra PostgreSQL y de punta a punta |
| Conciliación: lectura del extracto como lo manda el banco (encabezado con datos de la cuenta, títulos en cualquier fila, columna Saldo controlada renglón por renglón, pie con saldo final, formato 1.234,56 o 1,234.56) en CSV, texto pegado o Excel (.xlsx) | Implementado y probado con los extractos de ejemplo del taller de conciliaciones, contra PostgreSQL y de punta a punta |
| Conciliación en grupos: un renglón del banco con varios movimientos del libro o varios renglones con un movimiento (automática si no hay dudas, y a mano), tipo sugerido según el concepto del banco, aviso de transferencias entre cuentas propias y resultado también desde el saldo del extracto | Implementado y probado contra PostgreSQL y de punta a punta |
| Conciliación: resumen de cuenta corriente del Banco San Juan en PDF (mensual o por quincenas, con el detalle de quién transfirió; controla cada saldo, la cuenta y el período) | Implementado y probado con los 5 resúmenes reales de octubre de 2026 (fuera del repositorio), con copias ficticias contra PostgreSQL y de punta a punta |
| Bancos: importar el libro banco del sistema actual (Excel con Fecha Pago, Tipo, Comprob., Proveedor, Exped, Debe y Haber), sin repetir lo ya importado | Implementado y probado con los 5 libros reales de octubre de 2026 (fuera del repositorio), con copias ficticias contra PostgreSQL y de punta a punta |
| Conciliación automática con datos reales: desempate por el nombre del proveedor y pagos al mismo proveedor que el banco debita juntos | Implementado. Simulado en memoria con los archivos reales: la cuenta principal (1.593 renglones), 563 pares y 36 grupos; las otras cuentas, casi todo. Lo que queda son comisiones, IVA y recaudaciones que el libro no tiene |
| Conciliación: resumen de cuenta en PDF del BBVA («Resumen Institucional»; el año sale del período de la conciliación; controla cada saldo, la cuenta, el cierre y los saldos de la conciliación) | Implementado y probado con el resumen real de octubre de 2026 (fuera del repositorio), con copias ficticias contra PostgreSQL |
| Conciliación: Excel «Últimos movimientos» del Santander (.xlsx; controla la cuenta que dice la planilla) y del Banco Nación (.xls, Excel 97-2003; su columna Saldo es la de antes de cada movimiento) | Implementado y probado con los archivos reales de octubre de 2026 (Santander: 591 renglones; Nación: tres cuentas, cuyos totales coinciden con sus libros), con copias ficticias contra PostgreSQL. La pantalla no se probó de punta a punta en esta etapa |
| Vínculos contables (Tesorería → Configuración): cuenta patrimonial de cada cuenta bancaria, contrapartida de cada tipo de movimiento y cuenta de cada retención | Implementado y probado contra PostgreSQL y de punta a punta; vacíos hasta que se carguen las cuentas patrimoniales del municipio (no existen en suite-tarjeta) |
| Conciliación: asientos contables propuestos (uno por movimiento del período; pagos con bruto, neto y retenciones; transferencias entre cuentas una sola vez; avisa qué vínculo falta) | Implementado y probado contra PostgreSQL y de punta a punta. Contaduría los pasa al libro diario; la conciliación muestra el número de asiento |
| Vínculos contables con partidas de recursos y de gastos (además de cuentas patrimoniales), decidido el 04/12/2026 | Implementado y probado contra PostgreSQL y de punta a punta |
| Datos personales en los renglones del PDF (nombre y CUIT de quien transfiere) | Se guardan en el concepto del renglón y no van a los logs. Antes de producción: revisar acceso y conservación según la Ley 25.326 |
| Caja: cobro por transferencia o tarjeta, y vínculo de los conceptos con las partidas de recursos | Pendiente: las transferencias recibidas se cargan en Bancos; no hay datos de recursos todavía |
| Conciliación: reabrir una conciliación cerrada | Pendiente; hoy queda cerrada |
| Flota (desde suite-tarjeta): padrón de vehículos y máquinas con filtros y semáforo de documentación, alta de unidad (sin duplicar patentes; completa la existente), borradores que se confirman con código interno FL-SEDE-TIPO-NNN, ficha con procedencia de cada dato (lo confirmado a mano no se pisa), documentos y vencimientos («no debe salir» si vence un documento crítico), lecturas de km u horas, choferes, fotos, unidad «padre», legajo que no se modifica | Implementado y probado contra PostgreSQL y de punta a punta |
| Flota: pedidos de mantenimiento (desde la ficha, numerados S-NNNNNN) y bandeja con estado y prioridad | Implementado y probado contra PostgreSQL y de punta a punta. En suite-tarjeta los pedidos llegaban por WhatsApp; acá se cargan en el sistema |
| Flota: importación de la planilla patrimonial y de la póliza del seguro (columnas sugeridas, prueba sin guardar, la póliza completa datos vacíos) | Implementado y probado contra PostgreSQL y de punta a punta |
| Flota: QR para el parabrisas (hoja imprimible) y página pública al escanearlo (solo patente, tipo, sede y teléfono de Flota) | Implementado y probado de punta a punta. Los QR ya pegados apuntan a Riva+ (suite-tarjeta): al migrar se conserva el código y hace falta una redirección en suite-tarjeta (pendiente de autorización) |
| Flota: configuración (oficina de Flota y de consulta las elige un administrador; días de aviso y documentos críticos, completar con la póliza, teléfono de contacto; sedes, áreas y tipos) | Implementado y probado contra PostgreSQL y de punta a punta |
| Flota: lectura automática de fotos (OCR), bot de WhatsApp, control previo al uso y avisos automáticos | No se traen: en suite-tarjeta no estaban en uso en producción |
| Flota: pasar los datos reales desde suite-tarjeta | Pendiente: plan propuesto, no se movió nada |
| Habilitaciones (desde suite-tarjeta): formulario público de solicitud con papeles (sin cuenta; número y enlace de seguimiento por correo), seguimiento donde el titular adjunta lo que le piden, verificación pública por código | Implementado y probado contra PostgreSQL y de punta a punta (correo en Mailpit) |
| Habilitaciones: bandeja de solicitudes (tomar, revisión, falta documentación, aprobar, rechazar con motivo) y carga manual de solicitudes en papel | Implementado y probado contra PostgreSQL y de punta a punta |
| Habilitaciones: provisoria con código HAB-XXXX-XXXX, prórroga, inspección cargada a mano (conforme o con plazo para subsanar, acta opcional), definitiva, decreto con el número que da la Intendencia (no se repite con los de Gasto), baja con decreto, certificado con QR y decreto para imprimir; bandeja con alertas (vencidas, por vencer, sin inspección, lista para definitiva) | Implementado y probado contra PostgreSQL y de punta a punta. Vencida/caducada se calculan al mostrar |
| Habilitaciones: configuración (oficinas las elige un administrador; plazos, firmante y texto del decreto; calles, rubros con requisitos y papeles que se piden) | Implementado y probado. Los plazos de fábrica son los de suite-tarjeta, que allá figuran como supuestos a confirmar con Comercio |
| Habilitaciones: rutas de inspección y app del inspector | No se traen: siguen en suite-tarjeta (decisión del usuario, 2026-12-08). El resultado se carga a mano |
| Habilitaciones: pasar los datos de suite-tarjeta | Programa listo y ensayado con datos ficticios (`python -m municipal.pase habilitaciones`, ver docs/pase-suite-tarjeta.md). Copia también calles del callejero y rubros usados. No se movió ningún dato real: se corre el día del pase, con autorización |
| Módulos funcionales siguientes | Pendientes, según el orden de etapas (la compulsa inversa espera la norma 3322/2022) |
