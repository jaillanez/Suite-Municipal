# Manual de uso

Sistema: **1908 — Sistema de Gestión Municipal de Rivadavia**.

Cubre lo que el sistema hace hoy. Se amplía con cada módulo.

## Ingresar

1. Abrir la dirección del sistema y hacer clic en **Ingresar con mi usuario**.
2. Escribir el usuario institucional (o el correo) y la contraseña. Es el mismo usuario de los otros
   sistemas del municipio. El ícono del ojo muestra u oculta lo escrito.
3. Al ingresar se ve el **Inicio**.

Si aparece **Sin acceso**, el usuario existe pero no tiene permiso para este sistema: pedirlo al
administrador del sistema.

## Olvidé mi contraseña

1. En la pantalla de ingreso, clic en **¿Olvidaste tu contraseña?**
2. Escribir el usuario o el correo y enviar. El mensaje es siempre el mismo, exista o no la cuenta.
3. Abrir el correo recibido y seguir el enlace. Sirve **una sola vez** y vence a los **30 minutos**.
4. Escribir la nueva contraseña dos veces. Tiene que tener al menos 10 caracteres y no puede ser el
   usuario, el correo ni una de las 3 anteriores.
5. Al guardarla, el sistema ingresa directamente.

Si el enlace venció o ya se usó, pedir uno nuevo desde el paso 1.

## Inicio

Muestra con qué usuario y roles se ingresó, si el sistema funciona con normalidad, accesos directos y
los módulos que se van a incorporar.

## Fechas y archivos

- Las fechas se escriben **día/mes/año** en cualquier computadora. Se puede escribir solo los números
  (22122026) y las barras aparecen solas, o elegir el día con el ícono del calendario.
- Las horas van de 00:00 a 23:59 (14:30, no 2:30 p. m.).
- Para adjuntar, clic en **Elegir archivo** o arrastrar el archivo hasta el recuadro.

## Configuración

El nombre del municipio (Rivadavia) y la provincia (San Juan) son fijos: el sistema es solo para
esta municipalidad, así que no aparecen en Configuración ni se pueden cambiar desde la aplicación.

## Configuración: asistente de IA de expedientes

Solo administradores. **Asistente encendido** (apagado de entrada: no se manda nada al servicio de
IA), **Oficinas que lo usan** (ninguna marcada = todas), **Tope de gasto por mes** en dólares (al
llegar, deja de responder hasta el mes siguiente), precios del servicio por millón de tokens (para
calcular el gasto) y **Avisar si un expediente lleva más de… días** en una oficina (vacío = no
avisa). **Leer el texto de los PDF adjuntos** (apagado de entrada): encendido, el asistente también
manda el texto de los PDF del expediente, con los datos personales ocultos; los PDF escaneados no
tienen texto y las fotos no se leen. Arriba se ve el gasto del mes y cuántos borradores se usaron tal cual, con cambios o se
descartaron. Cada pedido queda en la auditoría.

## Configuración: membrete y modelos de nota

Solo administradores.

- **Membrete de las notas**: dos logos, **Logo de las notas** (va arriba a la izquierda en las
  notas) y **Escudo de los decretos** (va centrado, con «Municipalidad de Rivadavia – San Juan»,
  en los decretos). Se elige una imagen PNG o JPG de hasta 2 MB y se toca **Subir** (o
  **Reemplazar**); **Quitar** la saca. Sin logo, la nota lleva el membrete escrito. Cuando cambie
  la gestión, alcanza con reemplazar la imagen. El logo de las notas ya viene cargado (el de
  «Rivadavia Cumple», el mismo que usa Riva+); el escudo hay que subirlo.
- **Modelos de nota**: la lista que aparece en **Usar un modelo** al escribir una actuación.
  **Agregar un modelo** abre el mismo editor con formato; **Modificar** y **Borrar** en cada uno.
  En el texto, {expediente}, {asunto} y {oficina} se completan solos; lo que va entre
  [corchetes] lo completa quien escribe la nota.
  En **Cuándo se sugiere solo** se marca si es la nota que inicia el expediente, el tipo de
  trámite, la oficina que lo escribe y palabras del asunto (separadas por coma). Al escribir una
  nota, el sistema pone el modelo que mejor coincide; lo que se deja vacío no cuenta.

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

## Contabilidad

Menú **Contabilidad**. Cualquier usuario puede consultar; para agregar, modificar o importar hace
falta el rol **Contabilidad**. Nada se borra: lo que ya no se usa se da de baja (queda tachado y se
puede volver a activar). Cada cambio queda registrado con el usuario y la fecha.

### Plan de cuentas

Es el mismo plan de cuentas de suite-tarjeta: la lista de partidas del presupuesto.


- Están cargadas las **151 partidas de gastos** del presupuesto y la ejecución oficiales 2025/2026
  (las mismas que usa suite-tarjeta).
- El código tiene 11 dígitos y se muestra como `2-01-02-01-01-02`. Las de gastos empiezan con 2 y
  las de recursos con 1. Los primeros 5 dígitos de un gasto indican su **objeto del gasto**.
- Una partida de gastos es **directa** (de un solo sector) o **compartida** (la usan varios).
- Se puede buscar por código o descripción (sin importar tildes) y filtrar por tipo, objeto del
  gasto y sector, incluidas «Solo compartidas» y «Directas sin sector».
- **Agregar partida** / **Modificar**: el código no se cambia después de crearla.

### Objetos del gasto y sectores

- Objetos del gasto: Personal, Bienes y Servicios, Transferencias, Mantenimiento, Trabajos
  Públicos y Bienes de Capital.
- Sectores: Intendencia, Gobierno, Hacienda, Obras, Servicios, Acción Social, Concejo Deliberante,
  Juzgado de Faltas Municipal y Asesoría General Municipal.
- No se puede dar de baja un sector o un objeto que tiene partidas activas.

### Cuentas patrimoniales

- Cuentas de activo, pasivo y patrimonio para los asientos del libro diario. No están en
  suite-tarjeta: empiezan vacías. Mientras no se carguen, los asientos pueden usar las partidas de
  recursos y de gastos.
- **Importar planilla**: guardar la planilla como CSV con los títulos
  `Código;Nombre;Código padre;Imputable`. «Código padre» es la cuenta de arriba (vacío en las de
  primer nivel); «Imputable» es sí o no. Primero se **revisa** la planilla; si hay un solo error se
  muestra la fila y no se importa nada. Si está bien, **Importar N cuentas**.
- **Agregar cuenta**: elegir la cuenta superior, el código, el nombre y si recibe movimientos
  (imputable). Una cuenta imputable no puede tener cuentas debajo.
- Para dar de baja una cuenta, primero hay que dar de baja las que tiene debajo.

### Libro diario

Lo **registra** un integrante de la oficina de **Contaduría** (la que figura en Gasto →
Configuración). Lo **consultan** Contaduría, Auditoría, quien tiene el rol Contabilidad y los
administradores.

- Cada asiento tiene fecha, concepto y dos o más líneas. Cada línea va al **Debe** o al **Haber**
  de una cuenta patrimonial imputable o de una partida. El Debe y el Haber tienen que sumar lo mismo:
  mientras se carga, la pantalla muestra la diferencia.
- **Nuevo asiento**: elegir la fecha (no puede ser posterior a hoy), escribir el concepto y cargar
  las líneas (**Agregar línea** para más de dos). Los importes se escriben como `1.234,56`.
- El número lo da el sistema: correlativo por **ejercicio** (año calendario), desde 1 cada año.
  Ejemplo: `15/2026`.
- Un asiento **no se modifica ni se borra**. Si está mal, **Anular** (con el motivo): el sistema
  registra un **contraasiento** con fecha de hoy, las mismas cuentas y el Debe y el Haber al revés.
  Los dos quedan en el diario y se compensan. Después se carga el asiento correcto.
- Se elige el período (desde / hasta) y se puede **Imprimir**.

### Asientos de Tesorería

Tesorería no escribe en el diario: el libro banco **propone** un asiento por cada movimiento
(cobros, pagos a proveedores con sus retenciones, débitos y créditos del banco, transferencias entre
cuentas), con las cuentas vinculadas en **Tesorería → Configuración → Vínculos contables**.

1. Elegir la cuenta bancaria y el período, y **Ver**.
2. Revisar cada asiento propuesto. Los que tienen todas las cuentas vinculadas vienen tildados; los
   que no, dicen qué falta vincular y no se pueden pasar.
3. **Pasar al libro diario**. Cada asiento toma la fecha del movimiento y no se puede pasar dos veces
   (la conciliación muestra «en el diario: asiento n.º …»).

Si Tesorería anula un movimiento que ya estaba en el diario, esta pantalla avisa qué asiento hay
que anular.

### Libro mayor

Elegir una cuenta (patrimonial o partida) y el período. Muestra el saldo anterior, cada movimiento
con su asiento y el saldo acumulado: **(D)** deudor cuando el Debe supera al Haber, **(A)** acreedor
al revés. Los asientos anulados y sus contraasientos aparecen los dos.

### Balance de sumas y saldos

Para el período elegido, cada cuenta con movimientos: total del Debe, total del Haber, saldo
deudor o acreedor. Arriba dice si **cuadra** (el Debe total igual al Haber total). Tocar una cuenta
abre su mayor.

## Presupuesto

Menú **Presupuesto**. Sirve para preparar el anteproyecto del año siguiente entre los sectores y
Hacienda. Lo ve quien tiene el rol **Presupuesto** (Hacienda) o quien Hacienda habilitó como
responsable de un sector. Los demás ven el aviso «Todavía no participás».

### Hacienda: preparar el ejercicio

1. **Configuración** → **Abrir ejercicio**: el año y la **pauta** (porcentaje de aumento general).
   Solo puede haber un ejercicio en preparación.
2. **Responsables**: agregar a cada responsable con su nombre, su correo (el mismo con el que
   ingresa) y su sector.
3. Opcional: revisar los **catálogos** (tipos, rubros, unidades, frecuencias) y qué sectores usan
   cada partida **compartida**.

### Sector: necesidades y proyección

- **Necesidades**: **Nueva necesidad** con descripción, cantidad, unidad, frecuencia y precio; el
  total se calcula solo. Se guarda como borrador y se **envía a Hacienda** con una fundamentación.
  Si Hacienda la devuelve, se ve su motivo, se corrige y se vuelve a enviar.
- **Proyección**: una fila por cada partida del sector. La base es el crédito vigente del año
  anterior más la pauta (en las compartidas hay que poner un monto propio con su justificación). Se
  le suman las necesidades aprobadas. **Enviar a Hacienda** deja las bases fijas.

### Hacienda: revisar y cerrar

- Desde **Resumen** se ve cada sector: **Revisar necesidades** (aprobar eligiendo la partida, o
  devolver con el motivo) y **Revisar proyección** (aprobar o devolver).
- **Consolidado y cierre**: totales por partida, por sector y por objeto del gasto, y las
  partidas que nadie usa. **Cerrar** guarda una versión; mientras está cerrado nadie puede
  modificar. **Reabrir** pide un motivo y la versión anterior queda guardada.

## Expedientes

Menú **Expedientes**. Lo usa Mesa de Entradas (rol **Expedientes**) y las personas que Mesa de
Entradas sumó a una oficina. Cada oficina ve solo los expedientes que pasaron por ella. Mesa de
Entradas y los administradores ven todos: el administrador, desde **Buscar**, consulta cualquier
expediente y su estado, pero no puede actuar. Los demás ven el aviso «Todavía no integrás ninguna
oficina».

### Mesa de Entradas

- **Oficinas e integrantes**: agregar o editar oficinas (código corto, nombre y **Letra del
  expediente**, por ejemplo la «D» de 8192-D-2026) y sumar a cada
  persona con su nombre y el correo con el que ingresa. Una oficina que tiene expedientes en
  trámite o pases sin recibir no se puede desactivar.
- **Registrar carátula** (en **Mi bandeja**): oficina iniciadora y asunto. **La letra sale sola**
  de la oficina iniciadora: de entrada es el código de la oficina (por ejemplo, 1-CONT-2026 si
  inicia Contaduría) y se puede cambiar con **Editar** en **Oficinas e integrantes**.
  **El número lo da el sistema** al registrar: es correlativo en el año y vuelve a empezar en 1 cada 1 de enero (por
  ejemplo, 1-D-2027, 2-D-2027…). La fecha es la de hoy. Aunque varias personas registren al mismo
  tiempo, nunca se repite un número ni se saltea uno. El expediente queda en la oficina iniciadora.
  Registrar la carátula **no** habilita a Mesa de Entradas a actuar: la primera actuación (por
  ejemplo, la nota del pedido) y el primer pase los hacen los integrantes de la oficina iniciadora.
  Si quien abre el expediente no integra esa oficina, la pantalla lo avisa y ofrece el enlace para
  sumar integrantes.
- **Expediente anterior que ya tiene número**: para cargar uno que viene en trámite del sistema de
  escritorio, se marca **Es un expediente anterior que ya tiene número** y se escriben su número,
  letra, año, fecha y las **Fojas que ya tiene en papel**. El número automático nunca repite uno
  cargado así.
- **Numeración de expedientes** (en **Oficinas e integrantes**): muestra el próximo número. Solo
  para el cambio de sistema: si el sistema anterior ya numeró expedientes este año, con **Cambiar**
  se pone el que sigue (por ejemplo, 8193). No puede quedar por debajo de un número que el sistema
  ya dio.
