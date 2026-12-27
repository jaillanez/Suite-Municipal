/* Prueba de punta a punta de Antenas, en un navegador real.
 *
 * Mismos requisitos y cuidados que rentas-aranceles.cjs (servicios locales, datos ficticios PRUEBA-E2E,
 * que se borran al terminar; no corre si ya existen). Necesita E2E_DB_URL y el usuario antenas.prueba.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/antenas.cjs
 *
 * La empresa de afuera entra solo a Antenas, sube su planilla, completa datos, carga deuda, emite la
 * boleta y arma un plan; la caja cobra; el municipio configura y anula. Falla si una pantalla obliga a
 * desplazarse más de un tercio.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, DB_URL]) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra «${url}»`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
const PLANILLA = path.join(__dirname, 'datos', 'torres-prueba.xlsx');
const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
);
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}
const sql = (s) => execFileSync('psql', [DB_URL, '-tAc', s], { stdio: 'pipe' }).toString().trim();

const T = "SELECT id FROM antenas.titular WHERE nombre LIKE 'PRUEBA-E2E%'";
const A = `SELECT id FROM antenas.antena WHERE titular_id IN (${T})`;
const L = `SELECT liquidacion_id FROM antenas.boleta WHERE titular_id IN (${T})`;
const HACE_UN_ANIO = new Date(Date.now() - 368 * 24 * 3600 * 1000).toISOString().slice(0, 10);
let previa = null;

function limpiar() {
  if (previa === null) return;
  const caja = "SELECT id FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'";
  const cobros = `SELECT id FROM caja.cobro WHERE caja_id IN (${caja})`;
  const conceptos = "SELECT id FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'";
  sql(`DELETE FROM caja.liquidacion_cobrada WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro_linea WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro WHERE caja_id IN (${caja})`);
  sql(`DELETE FROM caja.sesion WHERE caja_id IN (${caja})`);
  sql("DELETE FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql(`DELETE FROM caja.concepto_rubro WHERE concepto_id IN (${conceptos})`);
  sql("DELETE FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql('UPDATE caja.numerador n SET ultimo = COALESCE((SELECT max(numero) FROM caja.cobro c WHERE c.anio = n.anio), 0)');
  sql(`DELETE FROM antenas.boleta_cargo WHERE liquidacion_id IN (${L})`);
  sql(`DELETE FROM antenas.boleta WHERE titular_id IN (${T})`);
  sql(`DELETE FROM antenas.cargo WHERE titular_id IN (${T})`);
  sql(`DELETE FROM antenas.cuota WHERE plan_id IN (SELECT id FROM antenas.plan WHERE titular_id IN (${T}))`);
  sql(`DELETE FROM antenas.plan WHERE titular_id IN (${T})`);
  sql(`DELETE FROM antenas.archivo WHERE antena_id IN (${A})`);
  sql(`DELETE FROM antenas.inspeccion WHERE antena_id IN (${A})`);
  sql(`DELETE FROM antenas.antena WHERE titular_id IN (${T})`);
  sql("DELETE FROM antenas.titular WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM antenas.documento WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql(
    "UPDATE antenas.numerador SET ultimo = CASE WHEN clave = 'antena' THEN COALESCE((SELECT max(numero) FROM antenas.antena), 0) " +
      "ELSE COALESCE((SELECT max(numero) FROM antenas.plan WHERE 'plan:' || anio = clave), 0) END",
  );
  const liquidaciones = "SELECT id FROM rentas.liquidacion WHERE contribuyente LIKE 'PRUEBA-E2E%'";
  sql(`DELETE FROM rentas.liquidacion_linea WHERE liquidacion_id IN (${liquidaciones})`);
  sql("DELETE FROM rentas.liquidacion WHERE contribuyente LIKE 'PRUEBA-E2E%'");
  sql('UPDATE rentas.numerador n SET ultimo = COALESCE((SELECT max(numero) FROM rentas.liquidacion l WHERE l.anio = n.anio), 0)');
  sql("DELETE FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%'");
  const c = JSON.parse(previa);
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${c.oficina_tesoreria} WHERE id = 1`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBT'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBT'");
  sql(`UPDATE antenas.configuracion SET dias_boleta = ${c.dias_boleta}, empresa_planes = ${c.empresa_planes}`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM antenas.antena) + (SELECT count(*) FROM caja.concepto_rubro) + ` +
      "(SELECT count(*) FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene antenas, rubros o datos PRUEBA-E2E: esta prueba no corre.');
  previa = sql(
    'SELECT json_build_object(\'dias_boleta\', a.dias_boleta, \'empresa_planes\', a.empresa_planes, ' +
      "'oficina_tesoreria', coalesce(quote_literal(t.oficina_tesoreria), 'NULL')) " +
      'FROM antenas.configuracion a, tesoreria.configuracion t WHERE t.id = 1',
  );
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES ('PRBT', 'PRUEBA-E2E Tesorería', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRBT', 'mesa.prueba@rivadavia.test', 'PRUEBA-E2E mesa.prueba', true, now(), 'PRUEBA-E2E')",
  );
  sql("UPDATE tesoreria.configuracion SET oficina_tesoreria = 'PRBT' WHERE id = 1");
  sql(
    'INSERT INTO caja.caja (id, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRUEBA-E2E Caja', true, now(), 'PRUEBA-E2E')",
  );
}

async function ingresar(pagina, usuario, clave, destino) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}${destino}`);
}

/** Abre una ventana por el botón y la devuelve (reintenta si la página todavía no respondía). */
async function abrir(pagina, boton, titulo) {
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 4000 });
  } catch {
    await b.click();
    await dialogo.waitFor();
  }
  return dialogo;
}

