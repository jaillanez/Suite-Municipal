/* Recorrido: cada comisión que el banco debita aparte, junto a su depósito (Configuración, «Ver el
 * día» y Comisiones). Datos ficticios PRUEBA-E2E, que se borran al terminar.
 *
 * Uso: node e2e/comision-deposito.cjs (con la API, la web y docker compose levantados). */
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
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 13861.90, false, ` +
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

    // --- Configuración: los porcentajes de fábrica de Plus Pago ---
    await tes.goto(`${WEB}/tesoreria/configuracion`);
    const seccion = tes.getByRole('region', { name: 'Canales de recaudación' });
    await seccion.getByText('Comisión aparte: 1,15; 2,15 %').waitFor();
    let d = await abrir(tes, 'Agregar canal', 'Nuevo canal de recaudación');
    await d.getByLabel('Nombre').fill(CANAL);
    await d.getByLabel('Cómo figura el cobro en el extracto').fill('PRUEBA CR DEBITA');
    await d.getByLabel(/Cómo figura la comisión/).fill('PRUEBA DB COMISION');
    await d.getByLabel(/Cómo figura el cobro en el libro banco/).fill('PRUEBA COBRO DEBITA');
    await d.getByLabel('Qué acredita el banco').selectOption('neto');
    assert.equal(await d.getByLabel(/Porcentajes de la comisión que debita aparte/).count(), 0, 'solo si acredita el total');
    await d.getByLabel('Qué acredita el banco').selectOption('bruto');
    await d.getByLabel(/Porcentajes de la comisión que debita aparte/).fill('1,15; 2,15');
    await confirmar(tes, d, 'Guardar', 'Se guardó el canal de recaudación.');
    assert.equal(sql(`SELECT tasas_comision FROM bancos.canal WHERE nombre = '${CANAL}'`), '1,15; 2,15');
    ok('Configuración muestra y guarda los porcentajes de la comisión que se debita aparte');

    // --- Conciliación: cada depósito con su comisión ---
    sql(
      'INSERT INTO bancos.movimiento (id, cuenta_id, tipo, sentido, fecha, importe, concepto, comprobante, origen, anulado, motivo_anulacion, ' +
        `creado_por, creado_en) SELECT gen_random_uuid(), id, 'transferencia_recibida', 'ingreso', '${HOY}', 4100, ` +
        `'PRUEBA COBRO DEBITA', '', 'manual', false, '', 'PRUEBA-E2E', now() FROM tesoreria.cuenta WHERE banco = '${BANCO}'`,
    );
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}?estado=todos`;
    await tes.goto(url);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;COMPROBANTE;IMPORTE',
        `${HOY_AR};CR PRUEBA CR DEBITA;100;4.000,00`,
        `${HOY_AR};CR PRUEBA CR DEBITA;205;1.000,00`,
        `${HOY_AR};CR PRUEBA CR DEBITA;206;2.000,00`,
        `${HOY_AR};CR PRUEBA CR DEBITA;207;7.000,00`,
        `${HOY_AR};PRUEBA DB COMISION;900;-83,00`, // al 2,15 % serían 86
        `${HOY_AR};I.V.A.;900;-17,43`,
        `${HOY_AR};PRUEBA DB COMISION;901;-115,00`, // 1,15 % de los tres seguidos
        `${HOY_AR};I.V.A.;901;-24,15`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 8 renglón(es) del extracto.');
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${CANAL} del ${HOY_AR}` }), `${CANAL}: ${HOY_AR}`);
    await d.getByText(/Comisión del banco: \$\s?83,00, más \$\s?17,43 de IVA/).waitFor();
    await d.getByText(/No da el porcentaje: al 2,15 % serían \$\s?86,00\. El banco cobró \$\s?3,00 de menos, como si unos \$\s?140,00 no/).waitFor();
    assert.equal(await d.getByText(/\$\s?115,00 \(1,15 %\), más \$\s?24,15 de IVA, por 3 depósitos juntos \(\$\s?10\.000,00\)/).count(), 3);
    await tes.screenshot({ path: path.join(CAPTURAS, 'comision-ver-el-dia.png') });
    await d.getByRole('button', { name: 'Cancelar', exact: true }).click();
    ok('«Ver el día» muestra la comisión de cada depósito y avisa cuando no da el porcentaje');

    // --- Comisiones del mes: de qué depósito es cada una; no suma movimientos de más ---
    const antes = sql('SELECT count(*) FROM bancos.movimiento');
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', '4 comisión(es) e IVA registradas en el libro');
    assert.equal(Number(sql('SELECT count(*) FROM bancos.movimiento')) - Number(antes), 4, 'lo mismo que antes del cambio');
    await tes.goto(`${WEB}/tesoreria/comisiones`);
    await tes.getByText(/De 3 depósitos por \$\s?10\.000,00 · 1,15 %/).waitFor();
    await tes.getByText(/Del depósito de \$\s?4\.000,00/).waitFor();
    await tes.getByText(/No da el porcentaje: al 2,15 % serían \$\s?86,00/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'comision-del-mes.png'), fullPage: true });
    ok('Comisiones dice de qué depósito es cada una');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${WEB}/tesoreria/comisiones`);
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
