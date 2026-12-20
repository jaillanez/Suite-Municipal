/* Prueba de punta a punta de la recaudación por canal, en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/recaudacion.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficinas de Tesorería (hacienda.prueba) y Contaduría
 * (contador.prueba), una cuenta de banco inventada con su libro y una conciliación abierta.
 * Tesorería agrega un canal que acredita el neto, pega un extracto con conceptos como los del
 * Banco San Juan (botón de pago con su comisión e IVA, y el canal nuevo), registra la recaudación
 * de una vez, carga el bruto de la liquidación y revisa el listado de comisiones del mes y su
 * descarga. Contaduría consulta el listado. Se revisan la base, la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra y deja la
 * configuración como estaba. Nunca apuntar a producción.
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

const HOY = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(new Date());
const INICIO = `${HOY.slice(0, 7)}-01`;
const HOY_AR = `${HOY.slice(8, 10)}/${HOY.slice(5, 7)}/${HOY.slice(0, 4)}`;
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Recaudación';
const CANAL = 'PRUEBA-E2E Canal neto';
const PLUS = 'Plus Pago (botón de pago)';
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

let previo = null;

function limpiar() {
  const cuentas = "SELECT id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'";
  const extractos = `SELECT id FROM bancos.extracto WHERE cuenta_id IN (${cuentas})`;
  sql(`DELETE FROM bancos.renglon WHERE extracto_id IN (${extractos})`);
  sql(`UPDATE bancos.movimiento SET grupo_id = NULL WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.grupo WHERE extracto_id IN (${extractos})`);
  sql(`DELETE FROM bancos.extracto_pendiente WHERE extracto_id IN (${extractos})`);
  sql(`DELETE FROM bancos.extracto WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.movimiento WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.libro WHERE cuenta_id IN (${cuentas})`);
  sql(
    "DELETE FROM bancos.vinculo_contable WHERE clave IN (SELECT 'canal:' || id FROM bancos.canal " +
      "WHERE nombre LIKE 'PRUEBA-E2E%' UNION SELECT 'comision:' || id FROM bancos.canal WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  sql("DELETE FROM bancos.canal WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
  if (previo) {
    sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
    sql(`UPDATE gasto.configuracion SET oficina_contaduria = ${previo.contaduria} WHERE id = 1`);
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

let idExtracto = '';

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM bancos.canal WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre.');
  // Las comisiones del mes se comparan con totales exactos: el mes no tiene que traer otras.
  const otras = sql(
    `SELECT count(*) FROM bancos.movimiento WHERE canal_id IS NOT NULL AND fecha >= '${INICIO}' AND NOT anulado`,
  );
  if (otras !== '0') throw new Error('Ya hay recaudación por canal en este mes: correr en una base de desarrollo vacía.');
  previo = {
    tesoreria: sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1"),
    contaduria: sql("SELECT coalesce(quote_literal(oficina_contaduria), 'NULL') FROM gasto.configuracion WHERE id = 1"),
  };
  const oficinas = Object.values(OF)
    .map(([c, n]) => `('${c}', '${n}', true, now(), 'PRUEBA-E2E')`)
    .join(', ');
  sql(`INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) VALUES ${oficinas}`);
  const integrantes = Object.values(OF)
    .map(([c, , u]) => `(gen_random_uuid(), '${c}', '${u}@rivadavia.test', 'PRUEBA-E2E ${u}', true, now(), 'PRUEBA-E2E')`)
    .join(', ');
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      `VALUES ${integrantes}`,
  );
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = '${OF.tesoreria[0]}' WHERE id = 1`);
  sql(`UPDATE gasto.configuracion SET oficina_contaduria = '${OF.conta[0]}' WHERE id = 1`);
  // Cuenta, libro y conciliación abierta (el alta por pantalla ya la recorre bancos-caja.cjs).
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640001/1', 'Recaudación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  idExtracto = sql(
    'INSERT INTO bancos.extracto (id, cuenta_id, desde, hasta, saldo_inicial, saldo_final, cerrado, creado_por, ' +
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 1537.90, false, ` +
      "'PRUEBA-E2E', now()) RETURNING id",
  ).split('\n')[0];
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

async function abrir(pagina, boton, titulo) {
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = typeof boton === 'string' ? pagina.getByRole('button', { name: boton, exact: true }) : boton;
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await b.click();
  }
  return dialogo;
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', ...opciones });
    // Los días de la conciliación, abiertos («Expandir todo»).
    await ctx.addInitScript(() => localStorage.setItem('conciliacion-expandir-todo', '1'));
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const tes = await nueva();
    await ingresar(tes, OF.tesoreria[2], OF.tesoreria[3]);

    // --- Configuración: los canales de fábrica y uno nuevo que acredita el neto ---
    await tes.goto(`${WEB}/tesoreria/configuracion`);
    const seccion = tes.getByRole('region', { name: 'Canales de recaudación' });
    await seccion.getByRole('cell', { name: PLUS, exact: true }).waitFor();
    await seccion.getByRole('cell', { name: 'PAGO PAS RED LINK', exact: true }).waitFor();
    let d = await abrir(tes, 'Agregar canal', 'Nuevo canal de recaudación');
    await d.getByLabel('Nombre').fill(CANAL);
    await d.getByLabel('Cómo figura el cobro en el extracto').fill('PRUEBA LIQ NETO');
    await d.getByLabel('Qué acredita el banco').selectOption('neto');
    await confirmar(tes, d, 'Guardar', 'Se guardó el canal de recaudación.');
    await seccion.getByRole('cell', { name: CANAL, exact: true }).waitFor();
    assert.equal(sql(`SELECT acredita FROM bancos.canal WHERE nombre = '${CANAL}'`), 'neto');
    await tes.screenshot({ path: path.join(CAPTURAS, 'recaudacion-canales.png'), fullPage: true });
    ok('Tesorería ve los canales de fábrica y agrega uno que acredita el neto');

    // --- Conciliación: pegar el extracto y ver los canales reconocidos ---
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}?estado=todos`;
    await tes.goto(url);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;IMPORTE;SALDO',
        `${HOY_AR};CR BOTON PAGO DE ASJ A EN;1.000,00;1.000,00`,
        `${HOY_AR};DB COMICION BOTON DE PAGO;-10,00;990,00`,
        `${HOY_AR};I.V.A.;-2,10;987,90`,
        `${HOY_AR};CR PRUEBA LIQ NETO;500,00;1.487,90`,
        `${HOY_AR};INTERESES;50,00;1.537,90`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 5 renglón(es) del extracto.');
    await tes.getByText(`Cobro: ${PLUS}`).waitFor();
    assert.equal(await tes.getByText(`Comisión: ${PLUS}`).count(), 2, 'la comisión y su IVA');
    await tes.getByText(`Cobro: ${CANAL}`).waitFor();
    ok('la conciliación reconoce el canal de cada renglón (la comisión y su IVA van con Plus Pago)');

    // «Conciliar automáticamente» registra solo las comisiones (como con el libro del sistema anterior): los cobros quedan sueltos.
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', 'entre ellos, 2 comisión(es) e IVA registradas en el libro');
    assert.equal(
      sql(
        "SELECT string_agg(tipo, ',') FROM bancos.movimiento m JOIN tesoreria.cuenta c " +
          `ON c.id = m.cuenta_id WHERE c.banco = '${BANCO}' AND m.grupo_id IS NOT NULL`,
      ),
      'comision_recaudacion,comision_recaudacion',
    );
    ok('«Conciliar automáticamente» carga solo la comisión y su IVA, sin tocar los cobros');

    d = await abrir(tes, 'Registrar recaudación (2)', 'Registrar la recaudación del extracto');
    await confirmar(tes, d, 'Registrar', 'Se registraron 2 cobro(s) y 0 comisión(es) en el libro, ya conciliados.');
    assert.equal(
      sql(
        "SELECT string_agg(tipo || ':' || importe, ',' ORDER BY importe) FROM bancos.movimiento m JOIN tesoreria.cuenta c " +
          `ON c.id = m.cuenta_id WHERE c.banco = '${BANCO}' AND m.grupo_id IS NOT NULL`,
      ),
      'comision_recaudacion:2.10,comision_recaudacion:10.00,recaudacion:500.00,recaudacion:1000.00',
    );
    await tes.getByText('· falta el bruto de la liquidación').waitFor();
    await tes.getByRole('link', { name: 'Asientos propuestos' }).click();
    await tes.getByText(/Falta el bruto de la liquidación de PRUEBA-E2E Canal neto/).waitFor();
    await tes.getByRole('link', { name: /^Está en el banco y no en el libro/ }).click();
    await tes.getByRole('link', { name: /^Está en el banco y no en el libro/ }).and(tes.locator('[aria-current="page"]')).waitFor();
    ok('registra de una vez la recaudación y sus comisiones, conciliadas; avisa que falta el bruto');

    d = await abrir(tes, tes.getByRole('button', { name: /^Cargar bruto.*PRUEBA LIQ NETO/ }), 'Bruto de la liquidación');
    await d.getByLabel('Bruto').fill('520');
    await confirmar(tes, d, 'Guardar', 'Se guardó el bruto de la liquidación.');
    await tes.getByText(/bruto \$\s?520,00, comisión \$\s?20,00/).waitFor();
    assert.equal(await tes.getByText(/Falta el bruto de la liquidación de/).count(), 0);
    await tes.screenshot({ path: path.join(CAPTURAS, 'recaudacion-conciliacion.png'), fullPage: true });
    ok('carga el bruto: la comisión descontada queda a la vista y el asiento ya no lo pide');

    // --- Comisiones del mes ---
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Comisiones' }).click();
    await tes.getByRole('heading', { name: /Comisiones de recaudación de/ }).waitFor();
    await tes.getByRole('heading', { name: new RegExp(`${PLUS.replace(/[()]/g, '\\$&')}\\s*\\$\\s?12,10`) }).waitFor();
    await tes.getByRole('heading', { name: new RegExp(`${CANAL}\\s*\\$\\s?20,00`) }).waitFor();
    await tes.getByText(/Total del mes\s*\$\s?32,10/).waitFor();
    const csv = await tes.request.get(`${WEB}/tesoreria/comisiones/csv?anio=${HOY.slice(0, 4)}&mes=${Number(HOY.slice(5, 7))}`);
    assert.equal(csv.status(), 200);
    const texto = await csv.text();
    assert.ok(texto.includes('Total del mes;;;;;;32,10'), 'el CSV trae el total del mes');
    assert.ok(texto.includes(`${CANAL};${HOY_AR}`), 'el CSV trae el detalle por canal');
    await tes.screenshot({ path: path.join(CAPTURAS, 'recaudacion-comisiones.png'), fullPage: true });
    ok('el listado de comisiones del mes suma lo debitado y lo descontado, y se descarga para Excel');

    // --- Contaduría consulta ---
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);
    await conta.goto(`${WEB}/tesoreria/comisiones`);
    await conta.getByText(/Total del mes\s*\$\s?32,10/).waitFor();
    await conta.goto(url);
    await conta.getByText(`Cobro: ${CANAL}`).waitFor();
    assert.equal(await conta.getByRole('button', { name: /^(Corregir|Cargar) bruto/ }).count(), 0, 'Contaduría no opera');
    ok('Contaduría consulta las comisiones y la conciliación sin poder operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    for (const [direccion, nombre] of [
      [`${WEB}/tesoreria/comisiones`, 'comisiones'],
      [url, 'conciliacion'],
    ]) {
      await m.goto(direccion);
      await m.waitForLoadState('networkidle');
      const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 1, `${nombre}: la página no se desborda en celular (sobra ${ancho}px)`);
      await m.screenshot({ path: path.join(CAPTURAS, `recaudacion-${nombre}-celular.png`), fullPage: true });
    }
    ok('vista en celular sin desbordes (comisiones y conciliación)');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('sin errores en la consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos verificados. Se borraron los datos de prueba y se restauró la configuración.`);
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano los datos PRUEBA-E2E y revisar la configuración.');
  }
  process.exit(1);
});
