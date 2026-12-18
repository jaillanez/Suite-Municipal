/* Prueba de punta a punta del parte diario (transferencias y QR), en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/parte.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficinas de Tesorería (hacienda.prueba) y Contaduría
 * (contador.prueba), una cuenta de banco inventada con su libro y tres transferencias recibidas ya
 * registradas, y cuentas patrimoniales inventadas vinculadas al banco y a los ramos. Tesorería carga
 * el parte del día (Inmuebles y Varios), confirma dos créditos (falta uno), después el tercero, y
 * el parte cierra. Contaduría pasa el asiento al libro diario. Se revisan la base, la vista en
 * celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E ni vínculos de los ramos. Al terminar los
 * borra y deja la configuración como estaba. Nunca apuntar a producción.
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
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Parte';
const CLAVES = "('ramo:inmuebles', 'ramo:comercio', 'ramo:varios')";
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
  const partes = `SELECT id FROM bancos.parte WHERE cuenta_id IN (${cuentas})`;
  const asientos = `SELECT id FROM contabilidad.asiento WHERE parte_id IN (${partes})`;
  sql(`DELETE FROM contabilidad.asiento_linea WHERE asiento_id IN (${asientos})`);
  sql(`DELETE FROM contabilidad.asiento WHERE id IN (${asientos})`);
  sql(
    'UPDATE contabilidad.numerador_asiento n SET ultimo = COALESCE((SELECT max(numero) FROM contabilidad.asiento a ' +
      'WHERE a.ejercicio = n.ejercicio), 0)',
  );
  sql(`DELETE FROM bancos.parte_movimiento WHERE parte_id IN (${partes})`);
  sql(`DELETE FROM bancos.parte_ramo WHERE parte_id IN (${partes})`);
  sql(`DELETE FROM bancos.parte WHERE id IN (${partes})`);
  sql(`DELETE FROM bancos.movimiento WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.libro WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.vinculo_contable WHERE actualizado_por = 'PRUEBA-E2E'`);
  sql("DELETE FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
  if (previo) {
    sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
    sql(`UPDATE gasto.configuracion SET oficina_contaduria = ${previo.contaduria} WHERE id = 1`);
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%') + " +
      `(SELECT count(*) FROM bancos.vinculo_contable WHERE clave IN ${CLAVES})`,
  );
  if (ya !== '0') {
    throw new Error('La base ya tiene datos PRUEBA-E2E o vínculos de los ramos: esta prueba no corre.');
  }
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
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640004/4', 'Parte (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  for (const [importe, concepto] of [
    [600, 'CR TRANS INM HOME BANKING'],
    [300, 'CR TRANS INM HOME BANKING'],
    [250, 'CR POR DEBIN'],
  ]) {
    sql(
      'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
        'anulado, motivo_anulacion, creado_por, creado_en) VALUES (gen_random_uuid(), ' +
        `'${cuenta}', '${HOY}', 'transferencia_recibida', 'ingreso', ${importe}, '${concepto}', '', 'manual', false, '', ` +
        "'PRUEBA-E2E', now())",
    );
  }
  const ids = {};
  for (const [k, nombre] of [
    ['banco', 'Banco San Juan 640'],
    ['recurso', 'Contribución inmuebles'],
  ]) {
    ids[k] = sql(
      'INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), 'PRUEBA-E2E-${k}', 'PRUEBA-E2E ${nombre}', NULL, true, true, now(), 'PRUEBA-E2E') RETURNING id`,
    ).split('\n')[0];
  }
  const vinculos = [
    [`banco:${cuenta}`, ids.banco],
    ['ramo:inmuebles', ids.recurso],
    ['ramo:comercio', ids.recurso],
    ['ramo:varios', ids.recurso],
  ];
  sql(
    'INSERT INTO bancos.vinculo_contable (clave, cuenta_contable_id, actualizado_en, actualizado_por) VALUES ' +
      vinculos.map(([clave, id]) => `('${clave}', '${id}', now(), 'PRUEBA-E2E')`).join(', '),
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
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const tes = await nueva();
    await ingresar(tes, OF.tesoreria[2], OF.tesoreria[3]);
    await tes.goto(`${WEB}/tesoreria`);
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Parte diario' }).click();
    await tes.getByRole('heading', { name: 'Parte diario: transferencias y QR' }).waitFor();
    const sueltos = tes.getByRole('table', { name: 'Créditos sin confirmar' });
    assert.equal(await sueltos.getByText(BANCO, { exact: false }).count(), 3);
    ok('Tesorería ve los créditos del banco que todavía no están en ningún parte');

    // --- Parte del día ---
    let d = await abrir(tes, 'Cargar parte del día', 'Parte del día: transferencias o QR');
    await d.getByLabel('Medio').selectOption('transferencia');
    await d.getByLabel('Cuenta donde entran').selectOption({ label: `${BANCO} n.º 640004/4` });
    await d.getByLabel('Inmuebles').fill('800');
    await d.getByLabel('Varios').fill('350');
    await d.getByText(/Total del parte: \$\s?1\.150,00/).waitFor();
    await confirmar(tes, d, 'Guardar', 'Se cargó el parte.');
    const tarjeta = tes.getByRole('listitem').filter({ hasText: `Transferencias · ${BANCO}` });
    await tarjeta.getByText(/Falta confirmar \$\s?1\.150,00/).waitFor();
    ok('carga el parte del día por ramo (Inmuebles 800, Varios 350)');

    // --- Confirmar créditos: primero dos (falta uno) ---
    d = await abrir(tes, tarjeta.getByRole('button', { name: /^Confirmar créditos/ }), /^Créditos del parte/);
    await d.getByLabel(/600,00/).check();
    await d.getByLabel(/300,00/).check();
    await d.getByText(/Tildado: \$\s?900,00 · falta \$\s?250,00/).waitFor();
    await confirmar(tes, d, 'Guardar', 'Se guardaron los créditos confirmados.');
    await tarjeta.getByText(/Falta confirmar \$\s?250,00/).waitFor();
    ok('confirma dos créditos y el parte avisa que faltan $ 250,00');

    d = await abrir(tes, tarjeta.getByRole('button', { name: /^Confirmar créditos/ }), /^Créditos del parte/);
    await d.getByLabel(/250,00/).check();
    await d.getByText(/coincide con el parte/).waitFor();
    await confirmar(tes, d, 'Guardar', 'Se guardaron los créditos confirmados.');
    await tarjeta.getByText('Cierra con el parte.', { exact: false }).waitFor();
    assert.equal(await sueltos.count(), 0, 'no quedan créditos sueltos');
    assert.equal(
      sql(
        'SELECT count(*) FROM bancos.parte_movimiento pm JOIN bancos.parte p ON p.id = pm.parte_id ' +
          `JOIN tesoreria.cuenta c ON c.id = p.cuenta_id WHERE c.banco = '${BANCO}'`,
      ),
      '3',
    );
    await tes.screenshot({ path: path.join(CAPTURAS, 'parte.png'), fullPage: true });
    ok('con el tercer crédito el parte cierra');

    // --- Contaduría pasa el parte al diario ---
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);
    await conta.goto(`${WEB}/contabilidad/desde-tesoreria?desde=${INICIO}&hasta=${HOY}`);
    const seccion = conta.getByRole('region', { name: /Partes de transferencias y QR del/ });
    await seccion.getByText('PRUEBA-E2E Banco San Juan 640', { exact: false }).first().waitFor();
    await seccion.getByText(/1 de 1 listos? para pasar/).waitFor();
    await seccion.getByRole('button', { name: 'Pasar al libro diario' }).click();
    await seccion.getByRole('status').filter({ hasText: 'Se pasaron 1 asientos al libro diario' }).waitFor();
    assert.equal(
      sql(
        'SELECT a.total FROM contabilidad.asiento a JOIN bancos.parte p ON p.id = a.parte_id ' +
          `JOIN tesoreria.cuenta c ON c.id = p.cuenta_id WHERE c.banco = '${BANCO}' AND a.origen = 'parte' AND NOT a.anulado`,
      ),
      '1150.00',
    );
    await conta.screenshot({ path: path.join(CAPTURAS, 'parte-diario.png'), fullPage: true });
    await conta.goto(`${WEB}/tesoreria/parte`);
    await conta.getByText(/En el diario: asiento n\.º/).first().waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Cargar parte del día' }).count(), 0, 'Contaduría no carga');
    ok('Contaduría pasa el asiento del parte al diario y consulta sin poder operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${WEB}/tesoreria/parte`);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'parte-celular.png'), fullPage: true });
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
