/* Prueba de punta a punta de las tarjetas con cuenta puente, en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/tarjetas.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficinas de Tesorería (hacienda.prueba) y Contaduría
 * (contador.prueba), una cuenta de banco inventada con su libro y una acreditación de la
 * procesadora ya registrada como recaudación por canal (el registro desde el extracto lo recorre
 * recaudacion.cjs), y cuentas patrimoniales inventadas vinculadas a la cuenta puente y a los
 * ramos. Tesorería carga dos cobros del día y dos liquidaciones (una mal sumada primero), ve el
 * saldo de la cuenta puente y vincula las liquidaciones con la acreditación. Contaduría pasa los
 * cobros al libro diario. Se revisan la base, la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E ni vínculos de la cuenta puente. Al terminar
 * los borra y deja la configuración como estaba. Nunca apuntar a producción.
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
const BANCO = 'PRUEBA-E2E Banco Tarjetas';
const VISA = 'PRUEBA-E2E Visa';
const MASTER = 'PRUEBA-E2E Mastercard';
const CLAVES = "('puente:credito', 'puente:debito', 'ramo:inmuebles', 'ramo:comercio', 'ramo:varios')";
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
  const cobros = "SELECT id FROM bancos.cobro_tarjeta WHERE tarjeta LIKE 'PRUEBA-E2E%'";
  const asientos = `SELECT id FROM contabilidad.asiento WHERE cobro_tarjeta_id IN (${cobros})`;
  sql(`DELETE FROM contabilidad.asiento_linea WHERE asiento_id IN (${asientos})`);
  sql(`DELETE FROM contabilidad.asiento WHERE id IN (${asientos})`);
  sql(
    'UPDATE contabilidad.numerador_asiento n SET ultimo = COALESCE((SELECT max(numero) FROM contabilidad.asiento a ' +
      'WHERE a.ejercicio = n.ejercicio), 0)',
  );
  sql(`DELETE FROM bancos.cobro_tarjeta WHERE id IN (${cobros})`);
  sql(`DELETE FROM bancos.liquidacion_tarjeta WHERE cuenta_id IN (${cuentas})`);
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
      "(SELECT count(*) FROM bancos.cobro_tarjeta WHERE tarjeta LIKE 'PRUEBA-E2E%') + " +
      `(SELECT count(*) FROM bancos.vinculo_contable WHERE clave IN ${CLAVES})`,
  );
  if (ya !== '0') {
    throw new Error('La base ya tiene datos PRUEBA-E2E o vínculos de la cuenta puente: esta prueba no corre.');
  }
  // El saldo del puente se compara con totales exactos: el mes no tiene que traer otros cobros.
  const otros = sql(`SELECT count(*) FROM bancos.cobro_tarjeta WHERE NOT anulado`);
  const otras = sql(`SELECT count(*) FROM bancos.liquidacion_tarjeta WHERE NOT anulado`);
  if (otros !== '0' || otras !== '0') throw new Error('Ya hay cobros o liquidaciones de tarjeta: correr en una base vacía.');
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
      `(gen_random_uuid(), '${BANCO}', '640002/2', 'Tarjetas (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  // La acreditación de la procesadora, ya registrada como recaudación del canal de Mastercard.
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      'canal_id, anulado, motivo_anulacion, creado_por, creado_en) SELECT gen_random_uuid(), ' +
      `'${cuenta}', '${HOY}', 'recaudacion', 'ingreso', 1149.18, 'CR TC MASTER-ARGENCARD', '', 'manual', id, false, '', ` +
      "'PRUEBA-E2E', now() FROM bancos.canal WHERE nombre = 'Tarjeta Mastercard'",
  );
  // Cuentas patrimoniales inventadas y sus vínculos (la pantalla de vínculos la recorre diario.cjs).
  const ids = {};
  for (const [k, nombre] of [
    ['banco', 'Banco tarjetas'],
    ['credito', 'Tarjetas de crédito a cobrar'],
    ['debito', 'Tarjetas de débito a cobrar'],
    ['comision', 'Comisiones bancarias'],
    ['recurso', 'Contribución inmuebles'],
  ]) {
    ids[k] = sql(
      'INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), 'PRUEBA-E2E-${k}', 'PRUEBA-E2E ${nombre}', NULL, true, true, now(), 'PRUEBA-E2E') RETURNING id`,
    ).split('\n')[0];
  }
  const canal = sql("SELECT id FROM bancos.canal WHERE nombre = 'Tarjeta Mastercard'");
  const vinculos = [
    [`banco:${cuenta}`, ids.banco],
    ['puente:credito', ids.credito],
    ['puente:debito', ids.debito],
    ['ramo:inmuebles', ids.recurso],
    ['ramo:comercio', ids.recurso],
    ['ramo:varios', ids.recurso],
  ];
  const yaComision = sql(`SELECT count(*) FROM bancos.vinculo_contable WHERE clave = 'comision:${canal}'`);
  if (yaComision === '0') vinculos.push([`comision:${canal}`, ids.comision]);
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
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Tarjetas' }).click();
    await tes.getByRole('heading', { name: 'Tarjetas: cobros, liquidaciones y cuenta puente' }).waitFor();

    // --- Cobros del día, como en el parte ---
    for (const [tarjeta, clase, ramo, importe] of [
      [VISA, 'credito', 'inmuebles', '1.000,00'],
      [MASTER, 'debito', 'varios', '250'],
    ]) {
      const d = await abrir(tes, 'Cargar cobro del día', 'Cobro con tarjeta del día');
      await d.getByLabel('Tarjeta').fill(tarjeta);
      await d.getByLabel('Crédito o débito').selectOption(clase);
      await d.getByLabel('Ramo').selectOption(ramo);
      await d.getByLabel('Importe cobrado').fill(importe);
      await confirmar(tes, d, 'Cargar', 'Se cargó el cobro con tarjeta.');
    }
    const cobros = tes.getByRole('table', { name: 'Cobros con tarjeta' });
    await cobros.getByRole('cell', { name: `${VISA} crédito`, exact: true }).waitFor();
    await cobros.getByRole('cell', { name: `${MASTER} débito`, exact: true }).waitFor();
    assert.equal(sql("SELECT sum(importe) FROM bancos.cobro_tarjeta WHERE tarjeta LIKE 'PRUEBA-E2E%'"), '1250.00');
    ok('Tesorería carga los cobros con tarjeta del día por tarjeta y ramo');

    // --- Liquidación: el control de que cierre, y la carga ---
    let d = await abrir(tes, 'Cargar liquidación', 'Liquidación de la procesadora');
    await d.getByLabel('N.º de liquidación').fill('8755');
    await d.getByLabel('Tarjeta').fill(VISA);
    await d.getByLabel('Crédito o débito').selectOption('credito');
    await d.getByLabel('Fecha de operación').fill(HOY);
    await d.getByLabel('Fecha de pago').fill(HOY);
    await d.getByLabel('Cuenta donde acredita').selectOption({ label: `${BANCO} n.º 640002/2` });
    await d.getByLabel('Bruto').fill('1.000,00');
    await d.getByLabel('Arancel').fill('40');
    await d.getByLabel('IVA').fill('8,40');
    await d.getByLabel('Neto').fill('950,00');
    await d.getByText(/Bruto menos descuentos: \$\s?951,60 · no coincide con el neto/).waitFor();
    await d.getByRole('button', { name: 'Cargar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'No cierra' }).waitFor();
    await d.getByLabel('Neto').fill('951,60');
    assert.equal(await d.getByLabel('N.º de liquidación').inputValue(), '8755', 'el formulario no se vacía');
    await confirmar(tes, d, 'Cargar', 'Se cargó la liquidación.');
    d = await abrir(tes, 'Cargar liquidación', 'Liquidación de la procesadora');
    await d.getByLabel('N.º de liquidación').fill('144711');
    await d.getByLabel('Tarjeta').fill(MASTER);
    await d.getByLabel('Crédito o débito').selectOption('debito');
    await d.getByLabel('Fecha de operación').fill(HOY);
    await d.getByLabel('Fecha de pago').fill(HOY);
    await d.getByLabel('Cuenta donde acredita').selectOption({ label: `${BANCO} n.º 640002/2` });
    await d.getByLabel('Bruto').fill('200');
    await d.getByLabel('Arancel').fill('2');
    await d.getByLabel('IVA').fill('0,42');
    await d.getByLabel('Neto').fill('197,58');
    await confirmar(tes, d, 'Cargar', 'Se cargó la liquidación.');
    await tes.getByRole('heading', { name: 'Liquidaciones sin acreditación (2)' }).waitFor();
    ok('carga las liquidaciones; la que no cierra se rechaza sin perder lo escrito');

    // --- Cuenta puente: débito tiene 50 cobrados sin liquidar ---
    await tes.getByText(/Débito: pendiente al .*\s*\$\s?50,00/).waitFor();
    await tes.getByText(/Crédito: pendiente al .*\s*\$\s?0,00/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'tarjetas-puente.png'), fullPage: true });
    ok('el saldo de la cuenta puente muestra lo cobrado que falta liquidar');

    // --- Vincular las dos liquidaciones con la acreditación del banco ---
    for (const numero of ['8755', '144711']) {
      const boton = tes
        .getByRole('table', { name: 'Liquidaciones sin acreditación' })
        .getByRole('button', { name: new RegExp(`^Vincular acreditación.*${numero}`) });
      d = await abrir(tes, boton, `Acreditación de la liquidación n.º ${numero}`);
      await d.getByLabel('Acreditación').selectOption({ index: 1 });
      await confirmar(tes, d, 'Vincular', 'Se vinculó la liquidación con la acreditación del banco.');
    }
    await tes.getByRole('heading', { name: 'Liquidaciones sin acreditación (0)' }).waitFor();
    const pagadas = tes.getByRole('table', { name: 'Liquidaciones pagadas en el período' });
    assert.equal(await pagadas.getByText(/CR TC MASTER-ARGENCARD/).count(), 2);
    assert.equal(await pagadas.getByText(/falta vincular alguna/).count(), 0);
    assert.equal(
      sql(
        "SELECT m.bruto FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id " +
          `WHERE c.banco = '${BANCO}'`,
      ),
      '1200.00',
    );
    await tes.screenshot({ path: path.join(CAPTURAS, 'tarjetas-liquidaciones.png'), fullPage: true });
    ok('vincula las liquidaciones con la acreditación: el bruto de la acreditación sale de ellas');

    // --- Contaduría pasa los cobros al libro diario ---
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);
    await conta.goto(`${WEB}/contabilidad/desde-tesoreria?desde=${INICIO}&hasta=${HOY}`);
    const seccion = conta.getByRole('region', { name: /Cobros con tarjeta del/ });
    await seccion.getByText('Tarjetas de crédito a cobrar', { exact: false }).first().waitFor();
    await seccion.getByText('2 de 2 listos para pasar').waitFor();
    await seccion.getByRole('button', { name: 'Pasar al libro diario' }).click();
    await seccion.getByRole('status').filter({ hasText: 'Se pasaron 2 asientos al libro diario' }).waitFor();
    assert.equal(
      sql(
        "SELECT count(*) FROM contabilidad.asiento a JOIN bancos.cobro_tarjeta t ON t.id = a.cobro_tarjeta_id " +
          "WHERE t.tarjeta LIKE 'PRUEBA-E2E%' AND a.origen = 'tarjeta' AND NOT a.anulado",
      ),
      '2',
    );
    await conta.screenshot({ path: path.join(CAPTURAS, 'tarjetas-diario.png'), fullPage: true });
    await conta.goto(`${WEB}/tesoreria/tarjetas`);
    await conta.getByRole('table', { name: 'Cobros con tarjeta' }).getByText(/Asiento n\.º/).first().waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Cargar cobro del día' }).count(), 0, 'Contaduría no carga');
    ok('Contaduría pasa los cobros al libro diario y consulta Tarjetas sin poder operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${WEB}/tesoreria/tarjetas`);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'tarjetas-celular.png'), fullPage: true });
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
