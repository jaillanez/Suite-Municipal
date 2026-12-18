/* Prueba de punta a punta de los colectores, en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/colectores.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficinas de Tesorería (hacienda.prueba) y Contaduría
 * (contador.prueba), una cuenta de banco inventada con su libro, y cuentas patrimoniales
 * inventadas vinculadas al efectivo de colectores y a los ramos. Tesorería da de alta un colector
 * con su porcentaje, carga una rendición en efectivo y otra depositada en el banco (que crea el
 * ingreso en el libro banco), ve la comisión del período y anula la depositada. Contaduría pasa la
 * rendición en efectivo al libro diario. Se revisan la base, la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E ni vínculos de colectores o ramos. Al
 * terminar los borra y deja la configuración como estaba. Nunca apuntar a producción.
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
const BANCO = 'PRUEBA-E2E Banco Colectores';
const COLECTOR = 'PRUEBA-E2E Colector';
const NUMERO = '99956';
const CLAVES = "('colector:efectivo', 'ramo:inmuebles', 'ramo:comercio', 'ramo:varios')";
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
  const colectores = "SELECT id FROM bancos.colector WHERE nombre LIKE 'PRUEBA-E2E%'";
  const rendiciones = `SELECT id FROM bancos.rendicion_colector WHERE colector_id IN (${colectores})`;
  const asientos =
    `SELECT id FROM contabilidad.asiento WHERE rendicion_colector_id IN (${rendiciones}) ` +
    `OR movimiento_id IN (SELECT id FROM bancos.movimiento WHERE cuenta_id IN (${cuentas}))`;
  sql(`DELETE FROM contabilidad.asiento_linea WHERE asiento_id IN (${asientos})`);
  sql(`DELETE FROM contabilidad.asiento WHERE id IN (${asientos})`);
  sql(
    'UPDATE contabilidad.numerador_asiento n SET ultimo = COALESCE((SELECT max(numero) FROM contabilidad.asiento a ' +
      'WHERE a.ejercicio = n.ejercicio), 0)',
  );
  sql(`DELETE FROM bancos.rendicion_colector WHERE id IN (${rendiciones})`);
  sql(`DELETE FROM bancos.colector WHERE id IN (${colectores})`);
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
      `(SELECT count(*) FROM bancos.colector WHERE nombre LIKE 'PRUEBA-E2E%' OR numero = ${NUMERO}) + ` +
      `(SELECT count(*) FROM bancos.vinculo_contable WHERE clave IN ${CLAVES})`,
  );
  if (ya !== '0') {
    throw new Error('La base ya tiene datos PRUEBA-E2E o vínculos de colectores o ramos: esta prueba no corre.');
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
      `(gen_random_uuid(), '${BANCO}', '640003/3', 'Colectores (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const ids = {};
  for (const [k, nombre] of [
    ['efectivo', 'Efectivo'],
    ['recurso', 'Contribución inmuebles'],
  ]) {
    ids[k] = sql(
      'INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), 'PRUEBA-E2E-${k}', 'PRUEBA-E2E ${nombre}', NULL, true, true, now(), 'PRUEBA-E2E') RETURNING id`,
    ).split('\n')[0];
  }
  const vinculos = [
    ['colector:efectivo', ids.efectivo],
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
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Colectores' }).click();
    await tes.getByRole('heading', { name: 'Colectores: rendiciones y comisión' }).waitFor();

    // --- Sin colectores: no se ofrece cargar una rendición, se indica agregar uno ---
    if (sql('SELECT count(*) FROM bancos.colector WHERE activo') === '0') {
      await tes.getByText('Para cargar una rendición, primero agregá el colector').waitFor();
      assert.equal(await tes.getByRole('button', { name: 'Cargar rendición' }).count(), 0, 'sin colectores no hay botón');
      ok('sin colectores no aparece «Cargar rendición» y se indica agregar uno primero');
    }

    // --- Alta del colector, con el porcentaje de su informe ---
    let d = await abrir(tes, 'Agregar colector', 'Nuevo colector');
    await d.getByLabel('N.º de colector').fill(NUMERO);
    await d.getByLabel('Nombre y apellido').fill(COLECTOR);
    await d.getByLabel('Porcentaje').fill('150');
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'de 0 a 100' }).waitFor();
    assert.equal(await d.getByLabel('Nombre y apellido').inputValue(), COLECTOR, 'el formulario no se vacía');
    await d.getByLabel('Porcentaje').fill('10');
    await confirmar(tes, d, 'Guardar', 'Se guardó el colector.');
    await tes.getByText(`n.º ${NUMERO} ${COLECTOR} · 10 %`).waitFor();
    ok('Tesorería da de alta el colector; un porcentaje fuera de rango se rechaza sin perder lo escrito');

    // --- Rendición en efectivo: muestra la comisión antes de guardar ---
    d = await abrir(tes, 'Cargar rendición', 'Rendición de colector');
    await d.getByLabel('Colector').selectOption({ label: `n.º ${NUMERO} ${COLECTOR} (10 %)` });
    await d.getByLabel('Ramo').selectOption('inmuebles');
    await d.getByLabel('Cómo entregó lo cobrado').selectOption('efectivo');
    assert.equal(await d.getByLabel('Cuenta donde depositó o transfirió').count(), 0, 'sin cuenta para efectivo');
    await d.getByLabel('Importe cobrado').fill('116.318,24');
    await d.getByText(/Le corresponden al colector \$\s?11\.631,82/).waitFor();
    await confirmar(tes, d, 'Cargar', 'Se cargó la rendición del colector.');
    ok('carga una rendición en efectivo y ve la comisión del colector (10 % de 116.318,24 = 11.631,82)');

    // --- Rendición depositada: crea el ingreso en el libro banco ---
    d = await abrir(tes, 'Cargar rendición', 'Rendición de colector');
    await d.getByLabel('Colector').selectOption({ label: `n.º ${NUMERO} ${COLECTOR} (10 %)` });
    await d.getByLabel('Ramo').selectOption('comercio');
    await d.getByLabel('Cómo entregó lo cobrado').selectOption('banco');
    await d.getByLabel('Cuenta donde depositó o transfirió').selectOption({ label: `${BANCO} n.º 640003/3` });
    await d.getByLabel('Importe cobrado').fill('500');
    await confirmar(tes, d, 'Cargar', 'Se cargó la rendición del colector.');
    assert.equal(
      sql(
        "SELECT m.tipo || ' ' || m.importe FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id " +
          `WHERE c.banco = '${BANCO}'`,
      ),
      'colector 500.00',
    );
    ok('la rendición depositada crea el ingreso en el libro banco de la cuenta');

    // --- Comisión del período ---
    const tabla = tes.getByRole('table', { name: 'Comisión por colector' });
    const fila = tabla.getByRole('row', { name: new RegExp(COLECTOR) });
    await fila.getByRole('cell', { name: /116\.818,24/ }).waitFor();
    await fila.getByRole('cell', { name: /11\.681,82/ }).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'colectores.png'), fullPage: true });
    ok('la comisión del período suma lo cobrado y lo que le corresponde al colector');

    // --- Anular la depositada: también se anula su ingreso del libro banco ---
    const boton = tes
      .getByRole('table', { name: 'Rendiciones de colectores' })
      .getByRole('button', { name: /^Anular.*500,00/ });
    d = await abrir(tes, boton, 'Anular rendición de colector');
    await d.getByLabel('Motivo (10 caracteres o más)').fill('PRUEBA-E2E cargada en la cuenta equivocada');
    await confirmar(tes, d, 'Anular', 'Se anuló la rendición.');
    await fila.getByRole('cell', { name: /11\.631,82/ }).waitFor();
    assert.equal(
      sql(
        'SELECT m.anulado FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id ' +
          `WHERE c.banco = '${BANCO}'`,
      ),
      't',
    );
    ok('anula la rendición depositada: deja de sumar comisión y se anula su ingreso del libro banco');

    // --- Contaduría pasa la rendición en efectivo al libro diario ---
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);
    await conta.goto(`${WEB}/contabilidad/desde-tesoreria?desde=${INICIO}&hasta=${HOY}`);
    const seccion = conta.getByRole('region', { name: /Rendiciones de colectores del/ });
    await seccion.getByText('PRUEBA-E2E Efectivo', { exact: false }).first().waitFor();
    await seccion.getByText(/1 de 1 listos? para pasar/).waitFor();
    await seccion.getByRole('button', { name: 'Pasar al libro diario' }).click();
    await seccion.getByRole('status').filter({ hasText: 'Se pasaron 1 asientos al libro diario' }).waitFor();
    assert.equal(
      sql(
        'SELECT count(*) FROM contabilidad.asiento a JOIN bancos.rendicion_colector r ON r.id = a.rendicion_colector_id ' +
          "JOIN bancos.colector c ON c.id = r.colector_id WHERE c.nombre LIKE 'PRUEBA-E2E%' AND a.origen = 'colector' " +
          'AND NOT a.anulado',
      ),
      '1',
    );
    await conta.screenshot({ path: path.join(CAPTURAS, 'colectores-diario.png'), fullPage: true });
    await conta.goto(`${WEB}/tesoreria/colectores`);
    await conta.getByRole('table', { name: 'Rendiciones de colectores' }).getByText(/Asiento n\.º/).first().waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Cargar rendición' }).count(), 0, 'Contaduría no carga');
    assert.equal(await conta.getByRole('button', { name: 'Agregar colector' }).count(), 0, 'Contaduría no edita');
    ok('Contaduría pasa la rendición al libro diario y consulta Colectores sin poder operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${WEB}/tesoreria/colectores`);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'colectores-celular.png'), fullPage: true });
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