- **Tipo de trámite** (al registrar la carátula): por ejemplo **Compra**. Con tipo, el expediente
  sigue el recorrido de oficinas de ese trámite (ver «Recorridos de trámites» más abajo). **Sin
  tipo**, el pase es libre como siempre. A un expediente sin tipo (por ejemplo, uno registrado antes)
  se le puede dar uno con **Elegir tipo de trámite** en **Otras acciones** (Mesa de Entradas o la
  oficina que lo tiene); empieza en el paso que corresponde a la oficina donde está. El tipo no se
  cambia después.
- **Desarchivar**: solo Mesa de Entradas, con un motivo. Vuelve a la última oficina que lo tuvo.

### Cada oficina

- **Mi bandeja**: **Para recibir** (pases que llegaron), **En mi oficina** y **Enviados, sin recibir**.
- Al abrir un expediente se ve la carátula, dónde está y todas sus actuaciones con sus fojas.
- **Agregar actuación**: el texto, cuántas fojas ocupa y, si hace falta, archivos PDF, JPG o PNG.
  Una vez agregada no se puede cambiar. El texto se escribe como en un procesador de textos: la
  barra de arriba tiene **Negrita**, **Cursiva**, **Subrayado**, alinear a la izquierda, centrar,
  a la derecha o **Justificar**, **Sangría de primera línea**, listas con viñetas o numeradas y
  **Deshacer**/**Rehacer**. El membrete, el lugar y la fecha y el bloque de firma no se escriben: los
  agrega el sistema.
- **Modelo sugerido**: al abrir la nota ya aparece escrito el modelo que corresponde al momento
  del expediente (por ejemplo, la nota de pedido si es la nota inicial de una compra, o el
  dictamen si el expediente está en Asesoría Letrada). Arriba dice cuál es y por qué. **Empezar en
  blanco** lo saca. Los modelos salen de expedientes reales del municipio (eximición de tasas y
  compra). El número de expediente, el asunto y la oficina salen escritos; lo que el sistema no
  sabe (por ejemplo **[apellido y nombre]** o **[nomenclatura]**) queda entre corchetes para
  completarlo.
- **Buscar otro modelo**: se escribe en el buscador y aparecen los que coinciden, aunque haya
  errores de ortografía («exsimision decreto» encuentra el decreto de eximición). Se elige con las
  flechas y Enter, o tocándolo. **Volver a lo que había** deshace el cambio.
- En cada actuación hay tres enlaces: **Imprimir** (abre la nota en PDF para imprimir), **PDF**
  (la baja con membrete, foja, lugar y fecha, firma y huella) y **Word** (una copia .docx para
  editar aparte; lo que vale es lo registrado en el expediente, la copia no lo cambia).
- **Dar pase**: elegir la oficina y escribir la providencia. El expediente queda en pase hasta que
  la otra oficina toque **Recibir expediente**. Si el pase fue a la oficina equivocada y todavía
  no lo recibieron, **Anular pase** con el motivo.
- **Desde el celular**: las ventanas ocupan toda la pantalla y los botones (**Cancelar**,
  **Registrar**…) quedan siempre abajo. Debajo del asunto, del texto de la actuación y de la
  providencia hay un botón **Dictar**: se toca, se habla y el texto se va escribiendo en el campo. Se puede hacer pausas: sigue escuchando hasta tocar **Terminar de dictar** (o se apaga solo tras un minuto en silencio). Después se puede corregir. La primera vez el navegador pide permiso para usar el micrófono.
  Anda en Chrome, Edge y Safari, y solo con la dirección segura (https); en otros navegadores el
  botón no aparece y se puede usar el micrófono del teclado del celular. El dictado lo hace el
  propio navegador (Google en Chrome, Apple en Safari), no el sistema municipal: no dictar datos
  personales sensibles.
- **Archivar**: con un motivo, cuando el trámite terminó.
- **Buscar**: por número (por ejemplo 8192-D-2026) o por palabras del asunto, y por estado u oficina.

### Recorridos de trámites (expedientes con tipo)

- La pestaña **Recorridos de trámites** dibuja el recorrido de cada tipo como un diagrama de flujo:
  **Inicio** (óvalo azul) → **pasos** (cajas celestes: qué oficina y qué hace) → **decisiones**
  (rombos con una pregunta y salidas «Sí» / «No») → **Fin** (óvalo verde). Arriba se elige el tipo.
  Los recorridos largos se ven en filas de cuatro cajas, como un texto: al final de cada fila la
  flecha baja y sigue al principio de la siguiente.
  Viene cargado el de **Compra** (15 pasos, del circuito del expediente 8192-D-2026): oficina que
  inicia (nota y pedido confirmado) → Intendencia (aprobación) → Hacienda → Compras (cuadro
  comparativo) → Contaduría (preventiva) → Hacienda (factibilidad) → Auditoría → Asesoría Letrada
  (dictamen) → Intendencia (decreto) → Compras (orden de compra) → Suministro (remito) → Compras (facturas) → Contaduría
  (compromiso y orden de pago) → Auditoría (concomitante) → Tesorería (pago y recibo).
- Tocando una caja se ve qué pide para dar el pase y su plazo. Las oficinas solo consultan.
- **Mesa de Entradas arma los recorridos:**
  - **+ Nuevo tipo de trámite**: nombre (por ejemplo «Pago a proveedores») y código corto (por
    ejemplo PAGO). Arranca con Inicio → nota de la oficina que inicia → Fin.
  - **+ Paso**, **+ Decisión**, **+ Fin** agregan cajas; se acomodan arrastrándolas, o con
    **Acomodar en filas**, que las ordena solas de a cuatro por fila siguiendo las flechas (después
    se pueden seguir moviendo a mano; queda guardado con **Guardar recorrido**, sin versión nueva).
  - Para unir dos cajas, se arrastra desde un punto del borde de una hasta la otra. Las flechas que
    salen de una decisión se llaman «Sí» y «No» solas; la respuesta se puede cambiar tocando el rombo
    o la flecha.
  - Tocando un paso se elige la **oficina** (o «la oficina que inicia el expediente»), **qué hace**,
    **qué tiene que estar hecho** para dar el pase (solo lo que el sistema comprueba solo) y el
    **plazo**. Tocando una caja o flecha aparece el botón para borrarla.
  - **Guardar recorrido**. Si algo está mal, el sistema dice qué corregir (por ejemplo «Del paso
    «Dictamen» tiene que salir una sola flecha»). Si se cambió cómo funciona (cajas, oficinas,
    requisitos o flechas) se guarda una **versión nueva**; si solo se movieron cajas o cambiaron
    plazos, se actualiza la vigente.
  - **Nombre o baja**: cambia el nombre del tipo o lo da de baja (deja de ofrecerse en la carátula;
    los expedientes que ya lo tienen siguen).
- **Decisiones**: la contesta la oficina que da el pase. En **Dar pase**, el campo **Respuesta de la
  decisión y oficina** ofrece cada rama (por ejemplo «¿Necesita dictamen? No → Contaduría») y el
  pase va por la elegida. La respuesta queda registrada en la auditoría.
- En el expediente, **Recorrido del trámite** muestra los pasos hechos, el actual y los que siguen;
  **Ver el recorrido dibujado** abre el diagrama con el paso actual resaltado en naranja.
  En **Próximo paso**, la lista **Para pasar a …** dice qué está hecho y qué falta.
- **Dar pase a …** aparece recién cuando está todo lo del paso, y va solo a la oficina que sigue.
  Si falta algo, el sistema no deja pasar y dice qué falta (por ejemplo «Falta la aprobación de
  Intendencia»).
- **Registrar la aprobación**: aparece cuando el paso pide el OK de la oficina que tiene el
  expediente (por ejemplo, Intendencia). Queda como una actuación «Aprobación».
- **Devolver**: a una oficina anterior del recorrido, con motivo obligatorio (por ejemplo «Falta la
  firma en la nota»). Al recibirlo, esa oficina vuelve a su paso y tiene que cumplir de nuevo lo que
  pide (por ejemplo, agregar una actuación nueva). Las aprobaciones ya dadas se conservan.
- Cada expediente sigue la versión del recorrido con la que empezó: si el recorrido cambia, los que
  están en trámite no se desordenan.

### Plazos por paso

- En **Recorridos de trámites**, Mesa de Entradas toca un paso del dibujo, escribe los **días
  hábiles** en **Plazo en días hábiles** y toca **Guardar recorrido**. Son los días que tiene esa
  oficina (de 1 a 365; vacío = sin plazo). Se cuentan de lunes a viernes desde el día siguiente a que el expediente llegó a la oficina. Los
  feriados todavía no se descuentan. Si dos pasos seguidos son de la misma oficina, los plazos se
  suman. El cambio rige también para los expedientes que ya están en ese paso.
- En el expediente, debajo del título del recorrido: **Vence el …** (faltan N días hábiles), **El
  plazo vence hoy** o, en rojo, **Plazo vencido el …** con los días de atraso. Lo mismo aparece en
  la bandeja, y el inicio muestra cuántos de mis oficinas tienen el **plazo vencido**.
- El plazo no frena nada: es un aviso. Al dar pase, la oficina siguiente empieza con su propio
  plazo cuando lo recibe.

### Conservación de archivados

- En **Recorridos de trámites**, Mesa de Entradas toca **Definir conservación** en cada tipo de
  trámite (y en **Expedientes sin tipo**) y escribe cuántos **años** se guarda el expediente
  después de archivado (de 1 a 100; vacío = sin definir). No vienen cargados: los decide el
  municipio.
- Un expediente archivado muestra **Conservar hasta el …** (o **Cumplió el plazo de
  conservación**). Si se desarchiva, deja de contar; al volver a archivarlo cuenta desde la nueva
  fecha.
- Pestaña **Archivo** (Mesa de Entradas): todos los archivados, del más viejo al más nuevo, y el
  filtro **Cumplieron el plazo de conservación**. El sistema no borra nada: la lista sirve para
  decidir qué hacer con ellos.

### Expedientes reservados

- Mesa de Entradas, en **Otras acciones**, toca **Marcar como reservado** y escribe el motivo
  (por ejemplo, un sumario). Desde ahí el expediente lo ven solo Mesa de Entradas y las oficinas
  por las que pasó: los administradores que consultan todos los expedientes ya no lo ven (ni en la
  búsqueda ni en compras, gasto o tesorería). El asistente de IA no lo procesa.
- El expediente muestra el aviso **Expediente reservado** con el motivo, quién lo marcó y cuándo;
  en las listas aparece **Reservado** y el PDF dice RESERVADO.
- **Quitar la reserva** (también con motivo) lo vuelve a la visibilidad normal. Las dos acciones
  quedan en la auditoría.

### Vincular y agregar expedientes

- **Vincular expediente** (sección **Expedientes vinculados**): la oficina que tiene el
  expediente, o Mesa de Entradas, escribe el número completo del otro (por ejemplo 12-INT-2026) y
  el motivo. Solo deja anotada la relación: cada uno sigue su camino. **Quitar vínculo** la saca
  (con motivo).
- **Agregar un expediente**: une otro expediente que está en la misma oficina a este (el
  principal). Queda una actuación de **Agregación** en los dos: en el principal se cuentan las
  fojas del agregado a continuación (por ejemplo, un agregado de 3 fojas ocupa las fojas 4 a 6), y
  el agregado pasa al estado **Agregado a otro expediente**: no se actúa en él, viaja con el
  principal y lo ven las oficinas por donde pasa el principal.
- **Desagregar** (solo Mesa de Entradas, en el agregado): vuelve a circular solo, en la oficina
  que tiene el principal. Las fojas ya contadas en el principal quedan como están.
- Solo se muestran los vínculos con expedientes que la persona puede ver.

### Firma electrónica e integridad

- **Mi clave de firma** (pestaña de Expedientes): cada persona crea su clave de firma, distinta de la
  de ingreso (al menos 6 caracteres; el ojo muestra lo escrito). Para cambiarla pide la actual. Si la
  olvida, Mesa de Entradas la borra en esa misma pestaña y la persona crea una nueva.
- Al agregar una actuación, una aprobación, un pase, una devolución, o al archivar, aparece **Clave
  de firma**: con ella la actuación queda **Firmada electrónicamente** a nombre de quien la escribe.
  Es firma electrónica (Ley 25.506, art. 5), no firma digital con certificado. Tras 5 claves
  equivocadas seguidas se bloquea 15 minutos.
- **Firma obligatoria**: Mesa de Entradas la activa en **Mi clave de firma** (arranca opcional).
  Con la firma obligatoria nadie puede actuar sin su clave. Conviene activarla cuando todos ya
  crearon la suya.
- **Huella**: cada actuación guarda una huella (un código que cambia si se toca una sola letra),
  encadenada con la anterior, y cada archivo la suya. En **Otras acciones**, **Verificar
  integridad** recalcula todo y avisa si algo se cambió, se borró o se reordenó por fuera del
  sistema. Las actuaciones anteriores al 12/12/2026 tienen huella desde ese día.
- **Descargar expediente completo (PDF)**, en **Otras acciones**: un solo PDF con la carátula, el
  índice de actuaciones (fecha, oficina, autor, fojas, firma), los pases, el texto de cada actuación
  con su huella y, al final, cada archivo (los PDF con todas sus hojas, las fotos una por hoja),
  precedido por una hoja que dice de qué actuación es. Al armarlo se verifica la integridad y el
  resultado queda escrito en la carátula. Queda registrado quién lo descargó. Lo puede descargar
  quien puede ver el expediente.

### Pantalla del expediente y asistente

- Arriba, la carátula, dónde está y hace cuántos días. Si es una compra, una **barra con las
  etapas** (pedido, cotización, preventiva, Auditoría, dictamen, decreto, orden con remito y factura,
  compromiso, orden de pago, pago) y **Próximo paso**: qué falta y qué oficina lo hace. Cuando le toca a otra
  oficina, el botón dice a cuál pasarlo (por ejemplo **Dar pase a Contaduría**) y viene con esa
  oficina elegida (se puede cambiar).
- **El botón principal dice qué sigue**: en un expediente recién caratulado, **Agregar la nota
  inicial**; en una compra, el paso concreto (por ejemplo **Hacer la imputación preventiva**, que
  lleva a la pantalla donde se hace). Si no hay un paso que sugerir, **Agregar actuación**.
- **Texto sugerido en gris**: al escribir la actuación o la providencia aparece un texto en gris
  (como el autocompletado de un chat). Con **Tab**, o tocando **Usar el texto sugerido** en el
  celular, queda escrito y se corrige como cualquier texto. Si se escribe otra cosa, desaparece.
  No usa IA: sale de **Configuración → Textos sugeridos del expediente**, donde un administrador
  los modifica.
- **Archivos y fotos**: **Subir archivos** (PDF, JPG o PNG) y **Sacar foto**, que en el celular
  abre la cámara del teléfono y en la computadora abre la cámara web en una ventana (**Tomar la
  foto**; la primera vez el navegador pide permiso). Lo elegido aparece en una lista y se puede quitar con la cruz antes de agregar.
- Si un administrador lo configuró, aparece el aviso «Lleva N días en … sin moverse».
- **Asistente de IA** (solo si un administrador lo encendió): en el panel **Asistente**,
  **Resumir el expediente** da en pocas líneas qué se pide, en qué está, qué falta y lo que
  conviene revisar. **Hacer una pregunta** permite preguntar algo del expediente (por ejemplo
  «¿qué proveedor ganó y por cuánto?»): responde solo con lo que está en el expediente y dice en
  qué actuación o archivo lo encontró. En **Agregar actuación** y **Dar pase**, **Redactar con IA**: se escribe qué
  tiene que decir (por ejemplo «para la factibilidad financiera») y se toca **Redactar**; el
  borrador queda en el campo de texto. **Deshacer** vuelve a lo que estaba escrito. **El
  borrador no se guarda solo**: hay que revisarlo, corregirlo y tocar **Agregar** o **Dar
  pase**, y queda a nombre de quien lo confirma. La IA puede equivocarse: verificar números,
  importes y fechas con las actuaciones.
- Para los borradores, el asistente toma como modelo de estilo hasta 3 textos anteriores de la
  misma oficina en otros expedientes del mismo tipo (nunca de expedientes reservados).
- Qué se manda al servicio de IA: número, asunto, oficinas, etapa y el texto de las actuaciones
  (y el de los PDF adjuntos, solo si está encendido en Configuración). Los expedientes reservados
  no se procesan. No se mandan las fotos ni los nombres de quienes firmaron, y antes de enviar se ocultan DNI,
  CUIL de personas, correos, teléfonos y CBU. Aun así, no escribir datos sensibles en la
  indicación.

## Compras

Menú **Compras**. Muestra las compras de los expedientes que pasaron por tu oficina, desde que se arma
el pedido hasta que se paga.

### Encontrar una compra

- Al entrar se ve lo que está **En tu oficina**. Si no hay nada, se ven todas.
- Los recuadros cuentan las compras de cada etapa: en preparación, camino a Compras, para cotizar,
  cotizando, en autorización, esperando la entrega, para cargar facturas, en pago y terminadas.
  Tocá uno para ver su lista, con lo que más espera primero.
- **Demoradas** aparece solo si un administrador fijó en **Configuración** (asistente de expedientes)
  a partir de cuántos días avisar.
- **Buscar** acepta el número de pedido o de expediente, el asunto, un artículo o un proveedor. En
  **Más filtros**: oficina que pide, rubro, fechas e importe (lo adjudicado o, si todavía no se
  adjudicó, el valor estimado).

### Seguir una compra

Al abrirla se ven las etapas del circuito, **qué falta** y qué oficina lo hace, hace cuánto que el
expediente está donde está, y los **importes**: estimado, adjudicado, imputado, facturado, orden de
pago y pagado. Si el pedido tiene partida sugerida, también el saldo que le queda hoy.

### La oficina que pide

1. Abrí el expediente (en **Expedientes**) y, en la sección **Pedido de compra**, tocá
   **Armar pedido**. Elegí el destino (para quién es lo que se compra) y escribí para qué se
   necesita. El sistema le da un número (por ejemplo, Pedido n.º 12/2026).
2. **Editar datos**: rubro, valor estimado, para cuándo y dónde se entrega. En **Presupuesto** podés
   elegir la necesidad que Hacienda le aprobó a tu sector este año; si dejás vacíos la partida o el
   valor estimado, se toman de ella. La partida es una sugerencia y no reserva dinero: la definitiva la
   pone Contaduría en la imputación preventiva.
3. **Agregar artículo**: qué se pide, la cantidad (con coma para decimales, por ejemplo 2,5) y la
   unidad de medida. Se pueden editar o quitar mientras el pedido está en preparación.
4. **Confirmar pedido**: indicá cuántas fojas ocupa. El pedido queda en el expediente como actuación
   con todos sus datos y ya no se puede cambiar. Si falta un dato obligatorio, la pantalla dice cuál.
5. Dale pase al expediente a quien corresponda (por ejemplo, Intendencia) y que siga hasta Compras.

### Compras

Cuando el expediente llega a la oficina de Compras y lo recibe, en el pedido aparecen las acciones:

- **Pedir precios**: elegí a quién invitar (primero aparecen los inscriptos en el rubro del pedido),
  hasta qué día y hora se reciben presupuestos y, si hace falta, las condiciones. Después se puede
  cambiar el plazo o invitar a más. Hasta que venza el plazo no se puede adjudicar.
- **Pedido en PDF**: el pedido de cotización para imprimir o mandar, con los renglones en blanco. El
  botón **PDF** de cada invitado lo saca a su nombre.
- **Enlace**: genera un enlace personal para que el proveedor cargue sus precios desde la computadora
  o el celular, sin usuario. Se muestra una sola vez: copialo y mandáselo solo a él. Si generás otro,
  el anterior deja de funcionar.
- Al lado de cada invitado se ve si presentó presupuesto, si avisó que no cotiza o si no contestó. Si
  avisó por teléfono, anotalo con **No cotiza**.
- Los precios que carga un proveedor con su enlace quedan **cerrados**: nadie los ve hasta que vence el
  plazo. Mientras haya precios cerrados el plazo se puede extender, pero no acortar; vencido, no se
  vuelve a abrir. Compras no puede corregir lo que cargó el proveedor.
- **Cargar presupuesto**: para los que llegan en papel. Proveedor (solo los inscriptos en el registro
  de proveedores), fecha, precio unitario de cada artículo, validez, plazo de entrega, forma de pago y
  el original escaneado. Lo que no cotizó se deja vacío. **Corregir** y **Quitar** sirven para
  arreglar un presupuesto ya cargado.
- Se avisa si un presupuesto está vencido o si el proveedor tiene papeles vencidos en el registro. Es
  un aviso: no impide adjudicar.
- El **cuadro comparativo** marca en verde el menor precio de cada artículo y muestra el total de
  cada presupuesto.
- **Último pagado**: al cargar un presupuesto y en el cuadro se ve el último precio que se pagó por el
  mismo artículo en la misma unidad, cuándo y a quién. Si un precio subió más de lo configurado
  (viene en 20 %), aparece un aviso. No impide adjudicar. Solo compara artículos escritos igual (no
  importan mayúsculas ni acentos) y compras que podés ver.
- **Adjudicar**: cada artículo va al menor precio; si elegís otro presupuesto, escribí el motivo.
  Si nadie cotizó un artículo, marcá **Declararlo desierto**: queda fuera de esta compra y se adjudica
  el resto. Indicá las fojas: el cuadro con el total por proveedor queda en el expediente.
- **Reabrir cuadro**: para corregir después de adjudicar, con un motivo que queda en el expediente.

### Tipo de contratación, pliego y garantías

En cada compra, la sección **Tipo de contratación** es de la oficina de Compras:

- **Elegir tipo**: si hay topes cargados, el sistema sugiere el tipo según el importe (el adjudicado;
  si no hay, el valor estimado; si no, la suma de los menores precios). Para elegir otro hay que
  escribir el motivo. Valen los topes que regían el día en que se eligió.
- Con topes cargados hay que elegir el tipo antes de adjudicar. Si falta algo que el tipo pide (pasa el
  tope, faltan presupuestos, pliego o garantía de oferta del ganador), se puede adjudicar igual con un
  motivo que queda en el expediente, salvo que en Configuración ese tipo no lo deje. Sin topes cargados no se controla nada.
- **Pliego**: si el tipo lo lleva, se sube antes de pedir precios. Después de pedirlos no se puede
  quitar: solo se agregan aclaraciones. Cada proveedor lo baja con su enlace personal.
- **Garantías**: **Registrar garantía** anota la de oferta o la de cumplimiento, con su importe y
  vencimiento; **Devolver**, la fecha en que se devolvió. Si falta la de cumplimiento o hay una
  vencida, el sistema avisa pero no frena la compra.
- **Pedidos parecidos**: avisa si la misma oficina pidió algo del mismo rubro, o el mismo artículo, en
  pocos días. Es solo un aviso.

### Informes

En **Compras → Informes**. Cada persona ve las compras de los expedientes que pasaron por su oficina.

- **Cuánto se gastó**: por proveedor, rubro, oficina o mes, con **Descargar en Excel**. Cada importe
  cuenta en su fecha: lo ordenado, en la de la orden de compra; lo facturado, en la de la factura; lo
  pagado, en la del pago (incluye las retenciones). Lo anulado no cuenta, y de una orden cerrada solo
  cuenta lo entregado. De entrada muestra desde el 1 de enero hasta hoy.
- **Cuánto se tarda**: los días corridos de cada paso, desde que terminó el anterior (incluyen los
  pases), la compra que más tardó y cuántas esperan hoy. Si se entrega en partes, cuenta la primera.
- **Ficha del proveedor**: tocá su nombre en el informe. Muestra qué ganó, si entregó a tiempo y qué se
  le rechazó. Si entregó a tiempo se sabe solo cuando la orden de compra tiene la fecha **Entregar
  antes del**.

### El proveedor

Abre su enlace, ve qué se pide y toca **Cargar mis precios** o **No voy a cotizar**. Puede cotizar solo
algunos artículos y adjuntar su presupuesto firmado. Hasta el cierre puede reemplazarlo entero; por
seguridad, los precios ya mandados no se vuelven a mostrar.

### Administradores

En **Compras → Configuración** se elige cuál es la oficina de Compras y cuántos presupuestos como
máximo lleva un cuadro comparativo (de 1 a 12). También, qué datos son obligatorios para confirmar un
pedido (de entrada, solo para qué se necesita), y si Compras puede mandar los pedidos de precios por
correo. Viene **apagado**: al prenderlo, cada **Mandar por correo** es un correo real al proveedor.
Ahí se fija también en cuántos días se avisa de pedidos parecidos (viene en 30; se puede apagar) y a
partir de qué porcentaje de suba avisa el último precio pagado (viene en 20; se puede apagar).

En **Tipos de contratación**, con **Agregar tipo** y **Cargar valores** se cargan el tope, el mínimo de
presupuestos, si lleva pliego, los porcentajes de garantía y desde qué fecha rigen. Cuando cambian los
montos se cargan valores nuevos con su fecha: los anteriores quedan para las compras ya empezadas.
Por ejemplo, para el año que viene: **Cargar valores**, «Rigen desde» el 1 de enero y el tope nuevo.
Los importes vienen vacíos: los carga el municipio según su norma.

Con cada valor se elige también:

- **Si la compra no cumple algo**: deja adjudicar escribiendo el motivo (así viene) o no deja adjudicar.
  Vale para el tope, el mínimo de presupuestos, el pliego y la garantía de oferta.
- **Norma**: el nombre de la que está vigente. Figura en el expediente al adjudicar.

## Gasto

Cuando Compras adjudica el pedido, en el pedido aparece la sección **Autorización del gasto** con
los cinco pasos. Cada oficina ve el botón de su paso cuando tiene el expediente recibido; al
terminar, le da el pase a la oficina siguiente. El menú **Gasto** muestra las preventivas del año.

1. **Contaduría: Emitir preventiva.** Elegí la forma de contratación, la partida (se ve su saldo)
   y el importe. Si Compras ya eligió el tipo de contratación, va ese. Con **Agregar otra partida** se reparte en varias; los importes tienen que sumar lo
   adjudicado. Indicá las fojas. Si la partida no tiene saldo, el sistema no deja emitirla.
2. **Hacienda: Dar factibilidad financiera.** Por defecto 0 fojas, porque va sobre la misma hoja
   de la preventiva.
3. **Auditoría: Registrar intervención.** Dictamen favorable, favorable con salvedades u
   observada. Si no es favorable, las observaciones son obligatorias. Si está observada, se corrige
   y se le vuelve a dar pase a Auditoría para una nueva intervención.
4. **Asesoría Letrada: Registrar dictamen.** Si corresponde o no continuar, y el texto.
5. **Intendencia: Registrar decreto.** Número del registro de decretos y fecha. Con eso el gasto
   queda autorizado.

### Después del decreto: orden de compra, entregas, facturas y compromiso

En el mismo pedido aparece la sección **Orden de compra, entregas y compromiso**, con un recuadro
por proveedor donde se ve, renglón por renglón, lo pedido, lo recibido, lo que falta y lo facturado.

6. **Compras: Hacer la orden de compra.** Una por proveedor, con los renglones y precios que ganó y
   número propio por año. Plazo, lugar y forma de pago vienen del pedido y del presupuesto, y se
   pueden cambiar. **Entregar antes del** es opcional: con esa fecha se puede medir si el proveedor
   entregó a tiempo. **Ver la orden en PDF** la baja para mandársela al proveedor (el sistema no la
   manda). Si es un **servicio mensual**, se indican los meses y el primer vencimiento: la cantidad
   se reparte en partes iguales (por ejemplo, 12 meses de alquiler, 1 por mes).
7. **Suministro: Registrar entrega.** Número y fecha del remito, y cuánto llegó bien de cada
   renglón. Lo que se rechaza lleva el motivo y sigue pendiente. Pueden ser varias entregas; nunca
   más de lo pedido. En un servicio mensual el botón es **Conformar un mes**.
8. **Compras: Agregar factura.** Se marcan las entregas que cubre y se escribe lo que dice la
   factura. El sistema la compara con la orden y con lo recibido: si no coincide, no la acepta y
   dice qué renglón está mal.
9. **Contaduría: Emitir compromiso de gastos.** Por lo facturado que todavía no tiene compromiso,
   sin esperar el resto de las entregas.

Cada entrega facturada sigue sola hasta el pago. Cuando llega otra, se le da pase a Suministro y se
repiten los pasos 7 a 12. La suma de los compromisos nunca pasa lo que autorizó el decreto.

Si el proveedor no va a entregar lo que falta, Compras usa **Cerrar con lo entregado** (con motivo; se
puede volver a abrir). La parte de la preventiva que no se usó sigue reservada: el sistema todavía no
la libera.

Correcciones, siempre con motivo: **Anular orden** (Compras, sin entregas), **Anular** un remito
(Suministro, antes de facturarlo) o una factura (Compras, antes del compromiso).

**Anular preventiva** (Contaduría, antes del decreto): con un motivo; libera el saldo y después se
puede emitir otra.

### Saldos y configuración

- **Gasto → Saldos por partida**: el saldo se calcula solo. Si hace falta, Contaduría puede cargar
  por partida lo que ya tenía afectado en su sistema anterior (es opcional).
- **Gasto → Configuración**: Contaduría fija el próximo número de preventiva y de compromiso,
  Auditoría el de intervención y Compras el de orden de compra, para seguir su numeración (por ejemplo, el compromiso 3300). Los
  administradores eligen qué oficina hace cada paso. Las formas de contratación se cargan en
  **Compras → Configuración**.

## Tesorería: orden de pago, intervención y pago

Después del compromiso, en el mismo pedido aparece la sección **Orden de pago y pago**. Igual que
antes, cada oficina ve el botón de su paso cuando tiene el expediente recibido. Si la compra se entregó
en varias veces, hay una sección por cada compromiso (**Orden de pago y pago 1 de 2**, **2 de 2**).

10. **Contaduría: Emitir orden de pago.** El importe es el del compromiso. Para cada proveedor se
   elige cheque o transferencia; el vencimiento es opcional. Con **Ver para imprimir y firmar** sale
   la orden como en papel (importe en letras y lugar para las firmas del Contador, el Secretario de
   Hacienda y el Intendente). Después se da el pase a Auditoría.
11. **Auditoría: Registrar intervención concomitante.** Favorable, favorable con salvedades u
    observada (con observaciones obligatorias si no es favorable). Usa la misma numeración que la
    intervención de la preventiva. Después se da el pase a Tesorería.
12. **Tesorería: Pagar.** Por cada proveedor: fecha, cuenta del municipio, número de cheque o de
    transferencia, y las retenciones. El sistema **sugiere** cada retención con la versión de sus
    parámetros vigente a la **fecha del pago** (si cambiás la fecha, se recalcula), con el concepto y
    la condición del proveedor (los de su ficha; si no tiene, se eligen en el mismo diálogo) y lo
    que ya se le pagó en el mes por ese concepto; debajo de cada una se ve la cuenta. Si alguna se calcula sin IVA o sobre el IVA,
    pide el importe sin IVA de la factura. Si cambiás un importe, tenés que escribir el motivo. Se ve el neto a pagar. Cada retención mayor a cero recibe su número de
    certificado (por ejemplo, 000015/2026), que se puede imprimir.
    Después, **Agregar recibo**: número y fecha del recibo del proveedor. Con todos los recibos la
    orden queda pagada y el expediente se puede archivar.

Si algo se cargó mal: **Anular pago** (Tesorería, antes del recibo) o **Anular orden de pago**
(Contaduría, si no tiene pagos), siempre con un motivo.

En el menú **Tesorería**:

- **Órdenes de pago**: todas las del año, con su estado (falta intervención, falta pagar, pagada…).
- **Retenciones**: las practicadas en el mes, con su certificado, y **Parámetros y versiones**. Las
  ven Tesorería, Contaduría, Auditoría y los administradores; solo Tesorería o un administrador
  las cargan y cambian.
- **Configuración**: Tesorería carga las cuentas del municipio, las retenciones y el CUIT y la inscripción del municipio como agente de
  retención; también el próximo número de certificado. Contaduría fija el próximo número de orden
  de pago. Los administradores eligen la oficina de Tesorería.

### Retenciones: cuando cambia la legislación

Cada retención (por ejemplo, Ingresos Brutos de la DGR de San Juan o Ganancias de ARCA) tiene
**conceptos** (por ejemplo, en Ganancias, el código 78 «Enajenación de bienes muebles»),
**condiciones del proveedor** (por ejemplo, inscripto y no inscripto) y **versiones** con la norma
que las respalda, **desde** una fecha y **hasta** otra (o sin fin). En cada versión hay una
**regla** por concepto y condición:

- cómo se calcula: **alícuota**, **escala por tramos** (importe fijo más un porcentaje sobre lo que
  excede el inicio del tramo) o **no se retiene**;
- **monto no sujeto mensual**: lo que el proveedor cobra en el mes por ese concepto sin retención;
- **mínimo de retención**: si la retención calculada no llega, no se retiene;
- **tope por pago** (opcional) y sobre qué se calcula (total de la factura, sin IVA o solo el IVA);
- **se calcula sobre lo pagado en el mes** (como Ganancias) o **pago por pago** (como Ingresos
  Brutos de San Juan);
- **base mínima por pago** (Ingresos Brutos: si el pago sin IVA no llega a $ 170.000, no se
  retiene) y **umbral mensual** (SUSS de seguridad: no se retiene hasta que lo pagado en el mes
  supera $ 80.000).

El sistema ya trae cargadas, con los valores de la normativa y la fuente en las observaciones de
cada versión: **Ingresos Brutos (DGR San Juan)**, **Ganancias (ARCA)** y **SUSS (ARCA)** (esta
última apagada: se prende en Configuración si el municipio la practica). Antes de pagar a un
proveedor conviene cargar su ficha (condición y concepto habitual) en **Proveedores: condición y
exclusiones**; si no, el pago pide elegirlos.

- Al crear una retención se carga su primera versión. Después, en **Conceptos, versiones y
  reglas**, se agregan los conceptos, las condiciones y las reglas de la versión (botón **N
  regla(s)** o **Sin reglas**). Mientras la versión vigente no tenga reglas, no se retiene.
- Cuando sale una norma nueva: **Agregar versión**, con la fecha desde la que rige. La anterior se
  cierra sola el día antes y sus reglas se copian a la nueva: se cambia solo lo que cambió. Ejemplo:
  IIBB al 2,5 % hasta el 31/12 y al 3 % desde el 01/01.
- Los pagos ya hechos conservan la versión con que se calcularon: una versión usada no cambia sus
  valores (solo se le puede poner fecha de fin o corregir la norma). Una versión sin uso se corrige
  o se borra.
- Si un día ninguna versión está vigente, esa retención no se aplica y el pago lo avisa.
- **Proveedores: condición y exclusiones** (en Retenciones): se busca el proveedor y se carga su
  condición y su concepto habitual en cada retención (así no se eligen en cada pago), y sus
  **certificados de exclusión** (número, porcentaje y vigencia): mientras estén vigentes, la
  retención baja en ese porcentaje (100 % = no se retiene).
- **Historial de cambios**: quién cambió qué y cuándo, en la misma pantalla.

## Tesorería: caja, bancos y conciliaciones

En **Tesorería** hay tres pestañas más. Operan los integrantes de la oficina de Tesorería;
Contaduría y Auditoría solo consultan.

**Antes de empezar** (Tesorería → Configuración): cargar las cajas (por ejemplo, «Caja 1»), los
conceptos que se cobran (por ejemplo, «Tasa por inspección de comercios»), los **posnet** para
cobrar con tarjeta (por ejemplo, «Clover Mini · Fiserv») y, si hace falta, el próximo número de
recibo para seguir la numeración actual. En el concepto de las boletas de Rentas se escribe el
**código en la boleta** (en la Contribución sobre Inmuebles, 03): al leer una boleta con ese código
se propone ese concepto. Los sellados de Tesorería traen el mismo código 03: en su concepto se
escribe el **importe fijo de la boleta** (por ejemplo, 1300,00) y, al leer una boleta de un solo
vencimiento con ese importe, se propone el sellado. En el mismo concepto se marca qué **aranceles de
Rentas** se cobran con él: hace falta para cobrar las liquidaciones. En el que lleva «Servicios
administrativos» también se reconocen solas las boletas de sellados con el valor de la ordenanza
vigente (por ejemplo, $ 1.900 en 2027), sin cambiar el importe fijo; el cajero siempre puede cambiar el concepto
propuesto. Para cobrar un concepto con tarjeta, el concepto necesita su **ramo**
(Inmuebles, Comercio o Varios). En **Bancos**, cada cuenta necesita
**Abrir libro**: la fecha desde la que se lleva y el saldo que informa el banco ese día. Los cheques
emitidos antes y todavía no debitados se cargan con **Registrar movimiento** → «Cheque emitido antes
del sistema».

**Traer el libro banco del sistema actual**: en el libro de la cuenta, **Importar libro banco** y
elegir el Excel que exporta el sistema que se usa hoy (el que tiene las columnas Fecha Pago, Tipo,
Comprob., Proveedor, Exped, Debe y Haber). Debe entra como ingreso y Haber como egreso. Se puede
subir de nuevo el mismo archivo o uno más completo: lo que ya estaba no se repite. Si una fila está
mal, el sistema dice cuál y no carga nada.

**Consultar el libro banco**: elegí el **Mes** y el **Año** y se completan solos «Desde» y «Hasta»
(por ejemplo, junio 2026 = 01/06/2026 al 30/06/2026); las fechas se pueden cambiar a mano. Para
buscar un dato: texto del concepto o comprobante, importe exacto (por ejemplo, 543.149,50), tipo y
conciliación («Sin conciliar» = todavía no se encontró en el extracto del banco). Los movimientos
salen agrupados por día: cerrado, cada día muestra lo que entró, lo que salió y el saldo al cierre;
la flecha lo abre. **Expandir todo** muestra el libro completo sin agrupar (el navegador lo
recuerda). Tocando el concepto de un movimiento se ve su asiento contable: el del libro diario, el
propuesto si todavía no pasó, o por qué no tiene. **Descargar Excel** y **Descargar PDF** bajan el
libro con el período y los filtros elegidos.

**Conciliar**: arriba, tres números: **Saldo según el libro**, **Saldo según el extracto** y la
**Diferencia**, y debajo de qué se compone esa diferencia. Abajo, dos listas para encontrar la falla
movimiento por movimiento, en pestañas: **Extracto bancario** (lo del banco que falta conciliar), **Libro banco** (lo del
libro que falta conciliar) y **Asientos propuestos**. Cada lista está agrupada por día, como el libro banco:
la flecha abre el día (con lo que entra y lo que sale) y **Expandir todo** los abre a todos (el
navegador lo recuerda). Al imprimir salen las tres listas abiertas. La primera muestra por defecto solo lo **sin conciliar**; en «Mostrar» se eligen los
conciliados o todos. Las fechas arrancan con el período (por ejemplo, 01/01/2026 al 31/01/2026);
así no esconden las partidas del libro de meses anteriores. También se filtra por texto o
comprobante, importe y fecha; la búsqueda se aplica además a las partidas pendientes del libro.

**Caja, cada día**

1. **Abrir caja** con el efectivo con que arranca (el sistema propone lo que quedó al cerrar).
2. **Nuevo cobro**: con la ventana abierta, pasar el **lector de código de barras** por el talón de
   la boleta de Rentas («Talón para entidad recaudadora»). Se agrega un renglón con el número de
   boleta, el vencimiento y el importe que corresponde ese día (hasta el 1.er vencimiento, el
   importe con descuento; después, el del 2.º). Se pueden leer varias boletas en el mismo recibo.
   Sin lector, se escriben los 50 números y Enter. Una boleta vencida o ya cobrada en la caja no se
   agrega (avisa el recibo en que se cobró). «Quién paga» va siempre y, con boletas,
   también su DNI o CUIT (el código de barras no trae el titular; se copia de la boleta o se
   pregunta). Para cobrar una **liquidación de aranceles**, se pasa el lector por su código de
   barras, en el mismo campo que las boletas. Sin lector, se escribe el número (por ejemplo,
   A-000012/2027; también sirve 12/2027) y **Agregar liquidación**. Trae quién paga y los importes.
   Vencida, anulada o ya cobrada, avisa y no se agrega. Los demás
   conceptos se cargan a mano con su importe. Después se elige el **medio de pago**:
   - **Efectivo** (y **Cheque**, con banco y número): suman en el arqueo.
   - **Tarjeta**: pasar la tarjeta en el posnet por el total y, aprobada, elegir el posnet, débito o
     crédito, la marca (Visa…) y, si se quiere, el n.º de cupón del ticket. El cobro pasa solo a
     **Tarjetas** (cuenta puente). Por ahora el posnet no está conectado a 1908.
   - **Transferencia**: la cuenta del municipio que recibió y el n.º de operación. No entra sola al
     libro banco: se confirma con el crédito del extracto en la conciliación.

   Sale el recibo numerado (por ejemplo, 000125/2026) para imprimir. Un cobro equivocado se
   **Anula** con motivo (la boleta o la liquidación queda libre para cobrarse de nuevo y, si fue con tarjeta, se
   anula también en Tarjetas).
3. **Depositar en el banco**: la cuenta, la boleta, el efectivo y los cheques. Entra solo al libro
   banco.
4. **Cerrar caja**: se cuenta el efectivo; si no coincide con lo que tiene que haber, se escribe el
   motivo. Queda el **parte diario** para imprimir.

**Bancos**: el libro de cada cuenta con su saldo. Los pagos a proveedores y los depósitos de la caja
entran solos; Tesorería carga lo demás (transferencias recibidas, comisiones, intereses) y las
transferencias entre cuentas del municipio.

**Conciliaciones**: con el extracto que manda el banco. Hay **una pestaña por banco**, con cuántas
tiene en curso (por ejemplo, «Banco San Juan (11 en curso)»). Adentro, cada cuenta tiene su lista por
mes; las cerradas quedan plegadas abajo, en «Cerradas». Una cuenta aparece cuando su libro está
abierto, aunque todavía no tenga conciliaciones.

1. **Nueva conciliación**: la cuenta, el período y los saldos inicial y final del extracto. Se
   pueden tener **varios meses en curso** de la misma cuenta (por ejemplo, enero, febrero y marzo),
   sin que se superpongan. El saldo inicial de cada mes es el final del anterior: si se corrige el
   final de enero y febrero ya está abierto, el inicial de febrero se corrige solo. Los meses **se
   cierran en orden**, del más viejo al más nuevo. Mientras enero siga abierto, en febrero el
   sistema no propone los movimientos del libro de enero (son de los renglones de enero); a mano sí
   se pueden elegir, por ejemplo un cheque de enero que se debitó en febrero, y en enero queda como
   registrado por el banco en un período posterior. Después de cerrar enero, conviene volver a
   apretar «Conciliar automáticamente» en febrero.
   **Corregir saldo del libro**: si el libro arrancó con un saldo inicial equivocado, se escribe el
   saldo correcto al final del período y el motivo. Cambia el saldo inicial del libro, así que
   **todos los meses de la cuenta se mueven por igual** (la ventana dice cuánto antes de guardar) y
   queda registrado quién lo hizo. Lo hace Tesorería o un administrador, mientras la cuenta no tenga
   ninguna conciliación cerrada. Si lo que falta es un movimiento, no se corrige el saldo: se
   registra en el libro banco.
2. **Pegar o subir renglones**: subir el archivo del banco (PDF del Banco San Juan, del BBVA, del Santander o del Banco Nación, el
   Excel «Últimos movimientos» del Santander o del Banco Nación, otro Excel o CSV)
   tal como llega, o copiar sus filas. Del PDF del San Juan se toman los resúmenes del período (por
   ejemplo, las dos quincenas de octubre) con el detalle de quién transfirió; sus saldos tienen que
   coincidir con los de la conciliación. Si el archivo trae la columna Saldo, el sistema controla que
   cada saldo cierre y, si no, avisa la fila y no carga nada. Los renglones de unos días antes del
   período (por ejemplo, el 30/09 en el resumen de octubre) se aceptan, según los días de tolerancia.
   Los PDF del BBVA, del Santander y del Banco Nación también tienen que coincidir con los saldos de la conciliación.
   Del Nación se puede subir el estado de cuenta (mensual o con las dos quincenas) o el PDF «Últimos movimientos»; de
   este último se toman solo los movimientos del período. Ojo: en «Últimos movimientos» el banco muestra el saldo de
   antes de cada movimiento, así que el saldo final es el del primer renglón más su importe. Si el Excel del
   Santander es de otra cuenta, el sistema avisa y no carga nada. PDF de otros bancos: copiá sus
   filas y pegalas.
3. **Conciliar automáticamente** hace de una vez todo lo seguro: aparea los renglones con los movimientos del libro del mismo
   importe y fecha cercana, y también los que el banco junta o separa (por ejemplo, un depósito de
   la caja acreditado en dos renglones). Si hay varios del mismo importe, desempata el nombre de
   quién cobra (aunque el banco lo corte: «AHUMAD» es «AHUMADA») y, entre pagos iguales a la misma
   persona, el de fecha más cercana. Si el banco pagó a una persona y el libro nombra a otra, no
   los junta aunque el importe sea el mismo. Además resuelve las comisiones del banco y su IVA (ver
   «Recaudación por canal») y concilia las parejas **casi
   iguales**: mismo día, importe que difiere en unos centavos o pesos (por ejemplo, el banco
   $ 22.868,94 y el libro $ 22.868,04, un error de tipeo), cada una con un **ajuste de
   conciliación** en el libro por la diferencia. Si se deshace la pareja, su ajuste se anula. La
   diferencia máxima (por defecto $ 1) se cambia en **Tesorería → Configuración → Conciliación
   bancaria**. Se puede volver a apretar después de elegir a mano: cada pareja nueva aclara otras.
   **Dame sugerencias**: dice qué falta para cerrar y qué conviene hacer, en orden, con el botón al lado de lo
   que se puede resolver ahí. Son cuentas sobre lo que está sin conciliar: nada se guarda hasta confirmarlo.
   - Cobros armados, y lo que resuelve «Conciliar automáticamente».
   - Grupos que suman justo, que el automático deja para revisar. Ejemplo: el banco pagó un cheque de
     $ 63.853.000,00 y el libro tiene $ 61.820.000,00 y dos de $ 1.016.500,00.
   - Los que difieren en centavos, para conciliar con ajuste.
   - Cobros que están dos veces en el libro: cuáles marcar y cuáles no, porque el banco acreditó los dos.
   - Importes grandes a los que les falta algo en pesos justos. Ejemplo: el banco debitó $ 336.489.600,85 y el
     libro suma $ 336.459.600,85: hay que buscar un pago de $ 30.000,00.
   - Lo que queda del banco, por tipo, con **Ver** para abrir esos renglones.
   - Si el libro y el banco no empezaron con el mismo saldo, lo avisa.
   **Pistas**: cada renglón que queda muestra lo más parecido del otro lado («Parecido en el libro:
   … diferencia $ 0,90») con el botón **Conciliar con ajuste**, y, si es un cobro por canal, lo que
   el banco y el libro tienen de ese canal ese día, con **Ver el día**: una ventana con los lotes del
   banco y los cobros del libro de ese canal (5 días antes y después, o todo el mes), con casillas
   para marcar cuáles van juntos (por ejemplo, 3 de los 4 lotes), la suma de cada lado y la
   diferencia, y las liquidaciones de ese canal que están en la bandeja: al tocar **Ver** se
   abren (PDF, imagen o texto del correo) en una ventana por encima, y al cerrarla seguís con lo que
   tenías marcado. Al abrir **Ver el día**
   busca qué lotes van con qué cobros (un cobro con hasta 4 lotes, o un lote con hasta 4 cobros) y
   deja marcado solo lo que tiene fundamento: una suma exacta, la comisión de la empresa o, si no hay
   otra cosa, un lote y un cobro casi iguales con los mismos centavos (por ejemplo, $ 4.384.370,66 y
   $ 4.399.670,66: falta revisar $ 15.300). Si nada de eso aparece, no marca nada y ofrece **Marcar la
   más cercana**: revisala, porque entre muchos lotes siempre hay alguna suma parecida por casualidad.
   **Marcar todo lo del día** junta todo lo de esa fecha. Si unos
   lotes suman justo lo marcado del libro, ofrece marcarlos. Los que quedan se resuelven con **Elegir del libro**, con
   **Conciliar en grupo** (marcando los de cada lado, que tienen que sumar lo mismo) o, si el banco
   registró algo que el libro no tiene (comisión, intereses), con **Registrar en el libro**: el
   sistema propone el tipo según lo que dice el banco. Si el banco dice que es una transferencia
   entre cuentas propias, no la registres como ingreso: cargala con «Transferir entre cuentas».
   **Anulaciones dentro del libro**: si un pago se anuló, el libro tiene dos movimientos que se
   compensan (por ejemplo, «Transferencia · Exp. 99992025» por −$ 123.886,36 y
   «Anul.Transferencia · Exp. 99992025» por $ 123.886,36). **Conciliar automáticamente** los concilia
   entre sí cuando coinciden el importe y el expediente. Si hay varios iguales, usa el comprobante; si
   ni así se distinguen, los deja en la lista.
   **Cobros armados**: Plus Pago liquida un día en partes: el débito entra al banco a los dos días y
   el crédito casi un mes después, pero el libro carga todo junto. El sistema busca qué depósitos
   suman cada cobro, aunque sean de meses distintos, y los muestra arriba de las pestañas. Si están
   bien, **Conciliar** (uno) o **Conciliar los N** (todos). Ejemplo: un cobro de $ 1.944.461,20 con
   un crédito de $ 551.231,47 de enero y dos depósitos de diciembre. Los centavos de diferencia son
   porque el libro importado trae los importes grandes sin todos los decimales.
   - Solo propone un cobro si hay una única combinación de depósitos que da su importe.
   - **Subir el extracto anterior**: para los primeros cobros del libro hacen falta los depósitos del
     mes anterior. Se toman solo esos depósitos: no se crea una conciliación ni cambia ningún saldo.
   - **Registrar en el libro** avisa si el depósito ya está dentro de un cobro, para no duplicarlo.
   - En el **Extracto bancario**, cada depósito que es parte de uno de esos cobros lo dice, con el
     botón **Conciliar con ese cobro**.
   **Conciliar con planilla**: si ya armaste en Excel qué depósitos forman cada cobro, subilo. Se leen
   todas las hojas (.xlsx o .xls, hasta 900 KB); las columnas van desde la primera y no importan los
   títulos ni lo que haya más a la derecha:
   - Cobros en varios depósitos (Plus Pago), una fila por depósito: fecha del libro, fecha del banco e
     importe. Ejemplo: 13/01/2026 · 12/01/2026 · 851.351,39.
   - Cobros con la comisión descontada (Rapipago), una fila por cobro: fecha del libro, importe del
     libro, importe del banco y fecha del banco. Ejemplo: 27/01/2026 · 7.200,00 · 6.943,00 · 02/02/2026.

   **Revisar** no guarda nada: muestra los cobros que coinciden con lo cargado, aunque el depósito sea de
   otro mes, y avisa lo que no coincide. Si un importe difiere en centavos del banco (hasta $ 1), vale el
   del banco. Desmarcá lo que no quieras y tocá **Conciliar**. No agrega ni cambia movimientos del libro.
   **Cargado dos veces**: en **Libro banco**, si un cobro tiene otro igual a pocos días, aparece este
   botón. El repetido pasa a **Tesorería → Diferencias**, y desde ahí **Pasar al libro** hace la
   contrapartida. Si el libro viene del sistema anterior, hacela también en ese sistema. Que haya
   otro igual no siempre es un error: revisalo antes.
   Todo esto queda al final de la pantalla, en **También conciliado**, con **Deshacer**.
4. Cuando todo está conciliado y el libro coincide con el banco, **Cerrar conciliación** e imprimir.
   Los cheques no debitados y depósitos en tránsito quedan como partidas pendientes.

**Asientos propuestos**: al final de cada conciliación, un asiento por cada movimiento del libro del
período, con Debe y Haber. Para que salgan con sus cuentas, primero se vinculan en **Tesorería →
Configuración → Cuentas contables → Vincular cuentas contables** (lo hacen Tesorería, Contaduría o
un administrador): la cuenta de cada cuenta bancaria, la de cada tipo de movimiento y la de cada
retención. Se puede elegir una cuenta patrimonial (las que se cargan en **Contabilidad → Cuentas
patrimoniales**, por ejemplo «1.1.1.02 Banco San Juan cta. cte.») o una partida: los ingresos, con
una partida de recursos (por ejemplo, «Transferencia recibida» con «10101010101 INMUEBLES
VIGENTE») y los gastos, con una partida de gastos. Si falta un vínculo, el asiento lo dice en amarillo. Es
una propuesta para pasar al sistema contable: todavía no hay libro diario.

### Recaudación por canal y comisiones

Los cobros llegan al banco por distintos **canales** (botón de pago, Red Link, Pago Fácil, Rapipago,
tarjetas, transferencias). 1908 los reconoce por cómo los escribe el banco en el extracto y arma el
asiento siempre **por el bruto**, con la comisión aparte.

1. **Tesorería → Configuración → Canales de recaudación**: cada canal tiene las frases del cobro
   (por ejemplo, «CR BOTON PAGO»), las de la comisión si el banco la debita en un renglón aparte
   (por ejemplo, «COMICION BOTON DE PAGO») y si el banco acredita **el total** o **el neto**. Vienen
   cargados los que aparecen en los extractos del Banco San Juan, cuenta 640, de 2026: revisalos y
   corregilos. El «I.V.A.» de una comisión se toma como parte de ella: el que tiene el mismo número
   de comprobante ese día (aunque el banco ponga otro renglón en el medio) o, si no trae número, el
   que viene justo después.
2. En **Cuentas contables → Vincular cuentas contables** aparecen, por cada canal, «Recaudación …»
   (el recurso) y «Comisión …» (el gasto).
3. En la conciliación, cada renglón reconocido muestra su canal. **Conciliar automáticamente** resuelve
   las comisiones reconocidas y su IVA de una de estas dos formas:
   - **Si el libro se lleva en 1908**, las agrega al libro, ya conciliadas.
   - **Si el libro viene del sistema anterior**, no agrega nada, porque ese sistema las carga juntas
     («Comisiones Bancarias», a fin de mes o meses después). Las concilia por el total del mes y la
     diferencia pasa de mes en mes hasta que el libro las trae. Por ejemplo, si el banco cobró
     $ 1.000 en enero y el libro los carga en mayo, enero queda con una diferencia de $ 1.000 y mayo
     la compensa. Si después se importa el libro del período, hay que volver a apretar el botón.
   Los cobros no los carga, para no duplicarlos. **Registrar recaudación** agrega además los cobros:
   es para cuando el libro no los tiene; si el libro del período viene del sistema anterior, no
   aparece y el sistema no lo deja usar. Ninguno carga renglones con fecha anterior al inicio del
   libro.
   **Cobros por canal, por día.** Cuando el libro carga lo cobrado cada día (por ejemplo, «PLUS
   PAGOS») y el banco acredita por lote, otro día y a veces neto, renglón por renglón no coinciden.
   Si el canal tiene cargado **cómo figura el cobro en el libro banco** (vienen cargados Plus Pago,
   Rentas, Pago Fácil, Rapipago y Red Link), el primer renglón de ese canal en cada día muestra lo
   del banco y lo del libro de ese día y su diferencia, y **Ver el día** deja elegir cuáles juntar. La
   diferencia (libro − banco) queda en **Tesorería → Diferencias** (ver el punto 7) y se
   arrastra al mes siguiente, donde se compensa cuando el banco acredita lo cobrado después. Si es positiva, el libro
   tiene más (cobrado y todavía no acreditado, o comisión descontada, en las empresas que la descuentan); si es negativa, el banco
   acreditó cobros de antes (por ejemplo, de diciembre, en el primer mes del libro).
4. Si el canal acredita el neto (Red Link, Pago Fácil, tarjetas), el asiento queda pendiente hasta
   cargar el **bruto** de la liquidación: botón **Cargar bruto** al lado del cobro. La diferencia
   queda como comisión.
5. **La comisión que descuenta cada empresa** (Red Link, Rapipago, Pago Fácil y las tarjetas
   Mastercard, Naranja, Cabal y Data). El banco acredita menos de lo que dice el libro: esa
   diferencia se puede dejar registrada como comisión de la empresa.
   - **Porcentaje** (Configuración → Canales de recaudación): vienen cargados Red Link (4,84 %) y
     Rapipago (3,5695 %), con IVA, comprobados con los extractos de 2026. Las demás no lo tienen,
     porque varía o no se conoce. Se puede cargar o cambiar.
   - **Conciliar automáticamente** junta cada depósito con el cobro del libro del que se descontó
     justo ese porcentaje, hasta 10 días antes o después, si no hay otro candidato.
   - En **Ver el día**, si la diferencia coincide con el porcentaje, «Registrar … como comisión»
     aparece elegido. Si no coincide, avisa cuánto tendría que ser y, si encuentra el cobro que
     corresponde, ofrece marcarlo. Ejemplo: se depositaron $ 9.516 y marcaste cobros por $ 16.000;
     el que corresponde es el de $ 10.000, con $ 484 de comisión.
   - Si la empresa no tiene porcentaje, elegí comisión solo si la liquidación dice que lo es. Si el libro no dice de qué empresa es el cobro, tildá «Ver también los cobros del
     libro que no dicen de qué empresa son».
   **La comisión que el banco debita aparte** (Plus Pago y Rentas). Es un porcentaje del depósito del
   mismo día: 1,15 % o 2,15 % en Plus Pago y 4 % en Rentas, sin IVA (comprobado con los extractos de
   2026; se cambian en Configuración). **Ver el día** muestra al lado de cada depósito la comisión que
   le corresponde, y **Comisiones**, de qué depósito es cada una. A veces una sola comisión junta
   varios depósitos seguidos. Si no da el porcentaje, avisa cuánto falta: por ejemplo, un depósito de
   $ 40.000 con una comisión de $ 830, cuando al 2,15 % serían $ 860. Sirve para saber qué revisar en
   la liquidación; no concilia ni agrega nada al libro.
6. **Tesorería → Comisiones**: el total del mes por empresa (lo debitado y lo descontado), para armar
   el expediente de gasto. **Descargar para Excel** baja el mismo listado. Lo descontado va en el mes
   del cobro en el libro. Si el libro viene del sistema anterior, abajo aparece el **control**: lo que
   tendría que dar cada empresa, lo registrado al conciliar y lo que cargó ese sistema. No agrega
   ningún movimiento, porque ese libro ya trae las comisiones.
7. **Tesorería → Diferencias**: todo lo que quedó sin coincidir al conciliar, por cuenta, período y
   fecha. «De dónde sale» muestra los renglones del banco y los movimientos del libro. También están
   las diferencias conciliadas antes de que existiera la lista.
   - **A dónde va**: al conciliar en **Ver el día** con diferencia, se elige dejarla para revisar o,
     si la empresa descuenta, registrarla como comisión; se puede agregar una nota. Después se
     corrige con **Cambiar destino**.
   - **Conciliar**: marcá una o varias y elegí con qué movimiento suelto del banco o del libro se
     explican. Si hay de más y de menos, se pueden compensar entre sí. Lo que no se explica sigue en
     la lista. Ejemplo: una de $ 15.300 con un depósito de $ 15.000 deja $ 300.
   - **Pasar al libro**: agrega un egreso (o un ingreso, si el banco tiene de más) ya conciliado:
     uno solo por todas las marcadas o uno por cada una. La fecha tiene que caer en una conciliación
     abierta. Si el libro viene del sistema anterior, muestra las comisiones que ese sistema ya cargó
     y pide confirmar que no está repetida.
   - **Ya revisadas**: lo hecho, con **Deshacer** mientras la conciliación esté abierta. Se deshace de
     la última a la primera. Para desconciliar algo cuya diferencia ya se revisó, primero se deshace
     la revisión.

### Tarjetas: cobros, liquidaciones y cuenta puente

Lo cobrado con tarjeta en la ventanilla entra al banco días después y con la comisión ya
descontada. Por eso pasa por una **cuenta puente** (Tesorería → **Tarjetas**):

1. **Cargar cobro del día**: lo cobrado con tarjeta según el parte de Tesorería, por tarjeta
   (Visa, Mastercard…), crédito o débito y ramo (Inmuebles, Comercio o Varios). Asiento: Debe la
   cuenta puente de la tarjeta, Haber el recurso del ramo.
2. **Cargar liquidación**: cada liquidación de Fiserv con su número, la fecha de operación (la de
   los cupones), la de pago, la cuenta donde acredita y los importes (bruto, arancel, IVA, otros
   descuentos y neto). Si bruto menos descuentos no da el neto, no se guarda.
3. Registrá el crédito del extracto como recaudación por canal (en la conciliación) y, en
   **Liquidaciones sin acreditación**, tocá **Vincular acreditación** en cada liquidación que entró en
   ese crédito. Cuando los netos suman lo acreditado, el asiento de la acreditación queda completo:
   Debe el banco por el neto y la comisión por la diferencia, Haber la cuenta puente por el bruto.
   La comisión entra en el listado del mes.
4. **Cuenta puente**: lo cobrado contra lo liquidado por fecha de operación (una liquidación con
   operaciones viejas cae en el día en que se cobraron) y lo pendiente de liquidar al cierre.
5. Las cuentas contables se vinculan en **Tesorería → Configuración**, grupo «Tarjetas,
   colectores y ramos». Contaduría pasa los asientos de los cobros al diario desde **Contabilidad → Asientos de
   Tesorería**, sección «Cobros con tarjeta».

### Parte diario: transferencias y QR

Tesorería → **Parte diario**. Sirve para controlar lo cobrado por transferencia o QR contra lo que
entró al banco, que muchas veces viene dividido, sumado o en otro día.

1. Primero registrá los créditos del extracto en la conciliación de la cuenta: como «Transferencia
   recibida» o, si el banco acredita el neto (por ejemplo QR Santander), como recaudación del canal,
   con su bruto cargado.
2. **Cargar parte del día** (Tesorería): fecha, medio (transferencias o QR), la cuenta donde entran
   (por lo general, transferencias en el San Juan 640 y QR en el Santander) y el importe de cada ramo
   tal como figura en el parte. Ejemplo del parte del 27/11: «TRANSFERENCIA INMUEBLE»
   $ 53.131.236,79 → Inmuebles. Hay un parte por día, cuenta y medio; si te equivocaste, **Corregir**.
3. **Confirmar créditos**: tildá los créditos del libro banco que corresponden a ese parte. Abajo se
   ve cuánto llevás tildado y cuánto falta. Una transferencia que llegó otro día se confirma en el
   parte al que pertenece.
4. Mientras falte confirmar, el parte avisa cuánto falta y aparece arriba como **parte anterior que
   todavía no cierra** en los días siguientes.
5. Cuando cierra, el asiento queda listo, siempre por el bruto: Debe el banco por lo que entró (y la
   comisión del canal si acreditó el neto), Haber cada ramo por lo del parte. Contaduría lo pasa al
   diario desde **Contabilidad → Asientos de Tesorería**, sección «Partes de transferencias y QR».
6. Los créditos confirmados en un parte no tienen asiento propio en el libro banco (su asiento es el
   del parte) y no se anulan desde Bancos mientras estén en un parte. Un parte que ya está en el
   diario no se corrige ni se anula hasta que Contaduría anule el asiento.
7. Abajo, **Créditos del banco sin confirmar en ningún parte**: lo que entró y todavía no se asignó.

### Liquidaciones por correo

Las liquidaciones que llegan por correo (por ejemplo, las de Pago Fácil a rentas@…) se traen solas
a 1908 y quedan en una bandeja para revisar. 1908 solo lee el correo: no borra, no mueve y no marca
nada como leído.

1. **Configurar** (Tesorería o un administrador): Tesorería → **Configuración**, sección «Correo de
   liquidaciones» → **Configurar el correo**. Se cargan el servidor de correo (IMAP, por ejemplo
   «mail.rivadavia.gob.ar», puerto 993), el usuario (la dirección completa), la contraseña (con
   **Mostrar** se ve lo que escribiste), las **carpetas** que se leen, una por renglón (el correo
   de rentas separa las liquidaciones por medio de pago: «INBOX.PAGO FACIL», «INBOX.RAPIPAGO»,
   «INBOX.RED LINK»…), la hora de la lectura diaria (07:00) y las **frases** que reconocen una
   liquidación, una por renglón: se toma el correo si el remitente o el asunto contiene alguna, sin
   importar mayúsculas ni acentos (por ejemplo, el remitente «notificaciones@sibs.com.ar» de Pago
   Fácil). Sin frases se toman todos los correos de esas carpetas.
2. La contraseña se guarda cifrada y nunca se vuelve a mostrar. Para cambiar otro dato sin tocarla,
   dejá el campo vacío.
3. **Probar conexión**: entra al correo y dice cuántos correos de los últimos 7 días hay en cada
   carpeta, o si una carpeta no existe (o «El correo rechazó el usuario o la contraseña»). No trae
   nada.
4. Con «Leer el correo todos los días» tildado, 1908 lo lee una vez por día después de la hora
   indicada. La primera vez trae los correos de los últimos 7 días; después, solo los nuevos. Si ese
   día falla (por ejemplo, el correo no responde), no insiste: el error se ve en la bandeja y se
   puede usar **Leer ahora**.
5. Tesorería → **Liquidaciones por correo**: cada correo con la carpeta de donde vino, su remitente, asunto, texto y adjuntos
   (PDF, Excel, CSV…; se bajan con un clic). Los adjuntos de otro tipo o de más de 10 MB no se
   guardan y se avisa cuáles son. **Leer ahora** (oficina de Tesorería) trae lo nuevo sin esperar.
6. Revisá cada uno, cargá la liquidación en 1908 (por ejemplo, en Tarjetas o en la conciliación) y
   **Marcar revisada** (con una nota opcional). Lo que no es una liquidación se **Descarta**
   escribiendo por qué. Con **Volver a pendiente** se deshace. Contaduría y Auditoría consultan.
7. **Subir liquidación** (oficina de Tesorería): para las liquidaciones que no llegan por correo y
   se bajan de la página del canal (por ejemplo Pago Fácil o Plus Pago). Bajás el archivo de la
   página, tocás **Subir liquidación**, escribís el canal (por ejemplo «Plus Pago»), elegís el
   archivo (PDF, Excel, CSV, texto, ZIP, XML o imagen; hasta 5 de 10 MB cada uno) y, si querés, un
   detalle. Queda en la bandeja como pendiente, con la marca «Subida a mano» y quién la subió, y se
   revisa igual que un correo. 1908 no entra solo a esas páginas: la de Plus Pago tiene un control
   contra robots (captcha) que no se debe saltear.

### Colectores: rendiciones y comisión

Tesorería → **Colectores**. Cada colector tiene número, nombre y el porcentaje que le corresponde
sobre lo que cobra (el «porcentaje para el colector» de su informe; por ejemplo, 10 %).

1. **Agregar colector** (Tesorería o un administrador). Con **Editar** se cambia el porcentaje o se
   da de baja. El porcentaje nuevo vale para las rendiciones que se carguen después.
2. **Cargar rendición** (Tesorería): el colector, la fecha, el ramo, el importe cobrado y cómo lo
   entregó: en efectivo, depositado o transferido a una cuenta del municipio, o con tarjeta de
   crédito o débito. Antes de guardar muestra lo que le corresponde al colector.
3. El asiento va por **todo lo cobrado**, sin descontar el porcentaje: Debe el efectivo, la cuenta
   del banco o la cuenta puente de la tarjeta; Haber el recurso del ramo. Ejemplo: el colector
   n.º 56 rinde $ 116.318,24 en efectivo de Inmuebles → Debe «Efectivo recaudado por colectores»
   $ 116.318,24, Haber «Recaudación de Inmuebles» $ 116.318,24. Le corresponden $ 11.631,82.
4. Si la entregó en el banco, 1908 carga el ingreso en el libro banco de esa cuenta para
   conciliarlo con el extracto; su asiento sale con el libro banco. Si fue con tarjeta, suma a lo
   cobrado en la cuenta puente (ver Tarjetas).
5. **Comisión de colectores**: lo cobrado y la comisión de cada colector en el período elegido, con
   el total. Se imprime para el expediente de pago. Las rendiciones anuladas no cuentan.
6. **Anular**: una rendición que ya está en el libro diario no se anula (Contaduría tiene que
   anular el asiento primero); si fue al banco, se anula también su ingreso, salvo que esté
   conciliado.
7. Contaduría pasa al diario las rendiciones en efectivo o con tarjeta desde **Contabilidad →
   Asientos de Tesorería**, sección «Rendiciones de colectores». La cuenta de «Efectivo recaudado
   por colectores» se vincula en Tesorería → Configuración.

## Flota: vehículos y máquinas

Menú **Flota**. Entra la oficina de Flota (carga y opera), las oficinas de consulta (solo miran) y
los administradores. Qué oficina es cada una lo elige un administrador en **Flota → Configuración →
Modificar configuración**.

### Padrón y alta

- **Padrón**: todas las unidades, con filtros (patente o código, sede, tipo, área, estado y
  documentación). El color dice cómo está la documentación: rojo (vencida o «no debe salir»),
  amarillo (por vencer), verde (al día) o gris (sin documentos cargados). Marcando unidades se
  imprime su **QR**.
- **Alta de unidad**: patente (o chasis o motor si es una máquina sin patente), tipo, sede y demás
  datos, con fotos opcionales. Queda como **borrador**. Si la patente ya existe, se completa esa
  unidad: nunca se duplica.
- **Borradores**: se eligen y se tocan **Confirmar**. La unidad pasa a **Activa** y recibe su código
  interno, por ejemplo «FL-COR-CA-001» (sede Corralón, tipo Camión, número 1).

### Ficha de la unidad

Tocando la patente en el padrón. Ahí están los datos (cada uno dice de dónde salió: cargado a mano,
planilla patrimonial o póliza; lo corregido a mano no lo cambia ninguna planilla), **Cargar documento**
(VTV, seguro, cédula, patentes, habilitación, con vencimiento y foto o PDF), **Registrar lectura**
(kilómetros u horas), **Asignar chofer**, **Nuevo pedido** de mantenimiento, **Agregar foto**,
**Cambiar estado** (activa, inoperativa o baja, con motivo) y **Corregir datos**. El **legajo** guarda
todo lo que pasó y no se puede modificar. Si un documento crítico (al empezar, VTV y seguro) está
vencido, aparece **No debe salir**.

### Pedidos de mantenimiento

**Flota → Pedidos de mantenimiento**: todos los pedidos, filtrables por estado. **Actualizar** cambia
el estado (nuevo, visto, resuelto, descartado) y la prioridad.

### Importar planillas

**Flota → Importar planillas**: la planilla patrimonial (crea borradores y completa datos vacíos) y
la póliza del seguro (completa marca, modelo, año, motor y chasis vacíos). Se elige el archivo
(.xlsx, .xls o .csv), el sistema sugiere qué columna es cada dato, se toca **Probar sin guardar**
para ver fila por fila qué pasaría y después **Importar**.

### QR del parabrisas

**Imprimir QR** (en la ficha o eligiendo unidades en el padrón) arma una hoja para imprimir. Quien
escanea el QR ve solo la patente, el tipo, la sede y el teléfono de Flota que se carga en
**Configuración**.

### Configuración

Días de aviso antes de cada vencimiento, qué documentos son críticos, si la póliza completa datos y
el teléfono de contacto; listas de **sedes** (con sigla de 3 letras), **tipos** (sigla de 2) y
**áreas**. Algo que ya usan unidades no se puede borrar (se puede desactivar).

## Comercio

Menú **Comercio**, al lado de Rentas. Es otra oficina, pero **comparte con Rentas un solo registro de
contribuyentes**: la misma persona o empresa puede tener varios inmuebles y varios comercios, y lo que carga
una oficina lo ve la otra. Tiene estas secciones:

- **Propietarios**: quienes tienen un comercio, con cuántos comercios e inmuebles tiene cada uno. Al buscar
  por nombre, DNI o CUIT aparece cualquiera del registro, aunque todavía no tenga comercios. Tocando el nombre
  se abre su ficha, la misma que ve Rentas. **Nuevo propietario** carga a quien no está.
- **Comercios**: todos, con su dueño. Se busca por nombre, número, rubro, domicilio o propietario. Uno nuevo se
  carga desde la ficha de su dueño, en la pestaña Comercios.
- **Habilitaciones**: el trámite completo, explicado abajo.
- **Resumen**: lo que hay para atender hoy.
- **Inspecciones**: rutas, resultados, inspectores y visitas (explicado abajo).
- **Padrón**: los comercios relevados por el municipio, con su ficha, notas y fotos. Es otra lista que
  **Comercios**, que son los inscriptos en el registro que se comparte con Rentas.
- **Callejero**: las calles y las distintas formas en que se escriben. **Por confirmar** muestra las dudosas.
- **DDJJ**: las declaraciones juradas anuales de los comercios (explicado abajo). La ven solo la oficina de
  Comercio y los administradores.

La oficina de Comercio carga y modifica contribuyentes y comercios. Los inmuebles los ve sin cambiarlos, y la
baja de un contribuyente la hace Rentas. No ve cuotas, planes, liquidaciones ni pagos. Un administrador puede
cambiar qué carga y si ve la deuda en **Rentas → Configuración → Modificar configuración**. La oficina de
Comercio es la que se elige en la configuración de Habilitaciones.

### Declaraciones juradas (DDJJ)

La presentan los comercios Responsables Inscriptos, una vez por año. Vence el 31 de enero.

**El comercio**, en comercio.rivadavia.gob.ar/mi-cuenta:

1. **Crear una cuenta** con su nombre y su correo. Le llega un enlace que dura 30 minutos: lo abre y elige su
   contraseña. Si la olvida, la recupera desde el ingreso.
2. En **Mi cuenta** hay tres pestañas: **Habilitación**, con las solicitudes hechas con ese correo, **Declaración**
   y **Mis datos**, donde cambia la contraseña. Si tiene algo pendiente, aparece arriba en **Para hacer**.
3. **Presentar la declaración** son seis pasos, uno por pantalla: el comercio, lo que declara, quién firma, la hoja
   firmada, los papeles y la revisión. Cada paso queda guardado y puede seguir otro día. Al presentarla queda con
   número, fecha y comprobante.
4. **Corregir lo presentado** abre una nueva. La anterior vale hasta que presenta la otra, y no se borra.

**La oficina**, en **Comercio → DDJJ**:

1. En **Configuración**, marcá **Los comercios pueden presentarla por internet** y desde qué día: abre
   sola. La de 2027 viene marcada desde el 01/01/2027. Ahí también se
   cambian el vencimiento, si los importes van con IVA y si se pide la DDJJ de IVA de diciembre.
2. La lista muestra ocho por página y se filtra por estado, año o búsqueda. Abrí una declaración: arriba queda lo
   principal con los botones, y en las pestañas lo que declaró, los papeles, ARCA, la tasa y el historial.
3. En la pestaña **ARCA**, **Anotar la comparación**: mirá la constancia de ARCA y anotá si coincide. El sistema no consulta ARCA.
4. **Aceptar** (elegís la zona y, si está cargado, a qué comercio pasan los datos), **Pedir corrección** o
   **Rechazar**, con el motivo. Al comercio le llega por correo.
5. **Cargar una en papel**: para la que traen a la oficina. Se abre una ventana con cuatro pasos.

Lo presentado después del vencimiento queda marcado **Fuera de término**. Aceptar no genera cuotas ni multas.

### Inspecciones

1. En **Inspectores**, **Agregar inspector** con el correo con que esa persona ingresa a 1908. Ahí también se
   cargan la oficina donde se presenta un descargo y qué se controla en cada visita.
2. En la ficha de la habilitación, **Mandar a inspeccionar**.
3. En **Rutas**, creá una ruta: elegí las inspecciones pedidas o sumá comercios, el día y el inspector.
4. Cuando el inspector termina, abrí la ruta, mirá los resultados y tocá **Cerrar ruta**. Se puede reabrir.

El inspector trabaja con el celular en **/inspector**: con conexión espera a que diga **Funciona sin señal**,
toca **Iniciar jornada** y carga cada visita con fotos y firma. Lo que no pudo mandar queda en el celular y se
manda solo al volver la conexión. Antes de **Salir** no tiene que quedar nada por mandar.

