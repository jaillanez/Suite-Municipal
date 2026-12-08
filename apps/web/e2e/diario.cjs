/* Prueba de punta a punta del libro diario, el libro mayor y el balance de sumas y saldos, en un
 * navegador real.
 *
 * Requiere Keycloak con el realm de desarrollo, la API en :8000 y el frontend en :3000. Usa
 * Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/diario.cjs
 *
 * Todo con datos ficticios marcados PRUEBA-E2E: una oficina de Contaduría (contador.prueba), una de
 * Auditoría (usuario.prueba), cuentas patrimoniales y una cuenta de banco inventadas, con un débito
 * del banco ya cargado en el libro y sus vínculos contables. Contaduría registra un asiento a mano
 * (primero uno que no balancea), pasa al diario el asiento propuesto del débito, anula el asiento
 * manual con contraasiento y revisa el mayor y el balance. Auditoría consulta sin poder registrar.
 * Se revisan la base, la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra y deja la configuración
 * y la numeración de asientos como estaban. Para borrar usa psql: dentro del contenedor de la base
 * (por defecto) o con E2E_DB_URL (rol dueño de los esquemas). Nunca apuntar a producción.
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
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
  auditor: ['PRBU', 'PRUEBA-E2E Auditoría', 'usuario.prueba', 'Prueba-Usuario-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Diario';
const CUENTA = `${BANCO} n.º 800003/3`;
const CUENTAS_CONTABLES = [
  ['PRUEBA-E2E-1.1.1.01', 'Caja'],
  ['PRUEBA-E2E-1.1.1.02', 'Banco San Juan cta. cte.'],
  ['PRUEBA-E2E-3.1', 'Patrimonio inicial'],
  ['PRUEBA-E2E-5.1', 'Gastos bancarios'],
];
const contable = (i) => `${CUENTAS_CONTABLES[i][0]} ${CUENTAS_CONTABLES[i][1]}`;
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

/** Los asientos de la prueba: los que usan cuentas PRUEBA-E2E (lista para un IN, o vacío). */
function asientosDePrueba() {
  return sql(
    "SELECT coalesce(string_agg(DISTINCT quote_literal(asiento_id), ', '), '') FROM contabilidad.asiento_linea " +
      "WHERE cuenta_id IN (SELECT id FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%')",
  );
}

