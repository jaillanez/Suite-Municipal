/* Prueba de punta a punta: la comisión que descuenta cada empresa de cobro.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/comision-empresa.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficina de Tesorería (hacienda.prueba), una cuenta de banco
 * inventada con su libro «del sistema anterior» y dos empresas que descuentan: una con porcentaje
 * (se carga por pantalla) y otra sin. Tesorería corrige lo marcado con la ayuda del porcentaje,
 * registra las dos comisiones, deshace una, la vuelve a conciliar con el automático y mira el
 * total del mes por empresa. Se revisan la base, la vista en celular y la consola.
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
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Comisiones';
const EMPRESA = 'PRUEBA-E2E Empresa';
const TARJETA = 'PRUEBA-E2E Tarjeta';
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
    'INSERT INTO bancos.canal (id, nombre, frases_credito, frases_comision, frases_libro, acredita, orden, activo, ' +
      `actualizado_en, actualizado_por) VALUES (gen_random_uuid(), '${EMPRESA}', 'PRUEBA CR EMPRESA', '', ` +
      `'PRUEBA LIBRO EMPRESA', 'neto', 98, true, now(), 'PRUEBA-E2E'), (gen_random_uuid(), '${TARJETA}', ` +
      "'PRUEBA CR TARJETA', '', '', 'neto', 99, true, now(), 'PRUEBA-E2E')",
  );
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640003/1', 'Conciliación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const movs = [
    ['PRUEBA LIBRO EMPRESA lunes', '10000.00', 'ingreso'],
    ['PRUEBA LIBRO EMPRESA domingo', '6000.00', 'ingreso'],
    ['PRUEBA COBROS VARIOS', '1000.00', 'ingreso'],
    ['Comisiones Bancarias · PRUEBA TESORERIA', '774.40', 'egreso'],
  ]
    .map(
      ([concepto, importe, sentido]) =>
        `(gen_random_uuid(), '${cuenta}', '${HOY}', '${sentido}_anterior', '${sentido}', ${importe}, ` +
        `'${concepto}', '', 'importado', false, '', 'PRUEBA-E2E', now())`,
    )
    .join(', ');
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      `anulado, motivo_anulacion, creado_por, creado_en) VALUES ${movs}`,
  );
  idExtracto = sql(
    'INSERT INTO bancos.extracto (id, cuenta_id, desde, hasta, saldo_inicial, saldo_final, cerrado, creado_por, ' +
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 10500.00, false, ` +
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

    // --- Configuración: el porcentaje de la empresa ---
    await tes.goto(`${WEB}/tesoreria/configuracion`);
    const seccion = tes.getByRole('region', { name: 'Canales de recaudación' });
    for (const n of ['Red Link', 'Rapipago', 'Pago Fácil', 'Tarjeta Mastercard', 'Tarjeta Naranja', 'Tarjeta Cabal', 'Tarjeta Data']) {
      await seccion.getByRole('cell', { name: n, exact: true }).waitFor();
    }
    await seccion.getByRole('row', { name: /^Red Link/ }).getByText('Descuenta 4,84 %').waitFor();
    await seccion.getByRole('row', { name: /^Tarjeta Naranja/ }).getByText('Sin porcentaje').waitFor();
    let d = await abrir(tes, seccion.getByRole('button', { name: `Editar el canal ${EMPRESA}` }), `Canal: ${EMPRESA}`);
    await d.getByLabel(/Porcentaje que descuenta/).fill('4,84');
    await confirmar(tes, d, 'Guardar', 'Se guardó el canal de recaudación.');
    assert.equal(sql(`SELECT porcentaje FROM bancos.canal WHERE nombre = '${EMPRESA}'`), '4.8400');
    await seccion.getByRole('row', { name: new RegExp(`^${EMPRESA}`) }).getByText('Descuenta 4,84 %').waitFor();
    await seccion.screenshot({ path: path.join(CAPTURAS, 'comision-empresas.png') });
    ok('Configuración muestra todas las empresas y guarda el porcentaje');

    // --- Conciliación ---
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}?estado=todos`;
    await tes.goto(url);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;IMPORTE;SALDO',
        `${HOY_AR};PRUEBA CR EMPRESA;9.516,00;9.516,00`,
        `${HOY_AR};PRUEBA CR TARJETA;984,00;10.500,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 2 renglón(es) del extracto.');

    // Arranca con el cobro que corresponde; si se marca todo lo del día, avisa y ofrece volver.
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${EMPRESA} del ${HOY_AR}` }), `${EMPRESA}: ${HOY_AR}`);
    const casilla = tes.getByRole('dialog').getByRole('checkbox', { name: /como comisión de/ });
    await d.getByText(/Encontré un cobro que, menos la comisión de la empresa, da justo/).waitFor();
    assert.equal(await casilla.isChecked(), true, 'arranca con la propuesta y su comisión');
    await d.getByRole('button', { name: 'Marcar todo lo del día' }).click();
    assert.equal(await casilla.isChecked(), false, 'si no coincide con el porcentaje no se marca sola');
    await d.getByText(/con el 4,84 % la comisión sería \$\s?774,40/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'comision-no-coincide.png') });
    await d.getByRole('button', { name: 'Marcar solo ese cobro' }).click();
    await d.getByText(/Diferencia \(libro − banco\): \$\s?484,00: es la comisión de PRUEBA-E2E Empresa \(4,84 %\)/).waitFor();
    assert.equal(await casilla.isChecked(), true, 'si coincide se marca sola');
    await casilla.scrollIntoViewIfNeeded();
    await tes.screenshot({ path: path.join(CAPTURAS, 'comision-coincide.png') });
    await confirmar(tes, d, 'Conciliar los marcados', /Se registró la comisión de \$\s?484,00/);
    await tes.getByText(/Comisión de PRUEBA-E2E Empresa: \$\s?484,00/).waitFor();
    ok('avisa si la diferencia no es la comisión, ofrece el cobro que corresponde y la registra');

    // La tarjeta no tiene porcentaje y el libro no la nombra: se elige y se marca a mano.
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${TARJETA} del ${HOY_AR}` }), `${TARJETA}: ${HOY_AR}`);
    await d.getByLabel(/Ver también los cobros del libro que no dicen/).check();
    await d.getByRole('checkbox', { name: /PRUEBA CR TARJETA/ }).check();
    await d.getByRole('checkbox', { name: /PRUEBA COBROS VARIOS/ }).check();
    assert.equal(await casilla.isChecked(), false, 'sin porcentaje no se da por hecho');
    await d.getByText(/no tiene un porcentaje cargado/).waitFor();
    await casilla.check();
    await confirmar(tes, d, 'Conciliar los marcados', /Se registró la comisión de \$\s?16,00/);
    ok('sin porcentaje, la comisión la marca la persona, con un cobro que el libro no le atribuye a nadie');

    // Deshacer y conciliar con el automático.
    const fila = tes.getByRole('row', { name: /PRUEBA CR EMPRESA/ });
    d = await abrir(tes, fila.getByRole('button', { name: /^Desconciliar/ }), 'Desconciliar renglón');
    await confirmar(tes, d, 'Desconciliar', 'Se desconcilió el renglón.');
    await tes.getByRole('button', { name: `Ver el día ${EMPRESA} del ${HOY_AR}` }).waitFor();
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', '1 cobro(s) de empresas que descuentan, con su comisión registrada');
    assert.equal(
      sql(
        "SELECT string_agg(diferencia::text, ',' ORDER BY diferencia) FROM bancos.grupo " +
          `WHERE es_comision AND extracto_id = '${idExtracto}'`,
      ),
      '16.00,484.00',
    );
    assert.equal(
      sql(`SELECT count(*) FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id WHERE c.banco = '${BANCO}'`),
      '4',
      'no se agrega ningún movimiento al libro',
    );
    ok('el automático la concilia igual y no agrega movimientos al libro');

    // --- El total del mes ---
    await tes.goto(`${WEB}/tesoreria/comisiones?mes=${HOY.slice(0, 7)}`);
    await tes.getByRole('heading', { name: new RegExp(`^${EMPRESA}\\s*\\$\\s?484,00`) }).waitFor();
    await tes.getByRole('heading', { name: new RegExp(`^${TARJETA}\\s*\\$\\s?16,00`) }).waitFor();
    const control = tes.getByRole('region', { name: 'Control con el libro del sistema anterior' });
    await control.getByRole('row', { name: new RegExp(`^${EMPRESA}.*774,40 \\(4,84 %\\).*484,00.*774,40`) }).waitFor();
    await control.getByText(/coincide con PRUEBA-E2E Empresa/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'comisiones-del-mes.png'), fullPage: true });
    ok('Comisiones suma por empresa y la compara con lo que cargó el sistema anterior');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    for (const pagina of [url, `${WEB}/tesoreria/comisiones?mes=${HOY.slice(0, 7)}`]) {
      await m.goto(pagina);
      await m.waitForLoadState('networkidle');
      const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 1, `no se desborda en celular (sobra ${ancho}px)`);
    }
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