## Habilitaciones comerciales

Menú **Comercio → Habilitaciones**. Entra la oficina de Comercio (opera), las oficinas de consulta (solo miran)
y los administradores. Las oficinas las elige un administrador en **Comercio → Habilitaciones →
Configuración → Modificar configuración**.

### Cómo llega una solicitud

- Por internet: el vecino entra a la página pública del sistema, toca **Pedir la habilitación**,
  completa el formulario y adjunta los papeles. Le llega un correo con el número y un enlace para
  seguir el trámite.
- En papel: **Cargar solicitud** la registra igual, sin exigir los papeles (se pueden pedir después).

### Revisar la solicitud

**Solicitudes** → tocar el número. Ahí están los datos, los papeles (se abren tocando el nombre) y los
requisitos del rubro para controlar. **Tomar** la deja a tu nombre. **Falta documentación** le manda al
vecino lo que escribas y él adjunta lo pedido con su enlace. **Aprobada** o **Rechazada** (con motivo)
cierran la revisión.

### De la provisoria al decreto

1. Con la solicitud aprobada, **Emitir provisoria**: se crea la habilitación con su código.
2. En la ficha de la habilitación: **Mandar a inspeccionar** para sumarla a una ruta, o **Registrar inspección**
   si el resultado llegó en papel. Si no es
   conforme, corre el plazo para subsanar; se registra otra cuando vuelve.
