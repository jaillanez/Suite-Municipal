/* Prueba de punta a punta: la lista de diferencias para revisar.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/diferencias.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: una cuenta de banco inventada con su libro «del sistema
 * anterior», una empresa que deposita el total y otra que descuenta. Tesorería concilia con
 * diferencia y elige a dónde va, la encuentra en la lista con su detalle, la concilia en parte con
 * algo suelto del banco, pasa el resto al libro (todo junto y por separado) y lo deshace. Se
 * revisan la base, el archivo para Excel, la vista en celular y la consola.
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
const BANCO = 'PRUEBA-E2E Banco Diferencias';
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
      `'PRUEBA LIBRO EMPRESA', 'bruto', 98, true, now(), 'PRUEBA-E2E'), (gen_random_uuid(), '${TARJETA}', ` +
      "'PRUEBA CR TARJETA', '', 'PRUEBA COBROS VARIOS', 'neto', 99, true, now(), 'PRUEBA-E2E')",
  );
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640004/1', 'Conciliación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const movs = [
    ['PRUEBA LIBRO EMPRESA lunes', '20000.00', 'ingreso'],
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
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 20684.00, false, ` +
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

    // --- Conciliar con diferencia: pregunta a dónde va ---
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}?estado=todos`;
    await tes.goto(url);
    let d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;IMPORTE;SALDO',
        `${HOY_AR};PRUEBA CR EMPRESA;4.700,00;4.700,00`,
        `${HOY_AR};PRUEBA CR TARJETA;984,00;5.684,00`,
        `${HOY_AR};PRUEBA ACREDITACION VARIA;15.000,00;20.684,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 3 renglón(es) del extracto.');
    const marcar = async (nombre) => {
      const c = d.getByRole('checkbox', { name: nombre });
      if (!(await c.isChecked())) await c.check();
    };
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${EMPRESA} del ${HOY_AR}` }), `${EMPRESA}: ${HOY_AR}`);
    await marcar(/PRUEBA CR EMPRESA/);
    await marcar(/PRUEBA LIBRO EMPRESA/);
    const destino = d.getByRole('group', { name: /¿A dónde va la diferencia de \$\s?15\.300,00\?/ });
    await destino.waitFor();
    assert.equal(await destino.getByRole('radio').count(), 1, 'la que deposita el total no ofrece comisión');
    await destino.getByLabel(/^Nota/).fill('Comparar con la liquidación');
    await destino.scrollIntoViewIfNeeded();
    await tes.screenshot({ path: path.join(CAPTURAS, 'diferencias-destino.png') });
    await confirmar(tes, d, 'Conciliar los marcados', /La diferencia de \$\s?15\.300,00 quedó en Tesorería → Diferencias/);
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${TARJETA} del ${HOY_AR}` }), `${TARJETA}: ${HOY_AR}`);
    await marcar(/PRUEBA CR TARJETA/);
    await marcar(/PRUEBA COBROS VARIOS/);
    assert.equal(await d.getByRole('radio', { name: /Dejarla en la lista/ }).isChecked(), true, 'sin porcentaje va a revisar');
    await confirmar(tes, d, 'Conciliar los marcados', /La diferencia de \$\s?16,00 quedó/);
    ok('al conciliar pregunta a dónde va la diferencia y la deja en la lista');

    // --- La lista ---
    await tes.getByRole('link', { name: /Diferencias al conciliar por empresa/ }).click();
    await tes.waitForURL(/\/tesoreria\/diferencias\?cuenta=/);
    const casilla = (nombre) => tes.getByRole('checkbox', { name: new RegExp(`^Marcar ${nombre} del`) });
    await casilla(EMPRESA).waitFor();
    await tes.getByText('Nota: Comparar con la liquidación').waitFor();
    await tes.getByRole('listitem').filter({ has: casilla(EMPRESA) }).getByText('De dónde sale').click();
    await tes.getByText(/PRUEBA LIBRO EMPRESA lunes/).filter({ visible: true }).waitFor();
    await tes.getByText(/2 diferencias/).waitFor();
    const barra = tes.getByRole('region', { name: 'Diferencias marcadas' });
    await tes.getByRole('button', { name: 'Marcar todo el período' }).click();
    await barra.getByText(/2 marcadas: \$\s?15\.316,00/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'diferencias-lista.png'), fullPage: true });
    ok('la lista las muestra por período, con la nota y de dónde salen');

    await casilla(EMPRESA).uncheck();
    d = await abrir(tes, 'Cambiar destino', 'Cambiar destino');
    await confirmar(tes, d, 'Guardar', 'Quedaron registradas como comisión de la empresa.');
    assert.equal(sql(`SELECT count(*) FROM bancos.grupo WHERE es_comision AND extracto_id = '${idExtracto}'`), '1');
    ok('se puede cambiar el destino a comisión');

    // --- Conciliar una parte con algo suelto ---
    await casilla(TARJETA).uncheck();
    await casilla(EMPRESA).check();
    d = await abrir(tes, 'Conciliar', 'Conciliar las diferencias marcadas');
    await d.getByRole('checkbox', { name: /PRUEBA ACREDITACION VARIA/ }).check();
    await d.getByText(/Quedan \$\s?300,00 sin explicar/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'diferencias-conciliar.png') });
    await confirmar(tes, d, 'Conciliar', /Quedan \$\s?300,00 para revisar/);
    ok('concilia la diferencia con un depósito suelto y deja el resto en la lista');

    // --- Al libro, todas juntas ---
    const agregados = () =>
      sql(
        "SELECT string_agg(m.sentido || ' ' || m.importe, ', ' ORDER BY m.importe) FROM bancos.movimiento m " +
          `JOIN tesoreria.cuenta c ON c.id = m.cuenta_id WHERE c.banco = '${BANCO}' AND m.origen = 'extracto' AND NOT m.anulado`,
      );
    await tes.getByRole('button', { name: 'Marcar todo el período' }).click();
    d = await abrir(tes, 'Pasar al libro', 'Pasar al libro');
    await d.getByText(/Se agrega al libro un egreso de \$\s?316,00/).waitFor();
    await d.getByText(/Comisiones Bancarias · PRUEBA TESORERIA/).waitFor();
    await d.getByLabel(/Ya revisé que no está cargado/).check();
    await d.getByLabel(/^Concepto/).fill('PRUEBA diferencias del mes');
    await tes.screenshot({ path: path.join(CAPTURAS, 'diferencias-al-libro.png') });
    await confirmar(tes, d, 'Pasar al libro', 'Se agregó 1 movimiento al libro.');
    assert.equal(agregados(), 'egreso 316.00');
    await tes.getByText('No hay diferencias para revisar.').waitFor();
    ok('las pasa al libro en un solo movimiento, después de avisar lo que ya cargó el sistema anterior');

    // --- Deshacer y pasarlas por separado ---
    await tes.getByText(/^Ya revisadas \(2\)/).click();
    d = await abrir(tes, tes.getByRole('button', { name: /^Deshacer/ }).first(), 'Deshacer la revisión');
    await confirmar(tes, d, 'Deshacer', 'Se deshizo la revisión');
    assert.equal(agregados(), '', 'el movimiento queda anulado');
    await tes.getByRole('button', { name: 'Marcar todo el período' }).click();
    d = await abrir(tes, 'Pasar al libro', 'Pasar al libro');
    await d.getByRole('radio', { name: /Por separado/ }).check();
    await d.getByLabel(/Ya revisé que no está cargado/).check();
    await confirmar(tes, d, 'Pasar al libro', 'Se agregaron 2 movimientos al libro.');
    assert.equal(agregados(), 'egreso 16.00, egreso 300.00');
    ok('se deshace y se pasan por separado, un movimiento por cada una');

    await tes.goto(url);
    await tes.getByText(/PRUEBA CR EMPRESA/).filter({ visible: true }).first().waitFor();
    d = await abrir(tes, tes.getByRole('row', { name: /PRUEBA CR EMPRESA/ }).getByRole('button', { name: /^Desconciliar/ }), 'Desconciliar renglón');
    await d.getByRole('button', { name: 'Desconciliar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'Diferencias' }).waitFor();
    ok('no deja desconciliar algo cuya diferencia ya se revisó');

    await tes.goto(`${WEB}/tesoreria/diferencias`);
    await tes.getByText(/^Ya revisadas/).click();
    d = await abrir(tes, tes.getByRole('button', { name: /^Deshacer/ }).first(), 'Deshacer la revisión');
    await confirmar(tes, d, 'Deshacer', 'Se deshizo la revisión');
    const [baja] = await Promise.all([
      tes.waitForEvent('download'),
      tes.getByRole('link', { name: 'Descargar para Excel' }).click(),
    ]);
    const csv = fs.readFileSync(await baja.path(), 'utf8');
    assert.match(csv, /PRUEBA-E2E/);
    ok('descarga la lista para Excel');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    for (const pagina of [url, `${WEB}/tesoreria/diferencias`]) {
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
