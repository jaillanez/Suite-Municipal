/* Prueba de punta a punta de los tipos de contratación, en un navegador real.
 *
 * Mismos requisitos y cuidados que compras.cjs (servicios locales, datos ficticios PRUEBA-E2E y ZZZ,
 * que se borran al terminar; no corre si ya existen).
 *
 *   node apps/web/e2e/contratacion.cjs
 *
 * Los topes y porcentajes son inventados: no salen de ninguna norma. Un administrador carga dos tipos;
 * Compras elige el sugerido, carga el pliego, el proveedor lo baja con su enlace, se registra y se
 * devuelve la garantía de oferta y se adjudica con motivo por no llegar al mínimo de presupuestos.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const ANIO = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan', year: 'numeric' }).format(
  new Date(),
);
const SECRETARIA = 'PRUEBA-E2E Secretaría';
const COMPRAS = 'PRUEBA-E2E Compras';
const PROV = { a: 'PRUEBA-E2E Proveedor A', b: 'PRUEBA-E2E Proveedor B', c: 'PRUEBA-E2E Proveedor C' };
const DIRECTA = 'PRUEBA-E2E Directa';
const LICITACION = 'PRUEBA-E2E Licitación';
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function sql(sentencia) {
  if (DB_URL) {
    return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
  }
  const compose = path.join(__dirname, '..', '..', '..', 'infra', 'docker-compose.yml');
  return execFileSync(
    'docker',
    ['compose', '-f', compose, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'municipal', '-tAc', sentencia],
    { stdio: 'pipe' },
  )
    .toString()
    .trim();
}

let estadoPrevio = null; // configuración de compras y número de pedido antes de la prueba

function limpiar() {
  const exp = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  const ped = `SELECT id FROM compras.pedido WHERE expediente_id IN (${exp})`;
  sql(`UPDATE compras.pedido_item SET presupuesto_adjudicado_id = NULL WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.precio WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto_archivo WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto WHERE pedido_id IN (${ped})`);
  for (const tabla of ['garantia', 'pliego', 'contratacion']) {
    sql(`DELETE FROM compras.${tabla} WHERE pedido_id IN (${ped})`);
  }
  const tipos = "SELECT id FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-E2E%'";
  sql(`DELETE FROM compras.tipo_regla WHERE forma_id IN (${tipos})`);
  sql("DELETE FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql(`DELETE FROM compras.invitacion WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.solicitud WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido_item WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido WHERE id IN (${ped})`);
  if (estadoPrevio) {
    const [oficina, maximo, correo, dias, numero] = estadoPrevio;
    sql(`UPDATE compras.configuracion SET oficina_compras = '${oficina}', max_presupuestos = ${maximo}, invitar_por_correo = ${correo}, dias_repetidos = ${dias} WHERE id = 1`);
    if (numero === '') sql(`DELETE FROM compras.numerador WHERE anio = ${ANIO}`);
    else sql(`UPDATE compras.numerador SET ultimo = ${numero} WHERE anio = ${ANIO}`);
  }
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${exp})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM proveedores.proveedor_rubro WHERE rubro_id IN (SELECT id FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-E2E%')");
  sql("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-E2E%'");
}

function preparar() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba PRUEBA-E2E / ZZZ: esta prueba no corre para no tocarlos.');
  }
  const cfg = sql('SELECT oficina_compras || \'|\' || max_presupuestos || \'|\' || invitar_por_correo || \'|\' || coalesce(dias_repetidos::text, \'null\') FROM compras.configuracion WHERE id = 1');
  const numero = sql(`SELECT ultimo FROM compras.numerador WHERE anio = ${ANIO}`);
  estadoPrevio = [...cfg.split('|'), numero];
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) VALUES ' +
      `('PRBA', '${SECRETARIA}', true, now(), 'PRUEBA-E2E'), ('PRBB', '${COMPRAS}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ' +
      "(gen_random_uuid(), 'PRBA', 'contador.prueba@rivadavia.test', 'Contadora De Prueba', true, now(), 'PRUEBA-E2E'), " +
      "(gen_random_uuid(), 'PRBB', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, now(), 'PRUEBA-E2E')",
  );
  // Proveedores ficticios: CUIT inventados (no válidos) y correos de un dominio de prueba.
  const proveedores = [
    [PROV.a, '30999999011', 'inscripto'],
    [PROV.b, '30999999022', 'inscripto'],
    [PROV.c, '30999999043', 'inscripto'],
  ];
  for (const [nombre, cuit, estado] of proveedores) {
    sql(
      'INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, domicilio_fiscal, localidad, ' +
        'provincia, codigo_postal, telefono, email, condicion_iva, ingresos_brutos, estado, presentada_en, ' +
        'actualizado_en, enlace_hash, enlace_vence_en) VALUES (gen_random_uuid(), ' +
        `'${cuit}', '${nombre}', '', 'Calle Ficticia 123', 'Rivadavia', 'San Juan', '5400', '0000000000', ` +
        `'proveedor${cuit.slice(-2)}@prueba.test', 'Responsable inscripto', '0000000', '${estado}', now(), now(), ` +
        `md5('${cuit}') || md5('e2e${cuit}'), now())`,
    );
  }
  // El pedido ya confirmado y el expediente en la oficina de Compras de prueba (el recorrido hasta
  // acá lo cubre compras.cjs).
  sql(
    "INSERT INTO proveedores.rubro (id, nombre, activo, actualizado_en, actualizado_por) VALUES (gen_random_uuid(), 'PRUEBA-E2E Almacén', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    "INSERT INTO proveedores.proveedor_rubro SELECT p.id, r.id FROM proveedores.proveedor p, proveedores.rubro r " +
      `WHERE r.nombre = 'PRUEBA-E2E Almacén' AND p.razon_social IN ('${PROV.a}', '${PROV.b}')`,
  );
  sql("UPDATE compras.configuracion SET oficina_compras = 'PRBB', max_presupuestos = 3, invitar_por_correo = false, dias_repetidos = 30");
  sql(
    'INSERT INTO expedientes.expediente (id, numero, letra, anio, asunto, fecha_caratula, oficina_iniciadora, ' +
      'oficina_actual, estado, fojas_iniciales, ultimo_folio, cantidad_actuaciones, creado_en, creado_por, ' +
      'actualizado_en, llego_en) VALUES (gen_random_uuid(), 99904, ' +
      `'ZZZ', ${ANIO}, 'Compra de mercadería PRUEBA-E2E', current_date, 'PRBA', 'PRBB', 'en_oficina', 1, 1, 0, now(), 'PRUEBA-E2E', now(), now())`,
  );
  sql(
    'INSERT INTO compras.pedido (id, anio, numero, expediente_id, oficina_solicitante, oficina_destino, fecha, ' +
      'observaciones, justificacion, lugar_entrega, valor_estimado, rubro_id, estado, creado_en, creado_por, ' +
      `confirmado_en, confirmado_por, actualizado_en) SELECT gen_random_uuid(), ${ANIO}, 99904, e.id, 'PRBA', 'PRBA', ` +
      "current_date, 'Nota interna PRUEBA-E2E', 'Merienda PRUEBA-E2E', 'Depósito PRUEBA-E2E', 777888.99, r.id, " +
      "'confirmado', now(), 'PRUEBA-E2E', now(), 'PRUEBA-E2E', now() FROM expedientes.expediente e, " +
      "proveedores.rubro r WHERE e.numero = 99904 AND e.letra = 'ZZZ' AND r.nombre = 'PRUEBA-E2E Almacén'",
  );
  // Otro pedido de la misma oficina y rubro, para el aviso de repetidos.
  sql(
    'INSERT INTO expedientes.expediente (id, numero, letra, anio, asunto, fecha_caratula, oficina_iniciadora, ' +
      'oficina_actual, estado, fojas_iniciales, ultimo_folio, cantidad_actuaciones, creado_en, creado_por, ' +
      'actualizado_en, llego_en) VALUES (gen_random_uuid(), 99905, ' +
      `'ZZZ', ${ANIO}, 'Otra compra de mercadería PRUEBA-E2E', current_date, 'PRBA', 'PRBB', 'en_oficina', 1, 1, 0, now(), 'PRUEBA-E2E', now(), now())`,
  );
  sql(
    'INSERT INTO compras.pedido (id, anio, numero, expediente_id, oficina_solicitante, oficina_destino, fecha, ' +
      'observaciones, justificacion, valor_estimado, rubro_id, estado, creado_en, creado_por, confirmado_en, ' +
      `confirmado_por, actualizado_en) SELECT gen_random_uuid(), ${ANIO}, 99905, e.id, 'PRBA', 'PRBA', current_date, ` +
      "'', 'PRUEBA-E2E', 300000, r.id, 'confirmado', now(), 'PRUEBA-E2E', now(), 'PRUEBA-E2E', now() " +
      "FROM expedientes.expediente e, proveedores.rubro r WHERE e.numero = 99905 AND e.letra = 'ZZZ' " +
      "AND r.nombre = 'PRUEBA-E2E Almacén'",
  );
  sql(
    'INSERT INTO compras.pedido_item (id, pedido_id, orden, descripcion, cantidad, unidad, motivo_adjudicacion) ' +
      "SELECT gen_random_uuid(), p.id, x.orden, x.d, x.c, 'Kilogramo', '' FROM compras.pedido p, " +
      "(VALUES (1, 'Azúcar PRUEBA-E2E', 50), (2, 'Café PRUEBA-E2E', 2.5)) AS x(orden, d, c) WHERE p.numero = 99904",
  );
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

/** Confirma la ventana y espera el aviso de éxito. */
async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