3. **Prorrogar** (con motivo) si hace falta más tiempo, hasta las prórrogas permitidas.
4. **Otorgar definitiva** cuando hay una inspección conforme.
5. **Registrar decreto** con el número que dio la Intendencia, la fecha y el firmante. **Ver para
   imprimir** muestra el decreto. Si estuvo mal, **Corregir decreto** registra uno nuevo y el anterior
   queda sin efecto.
6. **Certificado con QR** para imprimir y exhibir en el local. Quien escanea el QR ve si está vigente.
7. **Dar de baja** registra el decreto de baja. No se puede deshacer.

La pestaña **Emitidas** abre con lo que hay que atender: vencidas, por vencer, sin inspección o
listas para la definitiva. **Ver todas** muestra el resto.

### Configuración

Plazos (días de la provisoria y de cada prórroga, cuántas prórrogas, días para subsanar, si la
definitiva vence), si la inspección es obligatoria, el firmante sugerido y el texto del decreto (con
una vista de ejemplo). Las **calles** se cargan en **Comercio → Callejero**. Acá están las listas de **rubros** con sus
requisitos y **papeles que se piden**. Lo que ya se usó se desactiva, no se borra.

## Rentas

Menú **Rentas**. Entra la oficina de Rentas (carga los valores), las oficinas de consulta (ven los
valores y las liquidaciones, y calculan), las oficinas que liquidan algún rubro y los administradores. Las oficinas las elige un administrador en **Rentas →
Configuración → Modificar configuración**. Las boletas de inmuebles y comercio se siguen emitiendo en
el sistema actual.

