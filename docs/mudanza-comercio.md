# Mudanza de Comercio desde suite-tarjeta

Pedido del usuario del 25/12/2026. Entra todo Comercio municipal; quedan en Riva+ la adhesión a la tarjeta,
captación, promociones, caja, puntos, canjes y Atención al Vecino. **No se movió ningún dato real ni se
publicó nada.** La versión para leer sin tecnicismos es el documento «Mudanza de Comercio a 1908: matriz,
decisiones y plan de corte». El pase se explica en [pase-suite-tarjeta.md](pase-suite-tarjeta.md).

Origen comparado: suite-tarjeta `produccion` 30da9a99.

## Matriz de paridad

Pruebas: `H` = `test_habilitaciones_db.py`, `R` = `test_comercio_rutas_db.py`, `P` =
`test_pase_habilitaciones.py`, `e2e` = recorridos de `apps/web/e2e` (`habilitaciones`, `comercio`,
`inspecciones`).

| Función de origen | Implementación en 1908 | Datos y archivos | Permiso | Prueba | Diferencia pendiente |
| --- | --- | --- | --- | --- | --- |
| `/comercio` | `/comercio/resumen` | Calculado | opera o consulta | R, e2e | Sin contadores de adhesión |
| `/buscar` | `/comercio/padron` | `padron` | opera o consulta | R, P, e2e | Por POST, para que el CUIT no quede en la dirección |
| `/comercios` (ficha, edición, notas, fotos) | `/comercio/padron/[id]` | `padron`, `_nota`, `_foto`, `_cambio` | opera; consulta mira | R, P, e2e | La foto quitada se oculta, no se borra. No hay alta (tampoco en origen) |
| Solicitud pública | `/habilitacion` | `solicitud`, `solicitud_archivo` | pública | H, e2e | — |
| `/solicitudes` | `/habilitaciones/solicitudes` | más `solicitud_historial` | opera | H, P, e2e | Adjuntar desde el seguimiento solo si falta documentación |
| `/habilitaciones` | `/habilitaciones` | `habilitacion`, `_historial`, `inspeccion` | opera | H, P, e2e | Ver reglas |
| Decreto y certificado PDF, QR | Páginas imprimibles y `/verificar-habilitacion` | `decreto` | opera; verificación pública | H, e2e | Sin PDF propio |
| `/rutas` | `/comercio/inspecciones/rutas` | `ruta`, `parada`, `derivacion` | opera | R, P, e2e | Se puede reabrir. Mapa solo con `MAPA_IMAGENES_URL` |
| `/rutas/resultados` | `/comercio/inspecciones/resultados` | Calculado | opera o consulta | R, e2e | — |
| `/callejero` | `/comercio/callejero` | `calle`, `calle_variante` | opera (en origen, administradores) | R, P | — |
| App del inspector | `/inspector` | `relevamiento`, `relevamiento_foto` | inspector, solo su ruta | R, P, e2e, vitest | Web sin señal en lugar de app nativa; sin PIN propio. Falta celular real |
| Credencial del inspector | `/inspector` y `/verificar-inspector/[codigo]` | `inspector` (pasa la foto) | inspector; verificación pública | R, e2e | El QR se vuelve a emitir |
| Lista de control, descargo, horas sin señal | `/comercio/inspecciones/inspectores` | `item_control`, `configuracion` | opera (en origen, administradores) | R, P, e2e | — |

## Reglas distintas

Se propone conservar la de 1908. Falta que Comercio las confirme.

| Regla | suite-tarjeta | 1908 |
| --- | --- | --- |
| Número de decreto | Correlativo automático por año | Lo da la Intendencia; no se repite con los de Gasto |
| Cuándo se registra | En cualquier estado | Después de la definitiva, o para la baja |
| Prórroga de una vencida | Desde el vencimiento viejo, sin motivo, vuelve a provisoria | Desde hoy, con motivo, mantiene el estado |
| Con observaciones y en plazo | No vigente | Vigente |
| Vencida y caducada | Guardadas | Calculadas al leer |
| Inspección no conforme | Sin explicación | Exige qué corregir |
| Provisorias por solicitud | Puede haber dos | Una |
| Vigencia del seguimiento | No vence | 180 días; para los códigos viejos, `--enlace-dias` (propuesta: 365) |
| `hab_provisoria_antes_de_inspeccion` | Se configura, pero ninguna regla la usa | No existe; el pase avisa si vale «no» |