async function confirmar(pagina, dialogo, boton, aviso) {
  await dialogo.getByRole('button', { name: boton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

const largas = [];
/** Captura la pantalla y controla que no haya que desplazarse de más. */
async function foto(pagina, nombre, { impreso = false } = {}) {
  await pagina.waitForLoadState('networkidle');
  await pagina.screenshot({ path: path.join(CAPTURAS, `antenas-${nombre}.png`), fullPage: true });
  const [alto, ancho] = await pagina.evaluate(() => [
    document.documentElement.scrollHeight / window.innerHeight,
    document.documentElement.scrollWidth - window.innerWidth,
  ]);
  assert.ok(ancho <= 0, `${nombre} no se desplaza a lo ancho`);
  if (alto > 1.35 && !impreso) largas.push(`${nombre}: ${alto.toFixed(2)} pantallas`);
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({
      locale: 'es-AR',
      deviceScaleFactor: 2,
      viewport: { width: 1280, height: 860 },
      ...opciones,
    });
    // El mapa no sale a internet en la prueba.
    await ctx.route('https://tile.openstreetmap.org/**', (r) => r.fulfill({ contentType: 'image/png', body: PIXEL }));
    ctx.setDefaultTimeout(10_000);
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    p.on('pageerror', (e) => erroresConsola.push(`${p.url()} ${String(e).slice(0, 500)}`));
    return p;
  };
  try {
    // --- La empresa entra y ve solo Antenas ---
    const e = await nueva();
    await ingresar(e, 'antenas.prueba', 'Prueba-Antenas-2026', '/antenas');
    const menu = e.getByRole('navigation').first();
    assert.deepEqual(await menu.getByRole('link').allInnerTexts(), ['Antenas']);
    for (const [ruta, dato] of [
      ['/rentas/contribuyentes', /No tenés|no tiene/i],
      ['/tesoreria', /No tenés|no tiene/i],
    ]) {
      await e.goto(`${WEB}${ruta}`);
      await e.getByText(dato).first().waitFor();
    }
    ok('la empresa entra directo a Antenas y el resto del sistema no le responde');

    // --- Sube la planilla: primero la revisa ---
    await e.goto(`${WEB}/antenas`);
    let d = await abrir(e, 'Cargar planilla', 'Cargar planilla de torres');
    await d.locator('input[type=file]').setInputFiles(PLANILLA);
    await d.getByTestId('resumen-planilla').filter({ hasText: '12 torres nuevas, 0 ya cargadas, 1 con errores' }).waitFor();
    assert.equal(sql('SELECT count(*) FROM antenas.antena'), '0');
    await foto(e, 'planilla');
    await confirmar(e, d, 'Cargar las nuevas', 'Planilla cargada');
    await e.getByText('Página 1 de 2').waitFor();
    await foto(e, 'lista');
    d = await (async () => {
      await e.getByRole('button', { name: 'Ver en el mapa' }).click();
      return e.getByRole('dialog', { name: 'Antenas en el mapa' });
    })();
    await d.locator('.leaflet-marker-icon').nth(11).waitFor();
    await foto(e, 'mapa');
    await d.getByRole('button', { name: 'Cerrar' }).last().click();
    await e.getByRole('combobox', { name: 'Ver' }).selectOption('faltan');
    await e.getByText('Página 1 de 2').waitFor();
    await e.getByLabel('Buscar').fill('PRB-9001');
    await e.getByRole('button', { name: 'Buscar', exact: true }).click();
    await e.getByRole('link', { name: /PRB-9002/ }).waitFor({ state: 'detached' });
    ok('sube su planilla, la revisa antes de guardar y encuentra lo que falta completar');

    // --- Completa los datos de una antena ---
    await e.getByRole('link', { name: /PRB-9001/ }).click();
    await e.getByText(/Falta completar: tipo, terreno o azotea, altura/).waitFor();
    d = await abrir(e, 'Corregir datos', /Corregir datos de la antena/);
    await d.getByLabel('Tipo de estructura').selectOption('torre');
    await d.getByLabel('Dónde está apoyada').selectOption('terreno');
    await d.getByLabel('Altura en metros').fill('alto');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await d.getByRole('alert').filter({ hasText: 'La altura: escribí un número' }).waitFor();
    await d.getByLabel('Altura en metros').fill('42,5');
    await foto(e, 'corregir');
    await confirmar(e, d, 'Guardar', 'Datos guardados');
    await e.getByText(/Falta completar/).waitFor({ state: 'detached' });
    await foto(e, 'ficha');
    ok('completa los datos que faltaban');

    // --- Inspección con observaciones ---
    await e.getByRole('link', { name: /^Inspecciones/ }).click();
    d = await abrir(e, 'Registrar inspección', 'Registrar inspección');
    await d.getByLabel('Quién inspeccionó').fill('PRUEBA-E2E Inspector');
    const puntos = d.locator('fieldset');
    for (let i = 0; i < (await puntos.count()); i += 1) {
      await puntos.nth(i).getByLabel(i === 2 ? 'No cumple' : 'Cumple', { exact: true }).check();
    }
    await d.getByLabel('Qué hay que corregir').fill('Falta pintar la estructura.');
    await d.locator('input[type=file]').setInputFiles({ name: 'acta.png', mimeType: 'image/png', buffer: PIXEL });
    await foto(e, 'inspeccionar');
    await confirmar(e, d, 'Guardar', 'Inspección registrada');
    await e.getByText(/No cumple: conservación/).waitFor();
    await e.getByRole('button', { name: 'acta.png' }).click();
    await e.getByRole('dialog', { name: /^Inspección del/ }).getByRole('img').first().waitFor();
    await e.getByRole('dialog', { name: /^Inspección del/ }).getByRole('button', { name: 'Cerrar' }).click();
    await foto(e, 'inspecciones');
    ok('registra una inspección con acta, y lo observado lleva un plazo');

    // --- Cuenta: la del año, la deuda anterior y la boleta ---
    await e.getByRole('link', { name: /^Pagos/ }).click();
    d = await abrir(e, 'Cargar la inspección de este año', 'Inspección anual');
    await confirmar(e, d, 'Cargar', 'Quedó cargada la inspección anual');
    const anio = Math.max(new Date().getFullYear(), 2027); // hasta fin de 2026, Rentas trabaja con 2027
    for (const [i, importe] of ['2.000.000,00', '1.800.000,00'].entries()) {
      d = await abrir(e, 'Cargar deuda anterior', 'Cargar deuda anterior');
      await d.getByLabel('Año').fill(String(anio - 1 - i));
      await d.getByLabel('Importe', { exact: true }).fill(importe);
      await d.getByLabel('Importe a la fecha').fill(`31/03/${anio - 1 - i}`);
      await confirmar(e, d, 'Cargar', 'Deuda cargada');
      await d.waitFor({ state: 'hidden' });
    }
    await e.getByLabel(`Elegir Inspección anual ${anio}`, { exact: true }).check();
    await foto(e, 'pagos');
    await e.getByRole('button', { name: 'Emitir boleta' }).click();
    await e.waitForURL('**/antenas/boletas/*');
    const numero = (await e.getByTestId('numero').innerText()).trim();
    assert.match(numero, /^A-\d{6}\/\d{4}$/);
    await e.getByTestId('codigo-barras').waitFor();
    assert.equal(await e.getByRole('button', { name: 'Anular' }).count(), 0);
    await foto(e, 'boleta', { impreso: true });
    await e.pdf({ path: path.join(CAPTURAS, 'antenas-boleta.pdf'), format: 'A4' });
    ok('carga la inspección del año y deuda de antes, y emite la boleta');

    // --- Plan de pago con la deuda anterior ---
    await e.getByRole('link', { name: 'Volver al contribuyente' }).click();
    await e.getByRole('link', { name: /^Cuenta/ }).click();
    for (const a of [anio - 1, anio - 2]) await e.getByLabel(new RegExp(`^Elegir Inspección anual ${a}`)).check();
    await foto(e, 'cuenta');
    d = await abrir(e, 'Armar plan de pago', 'Armar plan de pago');
    await d.getByLabel('Forma de pago').selectOption('contado');
    await d.getByRole('button', { name: 'Calcular' }).click();
    await d.getByText('Quita por pagar de contado').waitFor();
    await d.getByLabel('Forma de pago').selectOption('normal');
    await d.getByRole('combobox', { name: 'Cuotas' }).selectOption('12');
    await d.getByRole('button', { name: 'Calcular' }).click();
    await d.getByText(/^12 cuotas de/).waitFor();
    await foto(e, 'armar-plan');
    await d.getByRole('button', { name: 'Confirmar plan' }).click();
    await e.waitForURL('**/antenas/planes/*');
    await foto(e, 'plan', { impreso: true });
    await e.pdf({ path: path.join(CAPTURAS, 'antenas-plan.pdf'), format: 'A4' });
    d = await abrir(e, 'Emitir boleta de la cuota 1', 'Emitir la boleta de la cuota 1');
    await d.getByRole('button', { name: 'Emitir boleta' }).click();
    await e.waitForURL('**/antenas/boletas/*');
    await e.getByText(/^Plan P-\d{4}\/\d{4}, cuota 1 de 12$/).first().waitFor();
    const cuota = (await e.getByTestId('numero').innerText()).trim();
    ok('arma un plan en cuotas y emite la boleta de la primera');

    // --- El municipio: conceptos de caja, cobro y configuración ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026', '/inicio');
    await admin.goto(`${WEB}/tesoreria/configuracion`);
    d = await abrir(admin, 'Agregar concepto', 'Nuevo concepto de cobro');
    await d.getByLabel('Nombre').fill('PRUEBA-E2E Antenas');
    await d.getByLabel('Antenas', { exact: true }).check();
    await confirmar(admin, d, 'Guardar', 'Se agregó el concepto');
    const menuAdmin = admin.getByRole('navigation', { name: 'Menú principal' });
    assert.equal(await menuAdmin.getByRole('link', { name: 'Antenas' }).count(), 0);
    await menuAdmin.getByRole('link', { name: 'Rentas' }).click();
    const secciones = admin.getByRole('navigation', { name: 'Secciones de Rentas' });
    await secciones.getByRole('link', { name: 'Antenas' }).click();
    await admin.getByRole('heading', { name: 'Antenas', exact: true }).waitFor();
    assert.equal(await secciones.locator('[aria-current=page]').innerText(), 'Antenas');
    assert.equal(await menuAdmin.locator('[aria-current=page]').innerText(), 'Rentas');
    await foto(admin, 'en-rentas');
    await admin.goto(`${WEB}/antenas/configuracion`);
    await admin.getByLabel(/^Armar planes de pago/).uncheck();
    await admin.getByRole('button', { name: 'Guardar' }).click();
    await admin.getByRole('status').filter({ hasText: 'Configuración guardada' }).waitFor();
    await foto(admin, 'config-accesos');
    assert.equal(sql('SELECT empresa_planes FROM antenas.configuracion'), 'f');
    for (const [clave, boton] of [
      ['cobro', 'Guardar'],
      ['planes', 'Guardar'],
      ['habilitacion', 'Agregar papel'],
      ['inspeccion', 'Agregar punto'],
    ]) {
      await admin.goto(`${WEB}/antenas/configuracion?ver=${clave}`);
      await admin.getByRole('button', { name: boton, exact: true }).waitFor();
      await foto(admin, `config-${clave}`);
    }
    await admin.goto(`${WEB}/antenas/configuracion?ver=habilitacion`);
    d = await abrir(admin, 'Agregar papel', 'Agregar papel');
    await d.getByLabel('Nombre').fill('PRUEBA-E2E Papel nuevo');
    await confirmar(admin, d, 'Guardar', 'Configuración guardada');
    await admin.getByText('PRUEBA-E2E Papel nuevo').first().waitFor();
    await admin.goto(`${WEB}/antenas/anual`);
    await admin.getByText(/1 ya cargadas/).waitFor();
    await foto(admin, 'anual');
    // Desde la lista se entra a completar lo que falta, y el importe aparece.
    const pendiente = admin.getByRole('row').filter({ hasText: 'Falta saber si está sobre terreno' }).first();
    const numeroFalta = (await pendiente.getByRole('link').innerText()).trim();
    await pendiente.getByRole('link').click();
    await admin.waitForURL(/\/antenas\/[0-9a-f-]{36}/);
    d = await abrir(admin, 'Corregir datos', /Corregir datos de la antena/);
    await d.getByLabel('Dónde está apoyada').selectOption('terreno');
    await confirmar(admin, d, 'Guardar', /./);
    await admin.goto(`${WEB}/antenas/anual`);
    await admin.getByRole('row').filter({ hasText: numeroFalta }).getByText('$ 2.850.000,00').waitFor();
    await foto(admin, 'anual-con-importe');
    // La empresa ya no arma planes.
    await e.getByRole('link', { name: 'Volver al contribuyente' }).click();
    await e.getByRole('link', { name: /^Cuenta/ }).click();
    await e.getByRole('button', { name: 'Emitir boleta' }).waitFor();
    assert.equal(await e.getByRole('button', { name: 'Armar plan de pago' }).count(), 0);
    ok('el municipio cambia qué puede hacer la empresa, los papeles y los plazos');

    // --- La caja cobra las boletas ---
    const teso = await nueva();
    await ingresar(teso, 'mesa.prueba', 'Prueba-Mesa-2026', '/inicio');
    await teso.goto(`${WEB}/tesoreria/caja`);
    await teso.getByRole('button', { name: /^Abrir/ }).first().click();
    d = teso.getByRole('dialog').filter({ visible: true });
    await d.locator('[name=fondo_inicial]').fill('0');
    await d.locator('button[type=submit]').click();
    await teso.getByRole('status').filter({ hasText: 'Se abrió la caja' }).waitFor();
    if (!(await teso.getByRole('button', { name: 'Nuevo cobro' }).count())) {
      await teso.goto(
        `${WEB}/tesoreria/caja/${sql("SELECT s.id FROM caja.sesion s JOIN caja.caja c ON c.id = s.caja_id WHERE c.nombre = 'PRUEBA-E2E Caja'")}`,
      );
    }
    for (const n of [numero, cuota]) {
      d = await abrir(teso, 'Nuevo cobro', 'Nuevo cobro');
      await d.getByLabel('Liquidación de aranceles sin lector: número').fill(n);
      await d.getByRole('button', { name: 'Agregar liquidación' }).click();
      await d.getByText(`Liquidación ${n} de PRUEBA-E2E Telefonía Ficticia SA`).waitFor();
      await confirmar(teso, d, 'Cobrar', 'Se registró el cobro con el recibo');
      await d.waitFor({ state: 'hidden' });
    }
    await e.getByRole('link', { name: /^Planes/ }).click();
    await e.getByText(/1 de 12/).first().waitFor();
    await foto(e, 'planes');
    ok('la caja cobra las dos boletas y la empresa ve la cuota pagada');

    // --- Celular ---
    const cel = await nueva({ ...devices['Pixel 7'] });
    await ingresar(cel, 'antenas.prueba', 'Prueba-Antenas-2026', '/antenas');
    await foto(cel, 'celular-lista');
    await cel.getByRole('link', { name: /PRB-9001/ }).click();
    await cel.getByRole('heading', { name: /^Antena \d+ · PRB-9001/ }).waitFor();
    await foto(cel, 'celular-ficha');
    await cel.goto(`${cel.url().split('?')[0]}?ver=cuenta`);
    await foto(cel, 'celular-pagos');
    assert.equal(await cel.getByRole('link', { name: 'Volver a Rentas' }).count(), 0);
    d = await (async () => {
      await cel.goto(`${cel.url().split('?')[0]}?ver=inspecciones`);
      return abrir(cel, 'Registrar inspección', 'Registrar inspección');
    })();
    await foto(cel, 'celular-inspeccionar');
    const celAdmin = await nueva({ ...devices['Pixel 7'] });
    await ingresar(celAdmin, 'admin.prueba', 'Prueba-Admin-2026', '/inicio');
    await celAdmin.goto(`${WEB}/antenas`);
    await celAdmin.getByRole('link', { name: 'Volver a Rentas' }).waitFor();
    await foto(celAdmin, 'celular-en-rentas');
    ok('desde el celular se ve completo y se puede inspeccionar');

    assert.deepEqual(largas, [], 'ninguna pantalla obliga a desplazarse de más');
    assert.deepEqual(erroresConsola.filter((t) => !/status of 403/.test(t)), [], 'sin errores en la consola');
    console.log(`\n${pasos} pasos bien.`);
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
