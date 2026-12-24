/* Prueba de punta a punta: libro banco del sistema anterior (Excel) y resumen del Banco San Juan
 * (PDF), subidos desde el navegador.
 *
 *   node apps/web/e2e/extractos-banco.cjs
 *
 * Los archivos de `e2e/datos/` son ficticios: copian el formato de los reales de octubre de 2026
 * (que no están en el repositorio) con nombres «PRUEBA» e importes inventados. Se arman con
 * `tests/unit/test_bancos_resumen_pdf.py` (LIBRO, PRIMERA, SEGUNDA y `_pdf`).
 *
 * Tesorería (hacienda.prueba) abre el libro de una cuenta ficticia el 01/09/2026, importa el libro
 * banco (dos veces: la segunda no repite nada), crea la conciliación de octubre, sube el PDF (con
 * las dos quincenas y un renglón del 30/09) y concilia solo. Se revisa la base y la consola.
 *
 * Solo corre si la base no tiene datos PRUEBA-E2E; al terminar los borra. Para borrar usa psql
 * dentro del contenedor de la base (por defecto) o con E2E_DB_URL. Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const OF = ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'];
const BANCO = 'PRUEBA-E2E Banco San Juan PDF';
const CUENTA = `${BANCO} n.º 999/1`;
const DATOS = path.join(__dirname, 'datos');
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
let pasos = 0;
let previo = null;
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
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
  if (previo) {
    sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
    sql(`UPDATE bancos.configuracion SET tolerancia_dias = ${previo.tolerancia} WHERE id = 1`);
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo = '${OF[0]}'`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo = '${OF[0]}'`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo = '${OF[0]}') + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre.');
  previo = {
    tesoreria: sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1"),
    tolerancia: sql('SELECT tolerancia_dias FROM bancos.configuracion WHERE id = 1'),
  };
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      `VALUES ('${OF[0]}', '${OF[1]}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${OF[0]}', '${OF[2]}@rivadavia.test', 'PRUEBA-E2E', true, now(), 'PRUEBA-E2E')`,
  );
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = '${OF[0]}' WHERE id = 1`);
  sql('UPDATE bancos.configuracion SET tolerancia_dias = 5 WHERE id = 1');
  sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${BANCO}', '999/1', '', true, now(), 'PRUEBA-E2E')`,
  );
}

async function abrir(pagina, nombre, titulo) {
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: nombre, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await b.click();
  }
  return dialogo;
}

async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const errores = [];
  try {
    const ctx = await navegador.newContext({ locale: 'es-AR' });
    // Los días de la conciliación, abiertos («Expandir todo»).
    await ctx.addInitScript(() => localStorage.setItem('conciliacion-expandir-todo', '1'));
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') errores.push(m.text().slice(0, 500));
    });
    await p.goto(`${WEB}/auth/login`);
    await p.waitForURL(`${KEYCLOAK}/**`);
    await p.fill('#username', OF[2]);
    await p.fill('#password', OF[3]);
    await p.click('#kc-login');
    await p.waitForURL(`${WEB}/inicio`);

    // Abrir el libro el 01/09/2026 con $ 1.000.
    await p.goto(`${WEB}/tesoreria/bancos`);
    let d = await abrir(p, `Abrir libro ${CUENTA}`, `Saldo inicial: ${CUENTA}`);
    await d.getByLabel('Fecha desde la que se lleva el libro').fill('2026-09-01');
    await d.getByLabel('Saldo según el banco').fill('1.000');
    await confirmar(p, d, 'Guardar', 'Se guardó el saldo inicial');
    ok('Tesorería abre el libro de la cuenta 999/1 al 01/09/2026');

    // Importar el libro del sistema anterior, dos veces.
    await p.getByRole('listitem').filter({ hasText: CUENTA }).getByRole('link', { name: 'Ver libro banco' }).click();
    await p.getByRole('heading', { name: `Libro banco: ${CUENTA}` }).waitFor();
    for (const aviso of ['Se cargaron 4 movimiento(s) en el libro.', '4 ya estaban y no se repitieron.']) {
      d = await abrir(p, 'Importar libro banco', 'Importar el libro banco del sistema anterior');
      await d.getByLabel('Libro banco (Excel)').setInputFiles(path.join(DATOS, 'libro-banco-prueba.xlsx'));
      await confirmar(p, d, 'Importar', aviso);
    }
    ok('importa el libro banco del sistema anterior; al subirlo de nuevo no repite nada');

    // Conciliación de octubre con el PDF.
    await p.goto(`${WEB}/tesoreria/conciliaciones`);
    d = await abrir(p, 'Nueva conciliación', 'Nueva conciliación');
    await d.getByLabel('Cuenta').selectOption({ label: CUENTA });
    await d.getByLabel('Desde').fill('2026-10-01');
    await d.getByLabel('Hasta').fill('2026-10-30');
    await d.getByLabel('Saldo inicial del extracto').fill('1.000');
    await d.getByLabel('Saldo final del extracto').fill('2.287,90');
    await confirmar(p, d, 'Crear', 'Se creó la conciliación.');
    await p.getByRole('navigation', { name: 'Bancos' }).getByRole('link', { name: BANCO }).click();
    await p.getByRole('region', { name: CUENTA }).getByRole('link', { name: '01/10/2026 al 30/10/2026' }).click();
    await p.getByRole('heading', { name: 'Conciliación bancaria', exact: true }).waitFor();
    d = await abrir(p, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.getByLabel(/O el archivo del banco/).setInputFiles(path.join(DATOS, 'resumen-banco-prueba.pdf'));
    await confirmar(p, d, 'Cargar', 'Se cargaron 5 renglón(es) del resumen del banco.');
    await p.getByRole('cell', { name: /^CR POR DEBIN · VAR-PRUEBA VECINA UNO/ }).waitFor();
    ok('sube el resumen en PDF del Banco San Juan (dos quincenas, un renglón del 30/09): 5 renglones');

    d = await abrir(p, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(
      p,
      d,
      'Conciliar',
      'Se conciliaron 4 renglón(es) (entre ellos, 1 comisión(es) e IVA por el total del mes, sin agregarlas al libro)',
    );
    await p.screenshot({ path: path.join(CAPTURAS, 'conciliacion-pdf.png'), fullPage: true });
    const conciliados = sql(
      'SELECT count(*) FROM bancos.renglon r JOIN bancos.extracto e ON e.id = r.extracto_id ' +
        `JOIN tesoreria.cuenta c ON c.id = e.cuenta_id WHERE c.banco = '${BANCO}' AND r.grupo_id IS NOT NULL`,
    );
    assert.equal(conciliados, '4');
    const agrupados = sql(
      'SELECT count(*) FROM bancos.movimiento m JOIN bancos.renglon r ON r.grupo_id = m.grupo_id ' +
        `WHERE r.importe = -1200 AND m.origen = 'importado'`,
    );
    assert.equal(agrupados, '2', 'el débito de $ 1.200 se concilia con los dos pagos al mismo proveedor');
    ok('concilia solo 4 renglones (con la comisión del banco): el débito por dos pagos al mismo proveedor queda en un grupo');

    assert.deepEqual(errores, [], 'sin errores en la consola del navegador');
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