Defectos del origen que no se copiaron: el inspector necesitaba permiso de captación, el decreto en PDF no
verificaba la habilitación, las fotos tenían dirección pública, no se podía volver a inspeccionar, la firma
podía quedar vacía y la cola del celular nunca se vaciaba.

## Identidades y permisos

Los usuarios son distintos en cada sistema. No se copian contraseñas, sesiones ni claves.

| suite-tarjeta | 1908 |
| --- | --- |
| `comercio:gestionar` | Integrante de la oficina de Comercio (`exigir_opera`) |
| `inspeccion:ejecutar` | Fila en `inspector`, reconocida por correo verificado |
| `callejero:gestionar` | Integrante de la oficina de Comercio |
| Solo lectura | Oficina de consulta (`exigir_ve`) |

## Reclamos derivados

`PUT`, `GET` y `DELETE /api/v1/integraciones/derivaciones/{uuid del reclamo}` con la cabecera
`X-Clave-Integracion`. Con `MUNICIPAL_DERIVACIONES_CLAVE` vacía está apagado. En el servidor solo está publicada
la web, así que el pedido entra por `apps/web/src/app/api/v1/integraciones` y la API controla la clave.

- `PUT` recibe `codigo`, `detalle`, `domicilio` y, si hay, `referencia`, `lat` y `lon`. Cualquier otro campo se
  rechaza: no tiene que llegar ningún dato de quien reclamó. Repetirlo no duplica.
- `GET` devuelve `codigo`, `estado` e `inspeccionada_en`. El detalle de la visita no sale de 1908.
- `DELETE` anula el pedido.
- El reclamo y sus avisos al vecino son de Riva+; la ruta y la visita son de 1908. Ninguno escribe lo del otro.

## Enlaces

| Origen | Destino |
| --- | --- |
| `comercio…/habilitacion`, `/tramites` | `gestion…/habilitacion` |
| `comercio…/habilitacion?codigo=SOL-…` | la misma dirección en 1908, que abre el seguimiento |
| `comercio…/seguimiento`, `/habilitacion/seguimiento` | `gestion…/habilitacion/seguimiento` |
| `comercio…/verificar`, `/verificar-habilitacion` | `gestion…/verificar-habilitacion` |
| `comercio…/`, `/orientador`, `/requisitos`, `/visita-asesor` | Quedan en Riva+ |

Los QR del origen se arman con `TARJETA_PUBLIC_BASE_URL`. Si apunta a `rivaplus…`, hoy responden 404 y hace
falta la misma redirección en ese dominio. Verificarlo en el servidor.

## Corte

Antes del día: versión instalada, ensayo con la copia real, usuarios creados, visita completa probada en un
celular, reglas confirmadas por Comercio y **correo real configurado** (`infra/pruebas/compose.yml` manda los
correos a un buzón de prueba, y los vecinos no los recibirían).

1. Los inspectores mandan lo pendiente y cierran sus rutas en la app actual.
2. Se bloquea la escritura de Comercio en el origen y el formulario público avisa.
3. Copia de las dos bases y del volumen `contenido`, restaurada aparte para comprobarla.
4. Ensayo final. Si da error, se reabre el origen y se termina ahí.
5. `--aplicar`, una sola vez. No es un pase por diferencias.
6. Redirecciones 302.
7. Aceptación de Comercio: cantidades, papeles de tres solicitudes, un QR y un SOL viejos, una solicitud
   nueva y una visita.

Falta definir responsable, día y horario. Cada paso real necesita autorización escrita del usuario.

**Vuelta atrás.** Si nadie trabajó en 1908: `deshacer --lote … --aplicar`, sacar las redirecciones y reabrir el
origen. Si ya se trabajó, `deshacer` se niega: se corrige hacia adelante o se listan los datos nuevos y se
cargan a mano en el origen. No se restaura una copia vieja encima de actividad nueva.

El origen queda disponible hasta la aceptación. Retirarlo es otra orden.