### Calculadora

1. Elegí la fecha: se usan los valores que rigen ese día.
2. Elegí **Inmuebles**, **Comercio** o **Aranceles y otros derechos** y completá los datos.
3. **Calcular** muestra el total, cada paso y el artículo de la ordenanza.

Si hay más de una bonificación, **cada una se descuenta de lo que quedó después de la anterior**. Por ejemplo,
$ 10.450 menos 20 % son $ 8.360; menos 10 %, $ 7.524; menos 10 %, $ 6.771,60, que redondeado da $ 6.700. Es igual en
todas las categorías y por mes, semestre o año (el pago anticipado suma su 10 % a la misma cuenta). En un
baldío cada una va a la mitad: 10 %, 5 % y 5 %. El tope del 40 % del artículo 7 no se aplica, salvo que se
active en Configuración.

En **Obra privada** hay que indicar si es la **primera y única vivienda familiar**: en ese caso no paga los
primeros 80 m² (artículo 42). Por ejemplo, con 220 m² paga por 140. Si es una ampliación, escribí los metros ya
construidos: con 50 construidos, quedan 30 exentos.

No guarda nada ni emite boletas. Las bonificaciones las marca quien atiende: el sistema todavía no
sabe si la cuenta tiene deuda.

### Liquidaciones

