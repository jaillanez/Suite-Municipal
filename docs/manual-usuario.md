# Manual de uso

Cubre lo que el sistema hace hoy. Se amplía con cada módulo.

## Ingresar

1. Abrir la dirección del sistema y hacer clic en **Ingresar con mi usuario**.
2. Escribir el usuario institucional (o el correo) y la contraseña. Es el mismo usuario de los otros
   sistemas del municipio. El ícono del ojo muestra u oculta lo escrito.
3. Al ingresar se ve el **Inicio**.

Si aparece **Sin acceso**, el usuario existe pero no tiene permiso para suite-municipal: pedirlo al
administrador del sistema.

## Olvidé mi contraseña

1. En la pantalla de ingreso, clic en **¿Has olvidado tu contraseña?**
2. Escribir el usuario o el correo y enviar. El mensaje es siempre el mismo, exista o no la cuenta.
3. Abrir el correo recibido y seguir el enlace. Sirve **una sola vez** y vence a los **30 minutos**.
4. Escribir la nueva contraseña dos veces. Tiene que tener al menos 10 caracteres y no puede ser el
   usuario, el correo ni una de las 3 anteriores.
5. Al guardarla, el sistema ingresa directamente.

Si el enlace venció o ya se usó, pedir uno nuevo desde el paso 1.

## Inicio

Muestra con qué usuario y roles se ingresó, si el sistema funciona con normalidad, accesos directos y
los módulos que se van a incorporar.

## Configuración

Desde el menú, **Configuración**. Muestra el nombre del municipio y la provincia, con la fecha y la
persona de la última modificación.

- Solo los **administradores** ven el botón **Modificar**. Se abre un formulario; **Guardar** aplica
  el cambio y **Cancelar** lo descarta.
- Cada cambio queda registrado con el usuario, la fecha, el valor anterior y el nuevo.
- Los demás usuarios ven los datos sin poder cambiarlos.

## Configuración: papeles y rubros de proveedores

En **Configuración** hay dos listas más, que arma el municipio:

- **Documentación exigida a proveedores**: los papeles que se piden para inscribirse. Para cada uno
  se indica si es obligatorio y si tiene fecha de vencimiento (en ese caso el proveedor la tiene que
  informar y no se acepta un papel vencido). Un papel no se borra: se desmarca «Se sigue pidiendo».
- **Rubros de proveedores**: lo que el proveedor puede marcar al inscribirse. **Sin rubros cargados
  el formulario público no se abre.** Un rubro no se borra: se desmarca para dejar de ofrecerlo.

Solo los administradores pueden agregar o modificar. Cada cambio queda registrado.

## Registro de proveedores

Sin la inscripción aprobada, un proveedor **no puede venderle al municipio ni ser invitado a
cotizar**.

### Cómo se inscribe un proveedor (público, sin cuenta)

1. En la página pública, **Inscribirme como proveedor** (dirección `/proveedores`).
2. Completa sus datos (CUIT, razón social, domicilio fiscal, contacto, condición frente al IVA,
   Ingresos Brutos), marca sus rubros y adjunta los papeles (PDF, JPG o PNG, hasta 5 MB cada uno).
3. Al enviar recibe un correo con un **enlace personal** para seguir el trámite. El enlace vence a
   los 60 días y cada correo nuevo trae uno nuevo (el anterior deja de servir).
4. Si alguien vuelve a presentar el mismo CUIT, no se cambia nada: el aviso va al correo que ya
   estaba registrado.

### Cómo se revisa (personal con el rol «Registro de proveedores»)

1. Menú **Proveedores**. La bandeja abre en **Para revisar**; se puede filtrar por estado y buscar por
   razón social, nombre de fantasía o CUIT. El **Inicio** muestra los totales.
2. Abrir un proveedor: se ven sus datos, sus rubros y sus papeles (clic en el archivo para abrirlo).
3. Elegir el paso. Cada uno pide confirmación y le avisa al proveedor por correo:

| Estado actual | Pasos posibles |
| --- | --- |
| Presentada | **Inscribir**, **Observar** (con motivo), **Rechazar** (con motivo) |
| Observada | **Rechazar** (con motivo). Para seguir, el proveedor corrige con su enlace y vuelve a «Presentada» |
| Inscripto | **Suspender** (con motivo) |
| Suspendido | **Inscribir** |
| Rechazada | El proveedor puede presentar una solicitud nueva |

El motivo lo lee el proveedor. Todo queda registrado con el usuario y la fecha.

## Salir

Botón **Salir**, arriba a la derecha. Cierra la sesión en este sistema y en el ingreso único.
