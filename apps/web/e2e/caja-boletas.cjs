/* Prueba de punta a punta del cobro de boletas de Rentas en la caja, en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/caja-boletas.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficina de Tesorería (hacienda.prueba), una cuenta de banco
 * inventada y una caja. Tesorería carga en Configuración el concepto con el código de la boleta
 * («03») y un posnet; abre la caja; lee una boleta con el «lector» (se escribe el código y Enter,
 * como hace el lector) y la cobra en efectivo; vuelve a leerla y ve que ya se cobró; cobra otra
 * boleta con tarjeta (pasa a Tarjetas) y un concepto a mano por transferencia. Se revisan la base,
 * la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra. Nunca apuntar a
 * producción.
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
if (!DB_URL) throw new Error('Falta E2E_DB_URL (base local de desarrollo).');

const HOY = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(new Date());
const OF = ['PRBJ', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'];
const BANCO = 'PRUEBA-E2E Banco Caja';
const CAJA = 'PRUEBA-E2E Caja 1';
const INMUEBLES = 'PRUEBA-E2E Contribución sobre Inmuebles';
const SELLADO = 'PRUEBA-E2E Sellado';
const POSNET = 'PRUEBA-E2E Clover Mini · Fiserv';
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

/** Verificador 1-3-5-7-9 de los códigos de cobranza (igual que la API). */
function verificador(numeros) {
  const pesos = [3, 5, 7, 9];
  let suma = 0;
  [...numeros].forEach((d, i) => {
    suma += Number(d) * (i === 0 ? 1 : pesos[(i - 1) % 4]);
  });
  return String(Math.floor(suma / 2) % 10);
}

/** Boleta ficticia con el formato de las de Rentas; vence dentro de `dias` días. */
function boleta(numero, centavos, dias = 10) {
  const vto = new Date(`${HOY}T12:00:00Z`);
  vto.setUTCDate(vto.getUTCDate() + dias);
  const anio = vto.getUTCFullYear();
  const diaDelAnio = Math.round((vto - Date.UTC(anio, 0, 1, 12)) / 86400000) + 1;
  const base =
    '6404' +
    String(centavos).padStart(8, '0') +
    String(anio % 100).padStart(2, '0') +
    String(diaDelAnio).padStart(3, '0') +
    '03' +
    String(numero).padStart(12, '0') +
    '0003203' +
    '07' +
    '00000000';
  const d1 = verificador(base);
  return base + d1 + verificador(base + d1);
}

let previo = null;

function limpiar() {
  const cajas = `SELECT id FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'`;
  const cobros = `SELECT id FROM caja.cobro WHERE caja_id IN (${cajas})`;
  sql(`DELETE FROM bancos.cobro_tarjeta WHERE caja_cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.boleta_cobrada WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro_linea WHERE cobro_id IN (${cobros})`);
  sql(`DELETE FROM caja.cobro WHERE caja_id IN (${cajas})`);
  sql(`DELETE FROM caja.sesion WHERE caja_id IN (${cajas})`);
  sql(`DELETE FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql(`DELETE FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql(`DELETE FROM caja.posnet WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql(
    'UPDATE caja.numerador n SET ultimo = COALESCE((SELECT max(numero) FROM caja.cobro c WHERE c.anio = n.anio), 0)',
  );
  sql(`DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'`);
  if (previo) sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo} WHERE id = 1`);
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo = '${OF[0]}'`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo = '${OF[0]}'`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo = '${OF[0]}') + ` +
      "(SELECT count(*) FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%' OR codigo_boleta = '03')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E o un concepto con código 03: esta prueba no corre.');
  previo = sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1");
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      `VALUES ('${OF[0]}', '${OF[1]}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${OF[0]}', '${OF[2]}@rivadavia.test', 'PRUEBA-E2E ${OF[2]}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = '${OF[0]}' WHERE id = 1`);
  sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640003/3', 'Recaudación (prueba)', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO caja.caja (id, nombre, activa, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${CAJA}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO caja.concepto (id, nombre, activo, actualizado_en, actualizado_por) ' +
      `VALUES (gen_random_uuid(), '${SELLADO}', true, now(), 'PRUEBA-E2E')`,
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

async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).first().waitFor();
}