Lo que tiene que pagar una persona por un trámite o un arancel (publicidad, construcción, sellados,
cementerio y demás).

1. **Nueva liquidación**. A la izquierda, **quién paga**: escribí el DNI o CUIT y tocá **Buscar**. Si ya
   está cargado, se completa el nombre y aparecen lo que ya pagó y las liquidaciones que tiene sin
   pagar. Si no, escribí el nombre. Elegí si el trámite es de **un inmueble** (lleva la
   nomenclatura, de 12 o 15 números), de **un comercio** (lleva su número) o de ninguno de los dos,
   como un sellado. Si sirve, agregá una referencia (por ejemplo, el
   expediente).
2. A la derecha, **qué paga**: elegí el rubro, el arancel y las cantidades, y **Agregar a la
   liquidación**. Se pueden juntar varios.
3. **Emitir liquidación** e **Imprimir**. La persona la lleva a la caja, que lee el código de
   barras. Solo sirve en la caja del municipio: no se puede pagar en Rapipago ni Pago Fácil.

- **Lo que ya pagó** muestra los últimos 20 pagos hechos en la caja de 1908, con el DNI o el CUIT de la
  persona. No muestra los pagos anteriores ni los de Rapipago, el banco o la web, que están en el
  sistema actual de Rentas, y no dice si tiene deuda. Una oficina que no es Rentas ve solo los
  aranceles que liquida.
