/* Prueba de punta a punta de los aranceles de Rentas y su cobro en la caja, en un navegador real.
 *
 * Mismos requisitos y cuidados que rentas.cjs (servicios locales, datos ficticios PRUEBA-E2E, que se
 * borran al terminar; no corre si ya existen). Necesita E2E_DB_URL.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/rentas-aranceles.cjs
 *
 * Un administrador reparte los rubros entre oficinas y dice con qué concepto se cobra cada uno; una
 * oficina liquida lo suyo; Rentas liquida dos aranceles juntos; Tesorería los cobra una sola vez.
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
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function sql(sentencia) {
  return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
}

const OFICINAS = [
  ['PRBA', 'PRUEBA-E2E Rentas', 'contador.prueba'],
  ['PRBB', 'PRUEBA-E2E Obras', 'compras.prueba'],
  ['PRBT', 'PRUEBA-E2E Tesorería', 'mesa.prueba'],
];
const CODIGOS = OFICINAS.map(([c]) => `'${c}'`).join(', ');
const AYER = new Date(Date.now() - 27 * 3600 * 1000).toISOString().slice(0, 10); // en San Juan (UTC−3)
let previa = null;

function limpiar() {
  if (!previa) return; // no se llegó a crear nada
  const cajas = `SELECT id FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'`;
  const cobros = `SELECT id FROM caja.cobro WHERE caja_id IN (${cajas})`;
  const conceptos = `SELECT id FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'`;
  const liquidaciones = `SELECT id FROM rentas.liquidacion WHERE contribuyente LIKE 'PRUEBA-E2E%'`;
  sql(`DELETE FROM caja.liquidacion_cobrada WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro_linea WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro WHERE caja_id IN (${cajas})`);
  sql(`DELETE FROM caja.sesion WHERE caja_id IN (${cajas})`);
  sql(`DELETE FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql(`DELETE FROM caja.concepto_rubro WHERE concepto_id IN (${conceptos})`);
  sql(`DELETE FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql('UPDATE caja.numerador n SET ultimo = COALESCE((SELECT max(numero) FROM caja.cobro c WHERE c.anio = n.anio), 0)');
  sql(`DELETE FROM rentas.liquidacion_linea WHERE liquidacion_id IN (${liquidaciones})`);
  sql(`DELETE FROM rentas.liquidacion WHERE contribuyente LIKE 'PRUEBA-E2E%'`);
  sql(
    'UPDATE rentas.numerador n SET ultimo = COALESCE((SELECT max(numero) FROM rentas.liquidacion l WHERE l.anio = n.anio), 0)',
  );
  sql("DELETE FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql(`DELETE FROM rentas.rubro_oficina WHERE oficina_codigo IN (${CODIGOS})`);
  const [oficina, consulta, dias, tesoreria] = previa.split('|');
  sql(
    `UPDATE rentas.configuracion SET oficina_rentas = '${oficina}', oficinas_consulta = '${consulta}', dias_vencimiento = ${dias}`,
  );
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${tesoreria} WHERE id = 1`);
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      '(SELECT count(*) FROM caja.concepto_rubro) + (SELECT count(*) FROM rentas.rubro_oficina)',
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E o rubros asignados: esta prueba no corre.');
  previa = sql(
    "SELECT r.oficina_rentas || '|' || r.oficinas_consulta::text || '|' || r.dias_vencimiento || '|' || " +
      "coalesce(quote_literal(t.oficina_tesoreria), 'NULL') FROM rentas.configuracion r, tesoreria.configuracion t WHERE t.id = 1",
  );
  for (const [codigo, nombre, usuario] of OFICINAS) {
    sql(
      'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
        `VALUES ('${codigo}', '${nombre}', true, now(), 'PRUEBA-E2E')`,
    );
    sql(
      'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), '${codigo}', '${usuario}@rivadavia.test', 'PRUEBA-E2E ${usuario}', true, now(), 'PRUEBA-E2E')`,
    );
  }
  sql("UPDATE rentas.configuracion SET oficina_rentas = 'PRBA'");
  sql("UPDATE tesoreria.configuracion SET oficina_tesoreria = 'PRBT' WHERE id = 1");
  sql(
    'INSERT INTO caja.caja (id, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRUEBA-E2E Caja', true, now(), 'PRUEBA-E2E')",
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

/** Abre una ventana por el botón y la devuelve (reintenta si la página todavía no respondía). */
async function abrir(pagina, boton, titulo) {
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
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

/** Agrega un arancel y espera el total de la liquidación. */
async function agregar(pagina, { rubro, codigo, cantidades = [], total }) {
  if (rubro) await pagina.getByLabel('Rubro').selectOption(rubro);
  await pagina.getByLabel('Arancel', { exact: true }).selectOption(codigo);
  for (const [i, c] of cantidades.entries()) await pagina.locator('[name=cantidad]').nth(i).fill(c);
  await pagina.getByRole('button', { name: 'Agregar a la liquidación' }).click();
  await pagina.getByTestId('total').filter({ hasText: total }).waitFor();
}

async function emitir(pagina, nombre, documento, objeto) {
  await pagina.getByLabel('DNI o CUIT').fill(documento);
  if (objeto) {
    await pagina.getByLabel(objeto[0]).check();
    await pagina.getByLabel(objeto[1], { exact: true }).fill(objeto[2]);
  } else {
    await pagina.getByLabel(/^Ninguno de los dos/).check();
  }
  await pagina.getByLabel('Nombre y apellido o razón social').fill(nombre);
  await pagina.getByRole('button', { name: 'Emitir liquidación' }).click();
  await pagina.getByTestId('numero').waitFor();
  return (await pagina.getByTestId('numero').innerText()).trim();
}

/** Dónde está cada parte de la pantalla: quién paga y qué paga. */
async function partes(pagina) {
  const caja = (titulo) => pagina.getByRole('heading', { name: titulo }).boundingBox();
  return [await caja('1. Quién paga'), await caja('2. Qué paga')];
}

const foto = (pagina, nombre) =>
  pagina.screenshot({ path: path.join(CAPTURAS, `aranceles-${nombre}.png`), fullPage: true });

async function main() {
  preparar();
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
    // --- El administrador reparte los rubros y Tesorería sabe con qué concepto se cobran ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/rentas/configuracion`);
    let d = await abrir(admin, 'Modificar configuración', 'Configuración de Rentas');
    const rubro = d.locator('details').filter({ hasText: 'Servicios administrativos' });
    await rubro.locator('summary').click();
    await rubro.getByLabel('PRUEBA-E2E Obras (PRBB)').check();
    await d.getByLabel(/^Días para pagar/).fill('15');
    await foto(admin, 'configuracion');
    await confirmar(admin, d, 'Guardar', 'Se guardó la configuración');
    await admin.getByText('Servicios administrativos: PRUEBA-E2E Obras (PRBB)').waitFor();
    await admin.goto(`${WEB}/tesoreria/configuracion`);
    for (const [nombre, r] of [
      ['PRUEBA-E2E Gastos sellados', 'Servicios administrativos'],
      ['PRUEBA-E2E Publicidad', 'Publicidad y propaganda'],
    ]) {
      d = await abrir(admin, 'Agregar concepto', 'Nuevo concepto de cobro');
      await d.getByLabel('Nombre').fill(nombre);
      await d.getByLabel(r).check();
      if (nombre.endsWith('Publicidad')) await foto(admin, 'concepto');
      await confirmar(admin, d, 'Guardar', 'Se agregó el concepto');
      await admin.getByText(`Aranceles: ${r}`).waitFor();
    }
    ok('el administrador asigna un rubro a una oficina y el concepto con el que se cobra cada uno');

    // --- Antes de que rija la ordenanza no se liquida ---
    const rentas = await nueva();
    await ingresar(rentas, 'contador.prueba', 'Prueba-Contador-2026');
    if (sql("SELECT count(*) FROM rentas.norma WHERE vigente_desde <= (now() AT TIME ZONE 'America/Argentina/San_Juan')::date") === '0') {
      await rentas.goto(`${WEB}/rentas/liquidaciones/nueva`);
      await rentas.getByText(/Hasta ese día no se puede liquidar/).waitFor();
      await rentas.getByLabel('DNI o CUIT').fill('20-00000000-1');
      await rentas.getByLabel('DNI o CUIT').press('Enter');
      await rentas.getByText('No hay pagos registrados en la caja de 1908 con ese DNI o CUIT.').waitFor();
      ok('antes de la vigencia avisa desde cuándo se puede liquidar');
    }
    const norma = sql(
      'INSERT INTO rentas.norma (id, nombre, numero, vigente_desde, confirmada, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), 'PRUEBA-E2E Ordenanza', '', '${AYER}', false, now(), 'PRUEBA-E2E') RETURNING id`,
    ).split('\n')[0];
    sql(
      'INSERT INTO rentas.valor (norma_id, concepto_codigo, valor, articulo) ' +
        `SELECT '${norma}', concepto_codigo, valor, articulo FROM rentas.valor v ` +
        "JOIN rentas.norma n ON n.id = v.norma_id WHERE n.nombre = 'OTA 2027'",
    );

    // --- Rentas liquida dos aranceles juntos ---
    await rentas.goto(`${WEB}/rentas/liquidaciones`);
    await rentas.getByText('Todavía no hay liquidaciones.').waitFor();
    await rentas.getByRole('link', { name: 'Nueva liquidación' }).click();
    assert.equal(await rentas.getByText(/confirmada|orientativo/i).count(), 0, 'sin avisos sobre la norma');
    const [quien, que] = await partes(rentas);
    assert.ok(quien.x + quien.width < que.x && Math.abs(quien.y - que.y) < 5, 'quién paga va a la izquierda');
    await agregar(rentas, {
      rubro: 'Publicidad y propaganda',
      codigo: 'publicidad:avisos',
      cantidades: ['2,3', '2', '1'],
      total: '$ 57.000,00',
    });
    await agregar(rentas, { rubro: 'Servicios administrativos', codigo: 'admin:sellado', total: '$ 58.900,00' });
    await agregar(rentas, { rubro: 'Servicios administrativos', codigo: 'admin:sellado', total: '$ 60.800,00' });
    await rentas.getByRole('button', { name: 'Quitar Sellado general de actuación' }).last().click();
    await rentas.getByTestId('total').filter({ hasText: '$ 58.900,00' }).waitFor();
    await rentas.getByLabel(/^Referencia/).fill('Expediente ficticio 123');
    await rentas.getByLabel('Nombre y apellido o razón social').fill('PRUEBA-E2E Vecino Ficticio');
    await rentas.getByLabel('Un inmueble').check();
    await rentas.getByLabel('Nomenclatura catastral').fill('123');
    await rentas.getByLabel('DNI o CUIT').fill('20-00000000-1');
    await rentas.getByRole('button', { name: 'Emitir liquidación' }).click();
    await rentas.getByRole('alert').filter({ hasText: 'lleva 12 o 15 números' }).waitFor();
    await rentas.getByLabel('Nomenclatura catastral').fill('012345678900');
    await foto(rentas, 'nueva');
    await rentas.getByLabel('DNI o CUIT').fill('123');
    await rentas.getByRole('button', { name: 'Emitir liquidación' }).click();
    await rentas.getByRole('alert').filter({ hasText: 'con 7 a 11 números' }).first().waitFor();
    const numero = await emitir(rentas, 'PRUEBA-E2E Vecino Ficticio', '20-00000000-1', [
      'Un inmueble',
      'Nomenclatura catastral',
      '012345678900',
    ]);
    await rentas.getByText('012345678900').waitFor();
    const barras = (await rentas.getByTestId('codigo-barras').locator('figcaption').innerText()).replace(/\s/g, '');
    assert.match(barras, /^1908\d{12}$/);
    await rentas.getByTestId('codigo-barras').screenshot({ path: path.join(CAPTURAS, 'aranceles-barras.png') });
    fs.writeFileSync(path.join(CAPTURAS, 'aranceles-barras.txt'), barras);
    await rentas.pdf({ path: path.join(CAPTURAS, 'aranceles-impreso.pdf'), format: 'A4' });
    assert.match(numero, /^A-\d{6}\/\d{4}$/);
    await rentas.getByText(/2,3 se cuenta como 3/).waitFor();
    await foto(rentas, 'liquidacion');
    ok('Rentas liquida dos aranceles a nombre de una persona, con número y vencimiento');

    // --- Otra oficina, desde el celular: solo sus aranceles ---
    const obras = await nueva({ ...devices['Pixel 7'] });
    await ingresar(obras, 'compras.prueba', 'Prueba-Compras-2026');
    await obras.goto(`${WEB}/rentas/liquidaciones/nueva`);
    assert.deepEqual(await obras.getByLabel('Rubro').locator('option').allInnerTexts(), ['Servicios administrativos']);
    await agregar(obras, { codigo: 'admin:certificacion', total: '$ 5.700,00' });
    for (const ruta of ['/rentas/liquidaciones/nueva', '/rentas/liquidaciones']) {
      if (!obras.url().endsWith(ruta)) await obras.goto(`${WEB}${ruta}`);
      const ancho = await obras.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 0, `en el celular ${ruta} no se desplaza a lo ancho`);
    }
    await obras.goto(`${WEB}/rentas/liquidaciones/nueva`);
    await agregar(obras, { codigo: 'admin:certificacion', total: '$ 5.700,00' });
    const [quienCel, queCel] = await partes(obras);
    assert.ok(quienCel.y < queCel.y, 'en el celular, primero quién paga');
    await foto(obras, 'celular');
    await emitir(obras, 'PRUEBA-E2E Otro Vecino', '20000000', ['Un comercio', 'N.º de comercio', '4521']);
    d = await abrir(obras, 'Anular', /^Anular la liquidación/);
    await d.getByLabel('Motivo').fill('PRUEBA-E2E error de carga');
    await confirmar(obras, d, 'Anular liquidación', 'Se anuló la liquidación');
    await obras.getByText('ANULADA. PRUEBA-E2E error de carga').waitFor();
    ok('otra oficina liquida solo su rubro desde el celular, y anula lo suyo');

    // --- Tesorería la cobra por el número ---
    const teso = await nueva();
    await ingresar(teso, 'mesa.prueba', 'Prueba-Mesa-2026');
    await teso.goto(`${WEB}/tesoreria/caja`);
    d = await abrir(teso, 'Abrir caja PRUEBA-E2E Caja', /Abrir/).catch(async () => {
      const b = teso.getByRole('button', { name: /^Abrir/ }).first();
      await b.click();
      const x = teso.getByRole('dialog').filter({ visible: true });
      await x.waitFor();
      return x;
    });
    await d.locator('[name=fondo_inicial]').fill('0');
    await d.locator('button[type=submit]').click();
    await teso.getByRole('status').filter({ hasText: 'Se abrió la caja' }).waitFor();
    if (!(await teso.getByRole('button', { name: 'Nuevo cobro' }).count())) {
      await teso.goto(`${WEB}/tesoreria/caja/${sql("SELECT s.id FROM caja.sesion s JOIN caja.caja c ON c.id = s.caja_id WHERE c.nombre = 'PRUEBA-E2E Caja'")}`);
    }
    d = await abrir(teso, 'Nuevo cobro', 'Nuevo cobro');
    const campo = d.getByLabel('Liquidación de aranceles sin lector: número');
    await campo.fill('999999/2020');
    await campo.press('Enter');
    await d.getByText(/No hay ninguna liquidación A-999999\/2020/).waitFor();
    // El lector escribe los números en el primer campo, uno tras otro, y termina con Enter.
    const lector = d.getByLabel(/^Código de barras/);
    await lector.pressSequentially(barras);
    await lector.press('Enter');
    await d.getByText(`Liquidación ${numero} de PRUEBA-E2E Vecino Ficticio: $ 58.900,00.`).waitFor();
    assert.equal(await d.getByLabel('Quién paga').inputValue(), 'PRUEBA-E2E Vecino Ficticio');
    assert.equal(await d.getByLabel('DNI o CUIT').inputValue(), '20000000001');
    await d.getByText('Total: $ 58.900,00').waitFor();
    await d.getByText('Nomenclatura catastral 012345678900').waitFor();
    await foto(teso, 'cobro');
    await d.getByRole('button', { name: `Quitar liquidación ${numero}` }).click();
    assert.equal(await d.getByLabel('Concepto 1').count(), 1, 'al quitarla vuelve el renglón para cargar a mano');
    await campo.fill(numero);
    await d.getByRole('button', { name: 'Agregar liquidación' }).click();
    await d.getByText('Total: $ 58.900,00').waitFor();
    await confirmar(teso, d, 'Cobrar', 'Se registró el cobro con el recibo');
    d = await abrir(teso, 'Nuevo cobro', 'Nuevo cobro');
    await d.getByLabel('Liquidación de aranceles sin lector: número').fill(numero);
    await d.getByRole('button', { name: 'Agregar liquidación' }).click();
    await d.getByText(/ya se cobró en la caja/).waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    const cobro = sql("SELECT c.id FROM caja.cobro c JOIN caja.caja k ON k.id = c.caja_id WHERE k.nombre = 'PRUEBA-E2E Caja'");
    await teso.goto(`${WEB}/tesoreria/caja/recibos/${cobro}`);
    await teso.getByText(`Liquidación ${numero} · Publicidad y propaganda · Nomenclatura catastral 012345678900`).waitFor();
    await foto(teso, 'recibo');
    ok('Tesorería la cobra con el lector o por su número, una sola vez, y sale en el recibo por concepto');

    await rentas.goto(`${WEB}/rentas/liquidaciones?q=${encodeURIComponent(numero)}`);
    await rentas.getByRole('cell', { name: /Cobrada/ }).waitFor();
    await rentas.goto(`${WEB}/rentas/liquidaciones`);
    await rentas.getByRole('cell', { name: /Anulada/ }).waitFor();
    await foto(rentas, 'lista');
    await rentas.getByRole('link', { name: numero }).click();
    await rentas.getByText(/PAGADA con el recibo de caja/).waitFor();
    assert.equal(await rentas.getByRole('button', { name: 'Anular' }).count(), 0);
    ok('Rentas ve que está cobrada, con el recibo, y ya no la puede anular');

    // --- La próxima vez, con el DNI ya aparece el nombre y lo que pagó ---
    await rentas.goto(`${WEB}/rentas/liquidaciones/nueva`);
    const doc = rentas.getByLabel('DNI o CUIT');
    await doc.fill('00000000');
    await rentas.getByRole('button', { name: 'Buscar' }).click();
    const historial = rentas.getByRole('region', { name: 'Lo que ya pagó' });
    await historial.getByText(/Recibo \d+/).waitFor();
    await historial.getByText('PRUEBA-E2E Publicidad').waitFor();
    await historial.getByText(/el sistema actual de Rentas/).waitFor();
    const nombre = rentas.getByLabel('Nombre y apellido o razón social');
    assert.equal(await nombre.inputValue(), 'PRUEBA-E2E Vecino Ficticio');
    await rentas.getByLabel('Un inmueble').check();
    await rentas.getByLabel('Nomenclatura catastral').fill('012345678900');
    await agregar(rentas, { rubro: 'Servicios administrativos', codigo: 'admin:sellado', total: '$ 1.900,00' });
    await foto(rentas, 'historial');
    // Con otro documento se va lo de la persona anterior; un nombre escrito a mano no se pisa.
    await doc.fill('9999999');
    await historial.waitFor({ state: 'detached' });
    await doc.press('Enter');
    await rentas.getByText(/No hay pagos registrados/).waitFor();
    assert.equal(await nombre.inputValue(), '');
    await nombre.fill('PRUEBA-E2E Escrito a mano');
    await doc.fill('20-00000000-1');
    await doc.press('Enter');
    await historial.getByText(/Recibo \d+/).waitFor();
    assert.equal(await nombre.inputValue(), 'PRUEBA-E2E Escrito a mano');
    // La otra oficina ve solo sus aranceles.
    await obras.goto(`${WEB}/rentas/liquidaciones/nueva`);
    await obras.getByLabel('DNI o CUIT').fill('00000000');
    await obras.getByRole('button', { name: 'Buscar' }).click();
    const deObras = obras.getByRole('region', { name: 'Lo que ya pagó' });
    await deObras.getByText('Sellado general de actuación').waitFor();
    assert.equal(await deObras.getByText('57.000,00').count(), 0);
    await deObras.getByText(/solo los aranceles que liquida tu oficina/).waitFor();
    const sobra = await obras.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(sobra <= 0, 'en el celular el historial no se desplaza a lo ancho');
    await foto(obras, 'historial-celular');
    ok('al escribir el DNI aparecen el nombre y lo que ya pagó; cada oficina ve lo suyo');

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
  process.exit(1);
});