function limpiar() {
  const cuentas = "SELECT id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'";
  const ids = asientosDePrueba();
  if (ids) {
    sql(`DELETE FROM contabilidad.asiento_linea WHERE asiento_id IN (${ids})`);
    sql(`DELETE FROM contabilidad.asiento WHERE id IN (${ids}) AND anula_id IS NOT NULL`);
    sql(`DELETE FROM contabilidad.asiento WHERE id IN (${ids})`);
  }
  sql(
    'UPDATE contabilidad.numerador_asiento n SET ultimo = COALESCE((SELECT max(numero) FROM ' +
      'contabilidad.asiento a WHERE a.ejercicio = n.ejercicio), 0)',
  );
  sql(`DELETE FROM bancos.movimiento WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.libro WHERE cuenta_id IN (${cuentas})`);
  sql(
    'DELETE FROM bancos.vinculo_contable WHERE cuenta_contable_id IN ' +
      "(SELECT id FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%') " +
      `OR clave IN (SELECT 'banco:' || id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%')`,
  );
  if (previo) {
    sql("DELETE FROM bancos.vinculo_contable WHERE clave = 'tipo:debito_bancario'");
    if (previo.vinculo !== '') {
      sql(
        'INSERT INTO bancos.vinculo_contable (clave, cuenta_contable_id, partida_codigo, actualizado_en, ' +
          `actualizado_por) VALUES ${previo.vinculo} ON CONFLICT (clave) DO NOTHING`,
      );
    }
    sql(
      `UPDATE gasto.configuracion SET oficina_contaduria = ${previo.contaduria}, ` +
        `oficina_auditoria = ${previo.auditoria} WHERE id = 1`,
    );
  }
  sql("DELETE FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre.');
  previo = {
    contaduria: sql("SELECT coalesce(quote_literal(oficina_contaduria), 'NULL') FROM gasto.configuracion WHERE id = 1"),
    auditoria: sql("SELECT coalesce(quote_literal(oficina_auditoria), 'NULL') FROM gasto.configuracion WHERE id = 1"),
    vinculo: sql(
      "SELECT coalesce(string_agg(format('(%L, %L, %L, %L, %L)', clave, cuenta_contable_id, partida_codigo, " +
        "actualizado_en, actualizado_por), ', '), '') FROM bancos.vinculo_contable WHERE clave = 'tipo:debito_bancario'",
    ),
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
  sql(`UPDATE gasto.configuracion SET oficina_contaduria = '${OF.conta[0]}', oficina_auditoria = '${OF.auditor[0]}' WHERE id = 1`);
  sql(
    'INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, actualizado_en, ' +
      'actualizado_por) VALUES ' +
      CUENTAS_CONTABLES.map(([c, n]) => `(gen_random_uuid(), '${c}', '${n}', NULL, true, true, now(), 'PRUEBA-E2E')`).join(
        ', ',
      ),
  );
  const banco = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '800003/3', '', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${banco}', '${INICIO}', 1000, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      'anulado, motivo_anulacion, creado_por, creado_en) VALUES ' +
      `(gen_random_uuid(), '${banco}', '${HOY}', 'debito_bancario', 'egreso', 1234.56, ` +
      "'PRUEBA-E2E Comisión de mantenimiento', '', 'manual', false, '', 'PRUEBA-E2E', now())",
  );
  const id = (codigo) => sql(`SELECT id FROM contabilidad.cuenta WHERE codigo = '${codigo}'`);
  sql(
    'INSERT INTO bancos.vinculo_contable (clave, cuenta_contable_id, actualizado_en, actualizado_por) VALUES ' +
      `('banco:${banco}', '${id(CUENTAS_CONTABLES[1][0])}', now(), 'PRUEBA-E2E'), ` +
      `('tipo:debito_bancario', '${id(CUENTAS_CONTABLES[3][0])}', now(), 'PRUEBA-E2E') ` +
      'ON CONFLICT (clave) DO UPDATE SET cuenta_contable_id = EXCLUDED.cuenta_contable_id, partida_codigo = NULL',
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
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);

    // --- Asiento a mano ---
    await conta.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Contabilidad' }).click();
    await conta.getByRole('navigation', { name: 'Secciones de contabilidad' }).getByRole('link', { name: 'Libro diario' }).click();
    await conta.getByRole('heading', { name: 'Libro diario', level: 2 }).waitFor();
    await conta.getByRole('link', { name: 'Nuevo asiento' }).click();
    await conta.getByRole('heading', { name: 'Nuevo asiento', level: 2 }).waitFor();
    await conta.getByLabel('Concepto').fill('PRUEBA-E2E Saldo inicial de caja');
    await conta.getByLabel('Cuenta (línea 1)').selectOption({ label: contable(0) });
    await conta.getByLabel('Debe').first().fill('5.000,50');
    await conta.getByLabel('Cuenta (línea 2)').selectOption({ label: contable(2) });
    await conta.getByLabel('Haber').nth(1).fill('5.000');
    await conta.getByText('Diferencia: $ 0,50').waitFor();
    await conta.getByRole('button', { name: 'Registrar asiento' }).click();
    await conta.getByRole('alert').filter({ hasText: 'no balancea' }).waitFor();
    ok('Un asiento que no balancea muestra la diferencia y la API lo rechaza');
    await conta.getByLabel('Haber').nth(1).fill('5.000,50');
    await conta.getByText('Balancea', { exact: true }).waitFor();
    await conta.getByRole('button', { name: 'Registrar asiento' }).click();
    const aviso = await conta.getByRole('status').filter({ hasText: 'Se registró el asiento n.º' }).textContent();
    const manual = aviso.match(/n\.º (\d+\/\d+)/)[1];
    ok(`Contaduría registra el asiento a mano n.º ${manual}`);

    // --- Pasar el asiento propuesto de Tesorería ---
    await conta.getByRole('navigation', { name: 'Secciones de contabilidad' }).getByRole('link', { name: 'Asientos de Tesorería' }).click();
    await conta.getByLabel('Cuenta bancaria').selectOption({ label: CUENTA });
    await conta.getByRole('button', { name: 'Ver' }).click();
    await conta.getByText('PRUEBA-E2E Comisión de mantenimiento').first().waitFor();
    await conta.getByText('1 de 1 listos para pasar').waitFor();
    await conta.getByRole('button', { name: 'Pasar al libro diario' }).click();
    await conta.getByRole('status').filter({ hasText: 'Se pasaron 1 asientos al libro diario' }).waitFor();
    await conta.getByText(/en el diario: asiento n\.º \d+\/\d+/).waitFor();
    ok('Contaduría pasa al diario el asiento propuesto del débito del banco');

    // --- Diario: anular el asiento manual ---
    await conta.goto(`${WEB}/contabilidad/diario?desde=${INICIO}&hasta=${HOY}`);
    await conta.getByText('PRUEBA-E2E Saldo inicial de caja').waitFor();
    const banco = conta.getByText(new RegExp(`${BANCO} n\\.º 800003/3 · Débito del banco`));
    await banco.waitFor();
    const boton = conta.getByRole('button', { name: `Anular el asiento ${manual}` });
    await boton.click();
    const dialogo = conta.getByRole('dialog', { name: `Anular el asiento n.º ${manual}` });
    try {
      await dialogo.waitFor({ timeout: 5000 });
    } catch {
      await boton.click();
    }
    await dialogo.getByLabel('Motivo').fill('PRUEBA-E2E Se cargó con el importe equivocado');
    await dialogo.getByRole('button', { name: 'Anular con contraasiento' }).click();
    await conta.getByText(`Anulación del asiento n.º ${manual}: PRUEBA-E2E Se cargó con el importe equivocado`).waitFor();
    await conta.getByText(/Anulado por el contraasiento n\.º/).waitFor();
    await conta.screenshot({ path: path.join(CAPTURAS, 'diario.png'), fullPage: true });
    ok('Anular el asiento registra el contraasiento y deja los dos en el diario');

    // --- Mayor y balance ---
    await conta.goto(`${WEB}/contabilidad/mayor?desde=${INICIO}&hasta=${HOY}`);
    await conta.getByLabel('Cuenta', { exact: true }).selectOption({ label: contable(1) });
    await conta.getByRole('button', { name: 'Ver' }).click();
    const fila = conta.getByRole('row').filter({ hasText: 'Totales y saldo final' });
    await fila.waitFor();
    const final = (await fila.getByRole('cell').last().textContent()).replace(/\s+/g, ' ');
    assert.match(final, /^\$ 1\.234,56 ?\(A\)$/, `saldo final del banco: ${final}`);
    ok('El mayor del banco muestra el saldo acreedor de $ 1.234,56');
    await conta.goto(`${WEB}/contabilidad/mayor?cuenta=cuenta:${sql(`SELECT id FROM contabilidad.cuenta WHERE codigo = '${CUENTAS_CONTABLES[0][0]}'`)}&desde=${INICIO}&hasta=${HOY}`);
    const caja = conta.getByRole('row').filter({ hasText: 'Totales y saldo final' });
    await caja.waitFor();
    assert.equal((await caja.getByRole('cell').last().textContent()).trim(), '$ 0,00');
    ok('La caja queda en cero: el asiento anulado y su contraasiento se compensan');
    await conta.getByRole('navigation', { name: 'Secciones de contabilidad' }).getByRole('link', { name: 'Sumas y saldos' }).click();
    await conta.getByRole('heading', { name: 'Balance de sumas y saldos', level: 2 }).waitFor();
    await conta.getByRole('status').filter({ hasText: 'Cuadra' }).waitFor();
    await conta.getByRole('link', { name: contable(3) }).waitFor();
    ok('El balance de sumas y saldos cuadra y lista las cuentas usadas');

    // --- Base de datos ---
    const ids = asientosDePrueba();
    const enBase = sql(
      "SELECT count(*) || '/' || sum(CASE WHEN anulado THEN 1 ELSE 0 END) || '/' || " +
        "sum(CASE WHEN origen = 'contraasiento' THEN 1 ELSE 0 END) || '/' || " +
        `sum(CASE WHEN origen = 'banco' THEN 1 ELSE 0 END) FROM contabilidad.asiento WHERE id IN (${ids})`,
    );
    assert.equal(enBase, '3/1/1/1', 'en la base: 3 asientos, 1 anulado, 1 contraasiento, 1 del banco');
    const balanceado = sql(
      'SELECT bool_and(d = h) FROM (SELECT sum(debe) d, sum(haber) h FROM contabilidad.asiento_linea ' +
        `WHERE asiento_id IN (${ids}) GROUP BY asiento_id) x`,
    );
    assert.equal(balanceado, 't');
    const eventos = sql(
      "SELECT count(*) FROM auditoria.evento WHERE accion LIKE 'contabilidad.asiento_%' AND entidad_id IN " +
        `(SELECT id::text FROM contabilidad.asiento WHERE id IN (${ids}))`,
    );
    assert.equal(eventos, '4', 'tres registros y una anulación en la auditoría');
    ok('La base tiene los 3 asientos balanceados y 4 eventos de auditoría');

    // --- Auditoría: consulta ---
    const aud = await nueva();
    await ingresar(aud, OF.auditor[2], OF.auditor[3]);
    await aud.goto(`${WEB}/contabilidad/diario?desde=${INICIO}&hasta=${HOY}`);
    await aud.getByText('PRUEBA-E2E Saldo inicial de caja').first().waitFor();
    assert.equal(await aud.getByRole('link', { name: 'Nuevo asiento' }).count(), 0);
    assert.equal(await aud.getByRole('button', { name: /^Anular/ }).count(), 0);
    await aud.goto(`${WEB}/contabilidad/diario/nuevo`);
    await aud.getByText('Los asientos los registra un integrante de Contaduría.').waitFor();
    ok('Auditoría consulta el diario sin poder registrar ni anular');

    // --- Celular ---
    const cel = await nueva({ ...devices['iPhone 13'] });
    await ingresar(cel, OF.conta[2], OF.conta[3]);
    await cel.goto(`${WEB}/contabilidad/diario/nuevo`);
    await cel.getByLabel('Cuenta (línea 1)').waitFor();
    const ancho = await cel.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    assert.ok(ancho, 'el formulario no se desborda en el celular');
    await cel.screenshot({ path: path.join(CAPTURAS, 'diario-nuevo-celular.png'), fullPage: true });
    ok('El formulario de asiento entra en la pantalla de un celular');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('Sin errores en la consola');
    console.log(`\n${pasos} pasos ok`);
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