- Usa los valores que rigen ese día. Hasta el 31/12/2026, Rentas y Antenas trabajan como si fuera el
  01/01/2027: las liquidaciones salen con esa fecha y con los valores de la OTA 2027. Los recibos de la
  caja llevan la fecha real.
- Vence a los días que diga Configuración (30, si nadie lo cambió). Vencida no se cobra: hay que
  hacer otra con los valores del día.
- Una liquidación emitida no se corrige: se **Anula** con motivo y se hace otra. Si ya se cobró,
  primero Tesorería tiene que anular el cobro.
- La lista muestra si está pendiente, cobrada (con el recibo), vencida o anulada. Se busca por
  número, nombre, documento, nomenclatura, comercio o referencia.
- Una oficina que no es Rentas liquida solo los rubros que le asignaron y ve las liquidaciones que
  llevan alguno.
- Si la caja avisa que falta el concepto, se elige en **Tesorería → Configuración**, en el concepto.

### Contribuyentes

Todo lo que 1908 sabe de una persona, una empresa o un inmueble. Los ven Rentas, las oficinas de
consulta y los administradores. Los datos de inmuebles, cuotas y planes son copias de los informes del
sistema actual de Rentas, cada una con su fecha: **no sirven para cobrar ni para certificar si hay
deuda**.