/** Lo que hace el lector: escribe los 50 números y Enter. */
async function pasarLector(dialogo, codigo) {
  const campo = dialogo.getByLabel('Boleta de Rentas: código de barras');
  await campo.pressSequentially(codigo.slice(0, 49), { delay: 2 });
  await campo.press(codigo.slice(49));
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const errores = [];
  try {
    const contexto = await navegador.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
    const p = await contexto.newPage();
    p.on('console', (m) => m.type() === 'error' && errores.push(m.text()));
    await ingresar(p, OF[2], OF[3]);

    // Configuración: concepto con código de boleta y ramo, y un posnet.
    await p.goto(`${WEB}/tesoreria/configuracion`);
    let d = await abrir(p, 'Agregar concepto', 'Nuevo concepto de cobro');
    await d.getByLabel('Nombre', { exact: true }).fill(INMUEBLES);
    await d.getByLabel('Código en la boleta de Rentas').fill('03');
    await d.getByLabel('Ramo').selectOption('inmuebles');
    await confirmar(p, d, 'Guardar', 'Se agregó el concepto.');
    d = await abrir(p, 'Agregar posnet', 'Nuevo posnet');
    await d.getByLabel('Nombre', { exact: true }).fill(POSNET);
    await confirmar(p, d, 'Guardar', 'Se agregó el posnet.');
    await p.reload();
    await p.getByText('(boleta 03)').waitFor();
    await p.getByText(POSNET, { exact: true }).waitFor();
    await p.locator('#t-caja').locator('..').screenshot({ path: path.join(CAPTURAS, 'caja-boletas-configuracion.png') });
    ok('Configuración: concepto con código de boleta 03 y ramo, y un posnet');

    // Abrir la caja.
    await p.goto(`${WEB}/tesoreria/caja`);
    d = await abrir(p, `Abrir caja ${CAJA}`, `Abrir ${CAJA}`);
    await d.getByLabel('Efectivo de apertura').fill('0');
    await confirmar(p, d, 'Abrir', 'Se abrió la caja.');
    await p.getByRole('link', { name: 'Cobrar y cerrar' }).click();
    await p.getByRole('heading', { name: 'Caja abierta' }).waitFor();
    ok('Caja abierta');

    // Boleta 1 en efectivo, leída con el lector.
    const b1 = boleta(9900501, 6930000);
    d = await abrir(p, 'Nuevo cobro', 'Nuevo cobro');
    await pasarLector(d, b1);
    await d.getByText('Boleta n.º 9900501: $ 69.300,00').waitFor();
    assert.equal(await d.getByLabel('Concepto 1').inputValue(), sql(`SELECT id FROM caja.concepto WHERE nombre = '${INMUEBLES}'`));
    assert.equal(await d.locator('input[name="importe"]').first().inputValue(), '69300,00');
    assert.ok(await d.locator('input[name="importe"]').first().getAttribute('readonly') !== null);
    const b2 = boleta(9900502, 660000);
    await pasarLector(d, b2);
    await d.getByText('Boleta n.º 9900502: $ 6.600,00').waitFor();
    await d.getByText('Total: $ 75.900,00').waitFor();
    await d.screenshot({ path: path.join(CAPTURAS, 'caja-boletas-nuevo-cobro.png') });
    // Un código mal leído no agrega nada.
    await pasarLector(d, `${b1.slice(0, 49)}${(Number(b1[49]) + 1) % 10}`);
    await d.getByText('no coinciden los dígitos verificadores').waitFor();
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Vecino Ficticio');
    await d.getByLabel('DNI o CUIT').fill('20000000001');
    await confirmar(p, d, 'Cobrar', 'Se registró el cobro con el recibo');
    ok('Dos boletas leídas con el lector y cobradas en efectivo (importe de la boleta)');

    // La misma boleta no se cobra dos veces.
    d = await abrir(p, 'Nuevo cobro', 'Nuevo cobro');
    await pasarLector(d, b1);
    await d.getByText('ya se cobró en la caja').waitFor();
    ok('La boleta ya cobrada avisa con el número de recibo');

    // Otra boleta con tarjeta de débito en el posnet.
    const b3 = boleta(9900503, 3465000);
    await pasarLector(d, b3);
    await d.getByText('Boleta n.º 9900503').first().waitFor();
    await d.getByLabel('Medio de pago').selectOption('tarjeta');
    await d.getByLabel('Tarjeta de').selectOption('debito');
    await d.getByLabel('Tarjeta', { exact: true }).fill('Visa');
    await d.getByLabel('N.º de cupón del ticket').fill('0042');
    await d.screenshot({ path: path.join(CAPTURAS, 'caja-boletas-tarjeta.png') });
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Vecino Ficticio');
    await d.getByLabel('DNI o CUIT').fill('20000000001');
    await confirmar(p, d, 'Cobrar', 'Se registró el cobro con el recibo');
    ok('Boleta cobrada con tarjeta de débito (posnet único elegido solo)');

    // Un concepto a mano por transferencia.
    d = await abrir(p, 'Nuevo cobro', 'Nuevo cobro');
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Vecino Ficticio');
    await d.getByLabel('Concepto 1').selectOption({ label: SELLADO });
    await d.locator('input[name="importe"]').first().fill('1.500');
    await d.getByLabel('Medio de pago').selectOption('transferencia');
    await d.getByLabel('N.º de operación').fill('OP-777');
    await confirmar(p, d, 'Cobrar', 'Se registró el cobro con el recibo');
    ok('Concepto a mano cobrado por transferencia');

    await p.reload();
    await p.getByText('Visa débito · cupón 0042').waitFor();
    await p.locator('main').screenshot({ path: path.join(CAPTURAS, 'caja-boletas-dia.png') });
    const filas = sql(
      "SELECT c.medio || ':' || c.importe || ':' || coalesce(string_agg(l.boleta_numero, ',' ORDER BY l.orden), '') " +
        `FROM caja.cobro c JOIN caja.cobro_linea l ON l.cobro_id = c.id WHERE c.caja_id IN (SELECT id FROM caja.caja WHERE nombre = '${CAJA}') ` +
        'GROUP BY c.id, c.medio, c.importe, c.numero ORDER BY c.numero',
    ).split('\n');
    assert.deepEqual(filas, ['efectivo:75900.00:9900501,9900502', 'tarjeta:34650.00:9900503', 'transferencia:1500.00:']);
    const tarjeta = sql(
      "SELECT clase || ':' || ramo || ':' || tarjeta || ':' || importe FROM bancos.cobro_tarjeta WHERE caja_cobro_id IN " +
        `(SELECT id FROM caja.cobro WHERE medio = 'tarjeta' AND caja_id IN (SELECT id FROM caja.caja WHERE nombre = '${CAJA}'))`,
    );
    assert.equal(tarjeta, 'debito:inmuebles:Visa:34650.00');
    assert.equal(sql("SELECT count(*) FROM caja.boleta_cobrada WHERE boleta_numero LIKE '99005%'"), '3');
    ok('Base: tres recibos, boletas registradas y el cobro con tarjeta en la cuenta puente');

    // Celular.
    const cel = await navegador.newContext({ ...devices['iPhone 13'] });
    const pc = await cel.newPage();
    pc.on('console', (m) => m.type() === 'error' && errores.push(m.text()));
    await ingresar(pc, OF[2], OF[3]);
    await pc.goto(p.url());
    d = await abrir(pc, 'Nuevo cobro', 'Nuevo cobro');
    await pasarLector(d, boleta(9900504, 660000));
    await d.getByText('Boleta n.º 9900504').first().waitFor();
    await pc.screenshot({ path: path.join(CAPTURAS, 'caja-boletas-celular.png') });
    ok('En el celular la ventana de cobro se usa igual');

    assert.deepEqual(errores, []);
    ok('Sin errores en la consola');
    console.log(`\n${pasos} pasos bien.`);
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
