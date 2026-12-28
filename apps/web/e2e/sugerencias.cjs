/* Prueba de punta a punta: «Dame sugerencias» en una conciliación.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/sugerencias.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: un cheque que el libro tiene en tres pagos, un débito al que
 * le faltan $ 30.000 en el libro, un cobro con centavos de diferencia y otro cargado dos veces.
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
// El libro empieza el mes pasado; hay un depósito del anterior, que viene en el PDF.
const dia = (meses, d) => {
  const x = new Date(Date.UTC(Number(HOY.slice(0, 4)), Number(HOY.slice(5, 7)) - 1 + meses, d));
  return x.toISOString().slice(0, 10);
};
const ar = (iso) => iso.split('-').reverse().join('/');
const INICIO = dia(-1, 1);
const FIN = dia(0, 0);
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Sugerencias';
const EMPRESA = 'PRUEBA-E2E Empresa';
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
  sql(`DELETE FROM bancos.deposito_anterior WHERE cuenta_id IN (${cuentas})`);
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
  if (previo) sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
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
  previo = {
    tesoreria: sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1"),
  };
  const [c, n, u] = OF.tesoreria;
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      `VALUES ('${c}', '${n}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${c}', '${u}@rivadavia.test', 'PRUEBA-E2E ${u}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = '${c}' WHERE id = 1`);
  // El libro viene «del sistema anterior» (importado), como el de la cuenta 640.
  sql(
    'INSERT INTO bancos.canal (id, nombre, frases_credito, frases_comision, frases_libro, acredita, tasas_comision, ' +
      `orden, activo, actualizado_en, actualizado_por) VALUES (gen_random_uuid(), '${EMPRESA}', 'PRUEBA CR EMPRESA', ` +
      "'', 'PRUEBA LIBRO EMPRESA', 'bruto', '1,15; 2,15', 98, true, now(), 'PRUEBA-E2E')",
  );
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '999/1', 'Conciliación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const movs = [
    // Tres pagos que el banco debitó en un solo cheque, y dos cobros iguales con otro.
    [dia(-1, 12), 'PRUEBA OBRA', '61820000.00', 'egreso', '501'],
    [dia(-1, 12), 'PRUEBA PLAZA', '1016500.00', 'egreso', '502'],
    [dia(-1, 12), 'PRUEBA CLUB', '1016500.00', 'egreso', '503'],
    [dia(-1, 13), 'PRUEBA HABERES', '5000000.85', 'egreso', '504'],
    [dia(-1, 14), 'PRUEBA LIBRO EMPRESA', '1944461.20', 'ingreso', '505'],
    [dia(-1, 14), 'PRUEBA LIBRO EMPRESA', '1944461.20', 'ingreso', '506'],
    [dia(-1, 16), 'PRUEBA TASA', '12294987.12', 'ingreso', '507'],
    // Con tantos pagos cerca, «Conciliar automáticamente» no busca grupos.
    ...Array.from({ length: 26 }, (_, i) => [dia(-1, 12), `PRUEBA CHICO ${i}`, '0.03', 'egreso', `6${i}`]),
  ]
    .map(
      ([fecha, concepto, importe, sentido, comprobante]) =>
        `(gen_random_uuid(), '${cuenta}', '${fecha}', '${sentido}_anterior', '${sentido}', ${importe}, ` +
        `'${concepto}', '${comprobante}', 'importado', false, '', 'PRUEBA-E2E', now())`,
    )
    .join(', ');
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      `anulado, motivo_anulacion, creado_por, creado_en) VALUES ${movs}`,
  );
  idExtracto = sql(
    'INSERT INTO bancos.extracto (id, cuenta_id, desde, hasta, saldo_inicial, saldo_final, cerrado, creado_por, ' +
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${FIN}', 100, -56588063.68, false, ` +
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
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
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
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}`;
    await tes.goto(url);
    let d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;COMPROBANTE;IMPORTE',
        `${ar(dia(-1, 12))};PRUEBA CHEQUE PAGADO;11;-63853000,00`,
        `${ar(dia(-1, 13))};PRUEBA PAGO AUT;12;-5030000,85`,
        `${ar(dia(-1, 15))};PRUEBA CREDITO TASA;13;12294987,17`,
        `${ar(dia(-1, 20))};PRUEBA DEBITO CUOTA 001;14;-150,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 4 renglón(es) del extracto.');

    // --- El botón y qué falta ---
    await tes.getByRole('link', { name: 'Dame sugerencias' }).click();
    await tes.getByRole('heading', { name: /^Sugerencias para cerrar/ }).waitFor();
    await tes.getByText(/Conciliar 4 renglón\(es\) del banco/).waitFor();
    await tes.getByText(/Llegar a diferencia cero: hoy es/).waitFor();
    ok('«Dame sugerencias» dice qué falta para cerrar');

    // --- El grupo que suma justo ---
    const paso = (titulo) => tes.locator('details').filter({ has: tes.locator('summary', { hasText: titulo }) });
    const grupos = paso('Revisá los grupos que suman justo');
    await grupos.getByText(/63\.853\.000,00/).first().waitFor();
    assert.equal(await grupos.getByRole('button', { name: /^Conciliar este grupo/ }).count(), 1);
    await tes.screenshot({ path: path.join(CAPTURAS, 'sugerencias.png'), fullPage: true });
    ok('el primer paso está abierto y muestra el grupo con los dos lados');

    // --- Lo que hay que averiguar, y los repetidos ---
    const falta = paso('Buscá lo que falta en estos importes grandes');
    await falta.locator('summary').click();
    await falta.getByText(/En el libro faltan \$\s?30\.000,00: buscá un pago de ese importe/).waitFor();
    const iguales = paso('Revisá los cobros que están dos veces en el libro');
    await iguales.locator('summary').click();
    await iguales.getByRole('button', { name: /^Cargado dos veces/ }).waitFor();
    const comienzo = paso('Averiguá la diferencia con la que empezó el libro');
    await comienzo.locator('summary').click();
    await comienzo.getByText(/El libro empezó con \$\s?0,00 y el banco con \$\s?100,00/).waitFor();
    await falta.screenshot({ path: path.join(CAPTURAS, 'sugerencias-falta.png') });
    ok('dice qué importe buscar, qué cobro parece repetido y que el libro no empezó igual que el banco');

    // --- Conciliar desde ahí ---
    d = await abrir(tes, grupos.getByRole('button', { name: /^Conciliar este grupo/ }), 'Conciliar el grupo');
    await tes.screenshot({ path: path.join(CAPTURAS, 'sugerencias-confirmar.png') });
    await confirmar(tes, d, 'Conciliar', 'Se concilió el grupo.');
    await tes.getByText(/Conciliar 3 renglón\(es\) del banco/).waitFor();
    assert.equal(await grupos.count(), 0);
    assert.equal(sql(`SELECT count(*) FROM bancos.renglon WHERE extracto_id = '${idExtracto}' AND grupo_id IS NOT NULL`), '1');
    ok('se concilia el grupo y la lista se actualiza');

    const centavos = paso('Conciliá los que difieren en centavos');
    if ((await centavos.getAttribute('open')) === null) await centavos.locator('summary').click();
    d = await abrir(tes, centavos.getByRole('button', { name: /^Conciliar con ajuste/ }), 'Conciliar con ajuste');
    await confirmar(tes, d, 'Conciliar', 'Se concilió con un ajuste por la diferencia.');
    await tes.getByText(/Conciliar 2 renglón\(es\) del banco/).waitFor();
    ok('los que difieren en centavos se concilian con un ajuste');

    // --- Ver lo que queda, filtrado ---
    const resto = paso('Seguí con lo que queda del banco');
    if ((await resto.getAttribute('open')) === null) await resto.locator('summary').click();
    await resto.getByRole('link', { name: /^Ver PRUEBA DEBITO CUOTA/ }).click();
    await tes.getByRole('row', { name: /Comprobante 14/ }).waitFor();
    assert.equal(await tes.getByRole('row', { name: /Comprobante 12/ }).count(), 0);
    ok('«Ver» abre la conciliación con esos renglones');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${url}/sugerencias`);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `no se desborda en celular (sobra ${ancho}px)`);
    ok('vista en celular sin desbordes');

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