- **Buscar**: por nombre, DNI o CUIT, nomenclatura o domicilio. Arriba salen las personas y empresas, y
  abajo los inmuebles. **Ver los que tienen el detalle de cuotas** lista los que tienen subida su
  cuenta corriente.
- **La ficha de una persona o empresa** se abre tocando su nombre, también en el plan de pago de un
  inmueble. Arriba queda siempre quién es; abajo, una pestaña para cada cosa que tiene su DNI o CUIT:
  inmuebles, comercios, trámites y certificados (con el recibo y cómo se pagó cada uno), planes, pagos
  en la caja, todos sus movimientos por fecha, su documentación y los cambios en sus datos. El número de
  cada pestaña dice cuántos hay. La habilitación de cada comercio se ve solo si además tenés acceso a
  Habilitaciones, y la inscripción como proveedor, si revisás proveedores.
- **Nuevo contribuyente** (Rentas y administradores): alcanza con el DNI o CUIT y el nombre o la razón social.
  Lo demás se completa cuando se tiene: condición ante el IVA y categoría de monotributo, Tarjeta RIVA+,
  domicilio real, fiscal y para avisos, contacto y, en una empresa, su representante. **Falta completar**, en
  la ficha, dice qué falta. Si el DNI ya está, avisa y ofrece abrir su ficha. **Completar sus datos** hace
  lo mismo con quien ya aparecía por un pago o un plan.
- **Nuevo inmueble**, en la pestaña Inmuebles: alcanza con la nomenclatura. Los demás datos son los que
  cambian la tasa o un trámite según la OTA: categoría, distrito, edificado o baldío, PH, unidades de más,
  subdivisión, consorcio, red cloacal y superficies. Si la nomenclatura ya existe, usá **Vincular uno ya
  cargado**. Un inmueble del padrón se corrige con **Completar sus datos**: lo que cargás se muestra
  primero, y subir o borrar un informe no lo cambia.
- **Nuevo comercio**, en la pestaña Comercios: si ya tiene trámite en Habilitaciones, elegilo de la lista, y el
  nombre, el rubro, el domicilio y la nomenclatura salen de ahí. Se suma lo que pide la OTA: modalidad, régimen,
  zona, ingresos declarados, inscripción municipal, superficie, mesas en la vereda y carteles. **Cómo paga la
  Tasa Comercial** se arma solo con la condición ante el IVA del contribuyente.
- Las calles, los barrios y los rubros se sugieren al escribir, y se puede escribir otro.
- **Usar mi ubicación** guarda dónde está el celular o la computadora en ese momento: usalo parado en el
  lugar. También se puede escribir la latitud y la longitud y, si el mapa está habilitado, **Marcar en el
  mapa**.
- **Documentación**: PDF, fotos, Excel y Word, de hasta 10 MB cada uno, o una foto sacada en el momento. Los PDF
  y las fotos se ven en la pantalla; Excel y Word se descargan.
- **Dar de baja** pide la fecha y el motivo. No borra nada y se puede volver atrás. En **Cambios** queda quién
  cambió qué, con lo anterior y lo nuevo.
- **¿Son suyos?**: el padrón trae el nombre del titular, pero no su DNI. Por eso los inmuebles a un
  nombre parecido aparecen aparte. Rentas toca **Es suyo** para sumarlos a la ficha, y **No es suyo** para
  deshacerlo. Confirmalo con el documento a la vista: puede ser otra persona con el mismo nombre.
- **La ficha de un inmueble**: sus datos y las pestañas cuotas, planes, trámites y comercios. Con **Cargar
  DNI o CUIT del titular**, Rentas lo une a la ficha de esa persona o empresa. Si no se subió su cuenta
  corriente, no se ve el detalle de las cuotas: no significa que no deba. «Sin fecha de pago» es lo que
  figura en el informe.
- **La ficha de un comercio** se abre desde la persona o el inmueble. En la pestaña **Habilitación** están el
  estado, el vencimiento, las inspecciones, los papeles y los requisitos del rubro. Se ve si tu oficina está
  entre las que consultan Habilitaciones, en la Configuración de ese módulo. Si todavía no se cargó en Rentas, abre la
  de Habilitaciones.
- **Lo que todavía no está**: pagos en Rapipago, el banco o la web, certificados emitidos por el sistema
  actual, e importes y pagos de cada cuota de los planes. Los expedientes tampoco, porque la carátula no
  tiene el DNI de quien inicia.
- **Planes de pago**: los que tienen cuotas impagas, primero los que más deben. **Ver todos los
  planes** suma los que están al día.
- **Informes subidos** (suben y borran Rentas y los administradores): **Subir informe** acepta el
  padrón de contribuyentes, la vista completa de la cuenta corriente y el estado de planes de pago, tal
  como los exporta el sistema. **Revisar** dice qué trae y **Subir** lo guarda. La cuenta corriente no
  dice de qué fecha es: hay que escribirla.
- **Borrar** saca de 1908 todo lo que trajo ese informe. Si un inmueble o un plan está en varios, se
  muestra el del más nuevo.

### Valores de la OTA

- **Ver valores** muestra todos los importes de una norma. **Modificar** corrige uno.
- Si un decreto sube la UTM a mitad de año: **Agregar norma**, con la fecha desde la que rige y
  «Vacía», y adentro cargá solo la UTM. Los cálculos de fechas anteriores no cambian.
- Para la OTA del año siguiente: **Agregar norma** copiando los valores de la actual, y corregí los
  que cambian.
- La marca **Confirmada** evita que un valor se cambie por error. La OTA 2027 ya la tiene: para
  corregir algo, **Modificar** → sacale la marca, cambiá el valor y volvé a ponerla.

Los conceptos (por ejemplo, un arancel que no existía) no se agregan desde la pantalla: hay que pedirlo.

### Configuración

Un administrador elige ahí la oficina de Rentas, las que consultan y **qué oficina liquida cada
rubro** (por ejemplo, Construcción la oficina de Obras). También están los días para pagar una
liquidación, que Rentas tiene que confirmar, y dos criterios que definió el municipio: se redondea a los
$ 100 después de las bonificaciones, y en un baldío cada bonificación va a la mitad. Ahí también se puede
activar el tope del 40 % de las bonificaciones, que está desactivado.

## Antenas

Registro, inspección y cobro de las antenas. Está en **Rentas → Antenas**. La empresa que inspecciona entra con su
propio usuario y ve solamente esta sección.

### Cargar y completar datos

- **Cargar planilla**: sube el Excel de torres de la empresa. Primero muestra cuáles son nuevas, cuáles ya estaban y
  cuáles tienen errores; recién se guarda con **Cargar las nuevas**. Las que ya estaban no se cambian.
- **Agregar antena**: una por una. Lo que no se sabe se deja vacío y se completa después.
- En la lista, **Ver → Con datos por completar** muestra las que tienen algo pendiente. Se entra a la antena y se
  completa con **Corregir datos**. Sin el tipo y sin saber si está en terreno o azotea, no se puede cobrar.
- **Dar de baja** pide el motivo. La antena sale de la lista de activas y conserva toda su historia.

### Inspeccionar

En la antena, **Inspecciones → Registrar inspección**: se marca cada punto, se escribe qué hay que corregir y
hasta cuándo, y se adjuntan el acta y las fotos. Se puede hacer desde el celular.

### Cobrar

- **Inspección anual** carga de una vez lo que corresponde este año a todas las antenas con los datos completos.
- **Cargar deuda anterior**, en Pagos de la antena, es para lo que quedó de otros años.
- En **Contribuyentes**, la pestaña Cuenta junta la deuda de todas sus antenas, con el interés al día. Se marca lo que se
  paga y se toca **Emitir boleta**, que se paga en la caja de Tesorería con el código de barras o el número.
- **Armar plan de pago**: de contado con quita, o en cuotas. **Calcular** muestra el resultado antes de confirmar. La
  boleta de cada cuota se emite desde el plan.

### Habilitar una antena nueva

Hacen falta los papeles, la inspección conforme y el pago. La ficha dice qué falta, y el botón de habilitar
aparece cuando está todo.

### Configuración

La cambia un administrador: la oficina que se ocupa (Rentas, salvo que se elija otra), qué puede hacer la empresa, el vencimiento de la anual,
los plazos, las cuotas, los papeles y los puntos de inspección. Los importes y los porcentajes se cambian en
Rentas → Valores de la OTA.

## Salir

Botón **Salir**, arriba a la derecha. Cierra la sesión en este sistema y en el ingreso único.