/** Abre una ventana por el botón y la devuelve. */
async function abrir(pagina, boton, titulo) {
  // Si el botón se toca antes de que la página termine de cargar (hidratación), no abre nada:
  // se vuelve a tocar una vez.
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await b.click();
  }
  return dialogo;
}

/** Genera el enlace de un invitado y lo devuelve. */
async function enlaceDe(pagina, proveedor) {
  const d = await abrir(pagina, `Enlace para ${proveedor}`, `Enlace para ${proveedor}`);
  await d.getByRole('button', { name: 'Generar enlace' }).click();
  const enlace = await d.getByLabel('Enlace personal').inputValue();
  await d.getByRole('button', { name: 'Cerrar' }).click();
  await pagina.locator('dialog[open]').waitFor({ state: 'detached' }).catch(() => {});
  assert.match(enlace, /\/cotizar\/[\w-]{40,}$/);
  return `${WEB}${new URL(enlace).pathname}`;
}

function plazo(dias) {
  const f = new Date(Date.now() + dias * 86400000);
  const dia = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(f);
  return { dia, texto: `${dia.split('-').reverse().join('/')} 12:30` };
}

async function main() {
  preparar();
  const pdfFicticio = { name: 'PRUEBA-E2E.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 PRUEBA-E2E') };
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    // --- Un administrador carga los tipos con valores inventados ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/compras/configuracion`);
    await admin.getByText('Todavía no hay topes cargados').waitFor();
    let d;
    for (const nombre of [DIRECTA, LICITACION]) {
      d = await abrir(admin, 'Agregar tipo', 'Agregar tipo de contratación');
      await d.getByLabel('Nombre').fill(nombre);
      await confirmar(admin, d, 'Agregar', 'Se agregó la forma de contratación.');
      await admin.getByRole('heading', { name: nombre }).waitFor();
    }
    d = await abrir(admin, `Cargar valores de ${DIRECTA}`, `Valores de ${DIRECTA}`);
    await d.getByLabel('Hasta qué importe se usa').selectOption({ label: 'Hasta un tope' });
    await d.getByLabel('Tope en pesos').fill('un millón');
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByText('El tope no es un número válido.').waitFor();
    await d.getByLabel('Tope en pesos').fill('500.000');
    await d.getByLabel(/^Mínimo de presupuestos/).fill('1');
    await confirmar(admin, d, 'Guardar', 'Se guardaron los valores');
    await admin.getByText('Hasta $ 500.000,00 · Al menos 1 presupuesto').first().waitFor();

    d = await abrir(admin, `Cargar valores de ${LICITACION}`, `Valores de ${LICITACION}`);
    await d.getByLabel('Hasta qué importe se usa').selectOption({ label: 'Para cualquier importe' });
    await d.getByLabel(/^Mínimo de presupuestos/).fill('2');
    await d.getByLabel('Pliego', { exact: true }).check();
    await d.getByLabel('Garantía de oferta', { exact: true }).check();
    await d.getByLabel('Porcentaje de la garantía de oferta').fill('1');
    await d.getByLabel('Garantía de cumplimiento', { exact: true }).check();
    await d.getByLabel('Porcentaje de la garantía de cumplimiento').fill('5');
    await confirmar(admin, d, 'Guardar', 'Se guardaron los valores');
    await admin.getByText(/Garantía de oferta del 1 % · Garantía de cumplimiento del 5 %/).first().waitFor();
    assert.equal(await admin.getByText('Todavía no hay topes cargados').count(), 0);
    await admin.screenshot({ path: path.join(CAPTURAS, 'contratacion-configuracion.png'), fullPage: true });
    ok('un administrador agrega dos tipos y carga topes, mínimo, pliego y garantías con su fecha');

    // --- Compras ve lo que corresponde ---
    const urlPedido = `${WEB}/compras/pedidos/${sql('SELECT id FROM compras.pedido WHERE numero = 99904')}`;
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(urlPedido);
    await compras.getByText(`Por $ 777.888,99 corresponde ${LICITACION}.`).waitFor();
    await compras.getByText('La misma oficina pidió algo parecido').waitFor();
    await compras.getByRole('link', { name: `Pedido n.º 99905/${ANIO}` }).waitFor();
    ok('sugiere el tipo por el importe y avisa que la oficina ya pidió algo del mismo rubro');

    const titulo = `Tipo de contratación del pedido n.º 99904/${ANIO}`;
    d = await abrir(compras, 'Elegir tipo', titulo);
    assert.equal(await d.getByLabel('Motivo').count(), 0, 'el sugerido no pide motivo');
    await d.getByLabel('Tipo', { exact: true }).selectOption({ label: DIRECTA });
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByText(`Escribí por qué no es «${LICITACION}»`).waitFor();
    await d.getByLabel('Tipo', { exact: true }).selectOption({ label: `${LICITACION} (sugerido)` });
    await confirmar(compras, d, 'Guardar', 'Se guardó el tipo de contratación.');
    await compras.getByText('Todavía no cumple lo que pide este tipo:').waitFor();
    ok('si elige otro tipo pide el motivo; con el sugerido, no');

    // --- Las reglas cambian: no dejar adjudicar, la norma y los valores del año que viene ---
    d = await abrir(admin, `Cargar valores de ${DIRECTA}`, `Valores de ${DIRECTA}`);
    await d.getByLabel('Si la compra no cumple algo').selectOption({ label: 'No deja adjudicar' });
    await d.getByLabel(/^Norma/).fill('Norma PRUEBA-E2E');
    await confirmar(admin, d, 'Guardar', 'Se guardaron los valores');
    await admin.getByText(/Si falta algo, no deja adjudicar · Norma PRUEBA-E2E/).first().waitFor();
    d = await abrir(admin, `Cargar valores de ${DIRECTA}`, `Valores de ${DIRECTA}`);
    await d.getByLabel('Rigen desde').fill(`${Number(ANIO) + 1}-01-01`);
    await d.getByLabel('Tope en pesos').fill('800.000');
    await d.getByLabel(/^Norma/).fill(`Norma ${Number(ANIO) + 1} PRUEBA-E2E`);
    await d.screenshot({ path: path.join(CAPTURAS, 'contratacion-valores.png') });
    await confirmar(admin, d, 'Guardar', 'Se guardaron los valores');
    await admin.getByText('Valores por fecha (2)').click();
    await admin.getByText(/todavía no rige/).waitFor();
    await admin.screenshot({ path: path.join(CAPTURAS, 'contratacion-por-fecha.png'), fullPage: true });
    d = await abrir(compras, 'Cambiar tipo', titulo);
    await d.getByLabel('Tipo', { exact: true }).selectOption({ label: DIRECTA });
    await d.getByLabel('Motivo').fill('Motivo PRUEBA-E2E');
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByText(/pasa el tope de .*Elegí otro tipo\./).waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('un tipo puede no dejar pasar el tope, y se cargan los valores del año que viene sin tocar los de hoy');

    // --- Pliego ---
    const { dia } = plazo(3);
    const pedir = `Pedir precios para el pedido n.º 99904/${ANIO}`;
    d = await abrir(compras, 'Pedir precios', pedir);
    await d.getByLabel('Se reciben presupuestos hasta').fill(dia);
    await d.getByLabel('Hora', { exact: true }).fill('12:30');
    for (const p of [PROV.a, PROV.b]) await d.getByLabel(p).check();
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByText('lleva pliego: cargalo antes de pedir precios').waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    d = await abrir(compras, 'Cargar pliego', 'Cargar el pliego');
    await d.getByLabel('Qué es').fill('Pliego de condiciones PRUEBA-E2E');
    await d.getByLabel(/^Archivo/).setInputFiles(pdfFicticio);
    await confirmar(compras, d, 'Cargar', 'Se agregó el archivo al pliego');
    const interno = await compras.getByRole('link', { name: 'Pliego de condiciones PRUEBA-E2E' }).getAttribute('href');
    assert.equal((await (await compras.request.get(`${WEB}${interno}`)).body()).toString(), '%PDF-1.4 PRUEBA-E2E');
    d = await abrir(compras, 'Pedir precios', pedir);
    await d.getByLabel('Se reciben presupuestos hasta').fill(dia);
    await d.getByLabel('Hora', { exact: true }).fill('12:30');
    for (const p of [PROV.a, PROV.b]) {
      if (!(await d.getByLabel(p).isChecked())) await d.getByLabel(p).check();
    }
    await confirmar(compras, d, 'Guardar', 'Se guardó el pedido de precios.');
    await compras.getByText('Contestaron 0 de 2.').waitFor();
    assert.equal(await compras.getByRole('button', { name: /^Quitar Pliego/ }).count(), 0, 'ya no se quita');
    ok('sin el pliego no se piden precios; se carga y queda fijo al pedirlos');

    const provA = await nueva({ ...devices['Pixel 7'] });
    await provA.goto(await enlaceDe(compras, PROV.a));
    const publico = await provA.getByRole('link', { name: 'Pliego de condiciones PRUEBA-E2E' }).getAttribute('href');
    const bajado = await provA.request.get(`${WEB}${publico}`);
    assert.equal((await bajado.body()).toString(), '%PDF-1.4 PRUEBA-E2E');
    await provA.screenshot({ path: path.join(CAPTURAS, 'contratacion-proveedor.png'), fullPage: true });
    await provA.getByRole('button', { name: 'Cargar mis precios' }).click();
    await provA.getByLabel(/^1\. Azúcar/).fill('10.000');
    await provA.getByLabel(/^2\. Café/).fill('40.000');
    await provA.getByRole('button', { name: 'Enviar presupuesto' }).click();
    await provA.getByText('Recibimos tu presupuesto.').waitFor();
    ok('el proveedor baja el pliego desde el celular con su enlace y manda sus precios');

    // --- Vence el plazo: un solo presupuesto y sin garantía ---
    sql(
      "UPDATE compras.solicitud SET cierre_en = now() - interval '1 minute' WHERE pedido_id = " +
        '(SELECT id FROM compras.pedido WHERE numero = 99904)',
    );
    await compras.reload();
    await compras.getByText(`Falta la garantía de oferta de ${PROV.a} ($ 6.000,00).`).first().waitFor();
    d = await abrir(compras, 'Registrar garantía', 'Registrar una garantía recibida');
    await d.getByLabel('De quién y para qué').selectOption({ label: PROV.a });
    await d.getByLabel('Qué dejó').fill('Póliza n.º 000 PRUEBA-E2E');
    await d.getByLabel('Importe').fill('6.000');
    await confirmar(compras, d, 'Registrar', 'Se registró la garantía.');
    await compras.getByText('De mantenimiento de oferta · Póliza n.º 000 PRUEBA-E2E').waitFor();
    await compras.screenshot({ path: path.join(CAPTURAS, 'contratacion-compra.png'), fullPage: true });
    ok('avisa cuánto falta de garantía de oferta y Compras la registra');

    d = await abrir(compras, 'Adjudicar', `Adjudicar el pedido n.º 99904/${ANIO}`);
    await d.getByRole('button', { name: 'Adjudicar', exact: true }).click();
    await d.getByText('Para adjudicar igual, escribí el motivo.').waitFor();
    await d.getByLabel(/^Motivo para adjudicar igual/).fill('Se invitó a dos y contestó uno PRUEBA-E2E');
    await confirmar(compras, d, 'Adjudicar', 'Se adjudicó');
    await compras.getByText('Se invitó a dos y contestó uno PRUEBA-E2E').first().waitFor();
    await compras.getByText(`Falta la garantía de cumplimiento de ${PROV.a} ($ 30.000,00).`).waitFor();
    ok('con menos presupuestos que el mínimo pide el motivo, y adjudicado avisa la garantía de cumplimiento');

    const cual = `la garantía de oferta de ${PROV.a}`;
    d = await abrir(compras, `Devolver ${cual}`, `Devolver ${cual}`);
    await confirmar(compras, d, 'Anotar devolución', 'Se anotó la devolución');
    await compras.getByText(/· devuelta el/).waitFor();
    const texto = sql(
      "SELECT a.texto FROM expedientes.actuacion a JOIN expedientes.expediente e ON e.id = a.expediente_id " +
        "WHERE e.numero = 99904 AND e.letra = 'ZZZ' ORDER BY a.orden DESC LIMIT 1",
    );
    assert.match(texto, new RegExp(`Tipo de contratación: ${LICITACION}\\.`));
    assert.match(texto, /Garantías de oferta: PRUEBA-E2E Proveedor A, \$ 6\.000,00\./);
    ok('devuelve la garantía, y el tipo, el motivo y la garantía quedaron en el expediente');

    // --- El celular y la preventiva ---
    const celular = await nueva({ ...devices['Pixel 7'] });
    await ingresar(celular, 'compras.prueba', 'Prueba-Compras-2026');
    await celular.goto(urlPedido);
    await celular.getByRole('heading', { name: 'Tipo de contratación', exact: true }).waitFor();
    const ancho = await celular.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 0, 'en el celular no hay desplazamiento horizontal');
    await admin.goto(`${WEB}/gasto/configuracion`);
    await admin.getByRole('link', { name: 'Se cargan en Compras, Configuración' }).waitFor();
    ok('se ve bien en el celular, y Gasto manda a la única lista de tipos');

    assert.deepEqual(erroresConsola, []);
    ok('sin errores en la consola del navegador');
    console.log(`\n${pasos} pasos OK`);
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano los datos PRUEBA-E2E y ZZZ y revisar la configuración de compras.');
  }
  process.exit(1);
});
