/* Prueba de punta a punta de caja, bancos y conciliación bancaria, en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios de prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/bancos-caja.cjs
 *
 * Todo con datos ficticios marcados PRUEBA-E2E: una oficina de Tesorería de prueba (integrada por
 * hacienda.prueba), una de Contaduría (contador.prueba) y dos cuentas de banco inventadas.
 * Tesorería configura una caja y dos conceptos; abre el libro de las cuentas; registra una comisión y
 * una transferencia entre cuentas; abre la caja, cobra en efectivo y con cheque (y anula un recibo),
 * deposita en el banco y cierra con un faltante; después concilia la cuenta con un extracto pegado
 * (tres pares automáticos y los intereses registrados desde el renglón) y la cierra. Contaduría
 * consulta sin poder operar. Se revisan la base, la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra y deja la configuración
 * y la numeración de recibos como estaban. Para borrar usa psql: dentro del contenedor de la base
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
const ANIO = HOY.slice(0, 4);
const INICIO = `${HOY.slice(0, 7)}-01`;
const HOY_AR = `${HOY.slice(8, 10)}/${HOY.slice(5, 7)}/${ANIO}`;
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO_A = 'PRUEBA-E2E Banco San Juan';
const BANCO_B = 'PRUEBA-E2E BBVA';
const CUENTA_A = `${BANCO_A} n.º 600001/1`;
const CUENTA_B = `${BANCO_B} n.º 700002/2`;
const CAJA = 'PRUEBA-E2E Caja 1';
const CONCEPTOS = ['PRUEBA-E2E Tasa de comercio', 'PRUEBA-E2E Derecho de cementerio'];
const CAPTURAS = path.join(__dirname, 'resultados');
const CUENTAS_CONTABLES = [
  ['PRUEBA-E2E-1.1.1.02', 'Banco San Juan cta. cte.'],
  ['PRUEBA-E2E-1.1.1.03', 'BBVA cta. cte.'],
  ['PRUEBA-E2E-1.1.2', 'Valores a depositar'],
  ['PRUEBA-E2E-4.1', 'Intereses ganados'],
  ['PRUEBA-E2E-5.1', 'Gastos bancarios'],
];
const contable = (i) => `${CUENTAS_CONTABLES[i][0]} ${CUENTAS_CONTABLES[i][1]}`;
const PARTIDA_RECURSO = '10101010101 INMUEBLES VIGENTE';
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

let previo = null; // configuración y numeración antes de la prueba

function limpiar() {
  const cuentas = "SELECT id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'";
  const extractos = `SELECT id FROM bancos.extracto WHERE cuenta_id IN (${cuentas})`;
  const cajas = "SELECT id FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'";
  const sesiones = `SELECT id FROM caja.sesion WHERE caja_id IN (${cajas})`;
  sql(`DELETE FROM bancos.renglon WHERE extracto_id IN (${extractos})`);
  sql(`UPDATE bancos.movimiento SET grupo_id = NULL WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.grupo WHERE extracto_id IN (${extractos})`);
  sql(`DELETE FROM bancos.extracto_pendiente WHERE extracto_id IN (${extractos})`);
  sql(`DELETE FROM bancos.extracto WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.movimiento WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM bancos.libro WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM caja.cobro_linea WHERE cobro_id IN (SELECT id FROM caja.cobro WHERE caja_id IN (${cajas}))`);
  sql(`DELETE FROM caja.cobro WHERE caja_id IN (${cajas})`);
  sql(`DELETE FROM caja.deposito WHERE sesion_id IN (${sesiones})`);
  sql(`DELETE FROM caja.sesion WHERE caja_id IN (${cajas})`);
  sql("DELETE FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql(
    'DELETE FROM bancos.vinculo_contable WHERE cuenta_contable_id IN ' +
      "(SELECT id FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%') " +
      `OR clave IN (SELECT 'banco:' || id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%')`,
  );
  // Los vínculos de los tipos de movimiento vuelven a quedar exactamente como estaban.
  if (previo) sql("DELETE FROM bancos.vinculo_contable WHERE clave LIKE 'tipo:%'");
  sql("DELETE FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
  if (previo) {
    if (previo.vinculos !== '') {
      sql(
        'INSERT INTO bancos.vinculo_contable (clave, cuenta_contable_id, partida_codigo, actualizado_en, ' +
          `actualizado_por) VALUES ${previo.vinculos} ON CONFLICT (clave) DO NOTHING`,
      );
    }
    sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
    sql(`UPDATE gasto.configuracion SET oficina_contaduria = ${previo.contaduria} WHERE id = 1`);
    sql(`UPDATE bancos.configuracion SET tolerancia_dias = ${previo.tolerancia} WHERE id = 1`);
    sql(`DELETE FROM caja.numerador WHERE anio = ${ANIO}`);
    if (previo.recibo !== '') {
      sql(`INSERT INTO caja.numerador (tipo, anio, ultimo) VALUES ('recibo', ${ANIO}, ${previo.recibo})`);
    }
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM caja.caja WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM caja.concepto WHERE nombre LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre.');
  previo = {
    tesoreria: sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1"),
    contaduria: sql("SELECT coalesce(quote_literal(oficina_contaduria), 'NULL') FROM gasto.configuracion WHERE id = 1"),
    tolerancia: sql('SELECT tolerancia_dias FROM bancos.configuracion WHERE id = 1'),
    recibo: sql(`SELECT ultimo FROM caja.numerador WHERE tipo = 'recibo' AND anio = ${ANIO}`),
    // Vínculos de los tipos de movimiento: la prueba los cambia y al final se restauran.
    vinculos: sql(
      "SELECT coalesce(string_agg(format('(%L, %L, %L, %L, %L)', clave, cuenta_contable_id, partida_codigo, " +
        "actualizado_en, actualizado_por), ', '), '') FROM bancos.vinculo_contable WHERE clave LIKE 'tipo:%'",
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
  sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = '${OF.tesoreria[0]}' WHERE id = 1`);
  sql(`UPDATE gasto.configuracion SET oficina_contaduria = '${OF.conta[0]}' WHERE id = 1`);
  // Cuentas patrimoniales ficticias (no son las del municipio, que todavía no las cargó).
  sql(
    'INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, actualizado_en, ' +
      'actualizado_por) VALUES ' +
      CUENTAS_CONTABLES.map(([c, n]) => `(gen_random_uuid(), '${c}', '${n}', NULL, true, true, now(), 'PRUEBA-E2E')`).join(
        ', ',
      ),
  );
  // Cuentas ficticias (el alta de cuentas ya la recorre tesoreria.cjs).
  sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO_A}', '600001/1', 'Rentas generales (prueba)', true, now(), 'PRUEBA-E2E'), ` +
      `(gen_random_uuid(), '${BANCO_B}', '700002/2', '', true, now(), 'PRUEBA-E2E')`,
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
  // Si el botón se toca antes de que la página termine de cargar (hidratación), no abre nada:
  // se vuelve a tocar una vez.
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
    const conta = await nueva();
    await ingresar(conta, OF.conta[2], OF.conta[3]);

    // --- Configuración: caja, conceptos, tolerancia ---
    await tes.goto(`${WEB}/tesoreria`);
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Configuración' }).click();
    await tes.getByRole('heading', { name: 'Caja', exact: true }).waitFor();
    let d = await abrir(tes, 'Agregar caja', 'Nueva caja');
    await d.getByLabel('Nombre').fill(CAJA);
    await confirmar(tes, d, 'Guardar', 'Se agregó la caja.');
    for (const nombre of CONCEPTOS) {
      d = await abrir(tes, 'Agregar concepto', 'Nuevo concepto de cobro');
      await d.getByLabel('Nombre').fill(nombre);
      await confirmar(tes, d, 'Guardar', 'Se agregó el concepto.');
    }
    await tes.getByText(CONCEPTOS[1], { exact: true }).waitFor();
    const seccionConciliacion = tes.getByRole('region', { name: 'Conciliación bancaria' });
    d = await abrir(tes, 'Cambiar la tolerancia de la conciliación', 'Tolerancia de la conciliación');
    await d.getByLabel('Días').fill('3');
    await confirmar(tes, d, 'Guardar', 'Se guardó la tolerancia de la conciliación.');
    await seccionConciliacion.getByText('3 días').waitFor();
    ok('Tesorería carga una caja, dos conceptos de cobro y fija la tolerancia en 3 días');

    // --- Bancos: abrir los libros, comisión y transferencia ---
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Bancos' }).click();
    await tes.waitForURL(`${WEB}/tesoreria/bancos`);
    for (const [cuenta, saldo] of [
      [CUENTA_A, '100.000'],
      [CUENTA_B, '0'],
    ]) {
      d = await abrir(tes, `Abrir libro ${cuenta}`, `Saldo inicial: ${cuenta}`);
      await d.getByLabel('Fecha desde la que se lleva el libro').fill(INICIO);
      await d.getByLabel('Saldo según el banco').fill(saldo);
      await confirmar(tes, d, 'Guardar', 'Se guardó el saldo inicial');
    }
    d = await abrir(tes, 'Transferir entre cuentas', 'Transferencia entre cuentas del municipio');
    await d.getByLabel('Sale de').selectOption({ label: `${CUENTA_A} (Rentas generales (prueba))` });
    await d.getByLabel('Entra en').selectOption({ label: CUENTA_B });
    await d.getByLabel('Importe').fill('20.000');
    await d.getByLabel(/Comprobante/).fill('TR-E2E-1');
    await confirmar(tes, d, 'Registrar', 'Se registró la transferencia en el libro de las dos cuentas.');
    const tarjetaA = tes.getByRole('listitem').filter({ hasText: CUENTA_A });
    await tarjetaA.getByRole('link', { name: 'Ver libro banco' }).click();
    await tes.getByRole('heading', { name: `Libro banco: ${BANCO_A} n.º 600001/1` }).waitFor();
    d = await abrir(tes, 'Registrar movimiento', 'Nuevo movimiento del libro');
    await d.getByLabel('Tipo').selectOption({ label: 'Débito del banco (sale)' });
    await d.getByLabel('Importe').fill('1.500');
    await d.getByLabel('Concepto').fill('Comisión mantenimiento de cuenta');
    await confirmar(tes, d, 'Registrar', 'Se registró el movimiento en el libro.');
    // Agrupado por día (cerrado): se ve el saldo al cierre; «Expandir todo» muestra el libro completo.
    await tes.getByText('Saldo al cierre').first().waitFor();
    await tes.getByLabel(/^Expandir todo/).check();
    await tes.getByRole('row').filter({ hasText: 'Comisión mantenimiento de cuenta' }).filter({ hasText: '-$ 1.500,00' }).waitFor();
    // Al tocar el movimiento se ve su asiento contable (todavía propuesto).
    await tes.getByRole('button', { name: 'Comisión mantenimiento de cuenta', exact: true }).click();
    const ventanaAsiento = tes.getByRole('dialog', { name: 'Asiento contable' });
    await ventanaAsiento.getByText(/Asiento propuesto|no tiene asiento contable/).waitFor();
    await ventanaAsiento.getByRole('button', { name: 'Cerrar' }).click();
    // Descargas con el período y los filtros elegidos.
    for (const [nombre, tipo] of [['Descargar Excel', 'spreadsheetml'], ['Descargar PDF', 'application/pdf']]) {
      const href = await tes.getByRole('link', { name: nombre }).getAttribute('href');
      const resp = await tes.request.get(`${WEB}${href}`);
      assert.equal(resp.status(), 200, nombre);
      assert.ok(resp.headers()['content-type'].includes(tipo), nombre);
    }
    await tes.getByRole('row').filter({ hasText: 'TR-E2E-1' }).filter({ hasText: '-$ 20.000,00' }).waitFor();
    ok('Tesorería abre los libros (San Juan $ 100.000, BBVA $ 0), transfiere $ 20.000 y carga una comisión');

    // Un movimiento cargado por error se anula con motivo.
    d = await abrir(tes, 'Registrar movimiento', 'Nuevo movimiento del libro');
    await d.getByLabel('Tipo').selectOption({ label: 'Débito del banco (sale)' });
    await d.getByLabel('Importe').fill('99');
    await d.getByLabel('Concepto').fill('Cargado por error PRUEBA-E2E');
    await confirmar(tes, d, 'Registrar', 'Se registró el movimiento en el libro.');
    const fila = tes.getByRole('row').filter({ hasText: 'Cargado por error PRUEBA-E2E' });
    d = await abrir(tes, fila.getByRole('button', { name: /^Anular/ }), 'Anular movimiento');
    await d.getByLabel(/Motivo/).fill('Se cargó dos veces por error');
    await confirmar(tes, d, 'Anular', 'Se anuló el movimiento.');
    await fila.getByText('Anulado: Se cargó dos veces por error').waitFor();
    ok('un movimiento cargado por error se anula con motivo y queda tachado en el libro');

    // --- Caja: abrir, cobrar, anular, depositar y cerrar ---
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Caja' }).click();
    await tes.waitForURL(`${WEB}/tesoreria/caja`);
    d = await abrir(tes, `Abrir caja ${CAJA}`, `Abrir ${CAJA}`);
    await d.getByLabel('Efectivo de apertura').fill('5.000');
    await confirmar(tes, d, 'Abrir', 'Se abrió la caja.');
    await tes.getByRole('link', { name: 'Cobrar y cerrar' }).click();
    await tes.getByRole('heading', { name: 'Caja abierta' }).waitFor();
    const urlDia = tes.url();

    d = await abrir(tes, 'Nuevo cobro', 'Nuevo cobro');
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Contribuyente Uno');
    await d.getByLabel('Concepto 1').selectOption({ label: CONCEPTOS[0] });
    await d.locator('input[name="importe"]').nth(0).fill('10.000');
    await d.getByRole('button', { name: 'Agregar otro concepto' }).click();
    await d.getByLabel('Concepto 2').selectOption({ label: CONCEPTOS[1] });
    await d.locator('input[name="detalle"]').nth(1).fill('Nicho 12, año 2026');
    await d.locator('input[name="importe"]').nth(1).fill('2.000');
    await d.getByText('$ 12.000,00').waitFor();
    await confirmar(tes, d, 'Cobrar', 'Se registró el cobro con el recibo n.º');

    d = await abrir(tes, 'Nuevo cobro', 'Nuevo cobro');
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Contribuyente Dos');
    await d.getByLabel('Concepto 1').selectOption({ label: CONCEPTOS[0] });
    await d.locator('input[name="importe"]').fill('8.000');
    await d.getByLabel('Medio').selectOption('cheque');
    await d.getByLabel('Banco del cheque').fill('PRUEBA-E2E Banco Emisor');
    await d.getByLabel('Número del cheque').fill('12345678');
    await confirmar(tes, d, 'Cobrar', 'Se registró el cobro con el recibo n.º');

    d = await abrir(tes, 'Nuevo cobro', 'Nuevo cobro');
    await d.getByLabel('Quién paga').fill('PRUEBA-E2E Contribuyente Tres');
    await d.getByLabel('Concepto 1').selectOption({ label: CONCEPTOS[0] });
    await d.locator('input[name="importe"]').fill('500');
    await confirmar(tes, d, 'Cobrar', 'Se registró el cobro con el recibo n.º');
    const filaTres = tes.getByRole('row').filter({ hasText: 'PRUEBA-E2E Contribuyente Tres' });
    // El aviso del cobro anterior puede seguir en pantalla: se espera la fila del tercero.
    await filaTres.waitFor();
    const recibos = sql(
      "SELECT string_agg(c.numero::text, ',' ORDER BY c.numero) FROM caja.cobro c JOIN caja.caja j ON j.id = c.caja_id " +
        `WHERE j.nombre = '${CAJA}'`,
    )
      .split(',')
      .map((n) => `${n.padStart(6, '0')}/${ANIO}`);
    assert.equal(recibos.length, 3);
    d = await abrir(tes, filaTres.getByRole('button', { name: /^Anular/ }), `Anular recibo n.º ${recibos[2]}`);
    await d.getByLabel(/Motivo/).fill('Se cobró el concepto equivocado');
    await confirmar(tes, d, 'Anular', 'Se anuló el cobro.');
    await filaTres.getByText(/Anulado/).waitFor();
    ok(`Tesorería abre la caja con $ 5.000, cobra $ 12.000 en efectivo (2 conceptos) y $ 8.000 en cheque, y anula un recibo`);

    await tes.getByRole('link', { name: recibos[0], exact: true }).click();
    await tes.waitForURL(`${WEB}/tesoreria/caja/recibos/**`);
    await tes.getByText(`N.º ${recibos[0]}`).waitFor();
    await tes.getByText('PRUEBA-E2E Contribuyente Uno').waitFor();
    await tes.getByText('Nicho 12, año 2026').waitFor();
    await tes.getByRole('row', { name: /Total/ }).getByText('$ 12.000,00').waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'caja-recibo.png'), fullPage: true });
    ok('el recibo para imprimir muestra número, contribuyente, conceptos con detalle y total');

    await tes.goto(urlDia);
    d = await abrir(tes, 'Depositar en el banco', 'Depósito en una cuenta del municipio');
    await d.getByLabel('Cuenta').selectOption({ label: `${CUENTA_A} (Rentas generales (prueba))` });
    await d.getByLabel('N.º de boleta de depósito').fill('E2E-778');
    await d.getByLabel('Efectivo a depositar').fill('12.000');
    await d.getByText('PRUEBA-E2E Banco Emisor n.º 12345678').waitFor();
    await confirmar(tes, d, 'Registrar depósito', 'Se registró el depósito');
    d = await abrir(tes, 'Cerrar caja', `Cerrar ${CAJA}`);
    await d.getByText('tiene que haber $ 5.000,00').waitFor();
    await d.getByLabel('Efectivo contado').fill('4.900');
    await d.getByText('Faltan $ 100,00.').waitFor();
    await d.getByLabel('Motivo de la diferencia').fill('Faltante de cambio (prueba)');
    await confirmar(tes, d, 'Cerrar', 'Se cerró la caja.');
    await tes.getByRole('heading', { name: 'Parte diario de caja' }).waitFor();
    await tes.getByText('Faltante de cambio (prueba)').waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'caja-parte-diario.png'), fullPage: true });
    ok('deposita $ 12.000 + el cheque en el San Juan y cierra con un faltante de $ 100 y su motivo (parte diario)');

    // --- Conciliación ---
    await tes.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Conciliaciones' }).click();
    await tes.waitForURL(`${WEB}/tesoreria/conciliaciones`);
    d = await abrir(tes, 'Nueva conciliación', 'Nueva conciliación');
    await d.getByLabel('Cuenta').selectOption({ label: CUENTA_A });
    await d.getByLabel('Desde').fill(INICIO);
    await d.getByLabel('Hasta').fill(HOY);
    await d.getByLabel('Saldo inicial del extracto').fill('100.000');
    await d.getByLabel('Saldo final del extracto').fill('98.750');
    await confirmar(tes, d, 'Crear', 'Se creó la conciliación.');
    // La cuenta sigue en la lista, se puede elegir y dice qué tiene en curso.
    // Cada banco tiene su pestaña, y adentro cada cuenta su lista.
    const bancos = tes.getByRole('navigation', { name: 'Bancos' });
    await bancos.getByRole('link', { name: `${BANCO_A} (1 en curso)`, exact: true }).click();
    const deLaCuenta = tes.getByRole('region', { name: CUENTA_A });
    await deLaCuenta.getByRole('link').waitFor();
    assert.equal(await tes.getByRole('region', { name: CUENTA_B }).count(), 0, 'la del otro banco va en su pestaña');
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliaciones-por-banco.png'), fullPage: true });
    await bancos.getByRole('link', { name: `${BANCO_B} (0 en curso)`, exact: true }).click();
    await tes.getByRole('region', { name: CUENTA_B }).getByText('No tiene conciliaciones en curso.').waitFor();
    await bancos.getByRole('link', { name: `${BANCO_A} (1 en curso)`, exact: true }).click();
    await deLaCuenta.getByRole('link').waitFor();
    ok('las conciliaciones van en una pestaña por banco');
    d = await abrir(tes, 'Nueva conciliación', 'Nueva conciliación');
    const opcion = d.getByLabel('Cuenta').locator('option').filter({ hasText: CUENTA_A });
    assert.equal(await opcion.isDisabled(), false);
    assert.match(await opcion.textContent(), /\(en curso: .+\)$/);
    assert.equal(await d.getByLabel('Cuenta').locator('option').filter({ hasText: CUENTA_B }).count(), 1);
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('la cuenta con una conciliación en curso sigue en la lista y dice qué período tiene');
    await deLaCuenta.getByRole('link').click();
    await tes.getByRole('heading', { name: 'Conciliación bancaria', exact: true }).waitFor();
    // Por defecto se ven solo los renglones sin conciliar: esta prueba revisa también los conciliados.
    await tes.goto(`${tes.url().split('?')[0]}?estado=todos`);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    // Como lo manda el banco: encabezado con los datos de la cuenta, columna Saldo y pie. El
    // depósito de la caja ($ 12.000 + el cheque de $ 8.000) el banco lo acredita en dos renglones.
    await d.locator('textarea[name="texto"]').fill(
      [
        'BANCO DE PRUEBA - EXTRACTO',
        'TITULAR;PRUEBA-E2E',
        `SALDO_INICIAL;100000,00`,
        '',
        'FECHA;CONCEPTO;COMPROBANTE;IMPORTE;SALDO',
        `${HOY_AR};TRANSF CTA PROPIA;TR-E2E-1;-20.000,00;80.000,00`,
        `${HOY_AR};COMISION MANT CTA;;-1.500,00;78.500,00`,
        `${HOY_AR};DEPOSITO EFECTIVO;0000E2E-778;12.000,00;90.500,00`,
        `${HOY_AR};ACREDITACION CHEQUE 12345678;;8.000,00;98.500,00`,
        `${HOY_AR};INTERESES;;250,00;98.750,00`,
        'SALDO_FINAL;98750,00',
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 5 renglón(es) del extracto.');
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', 'Se conciliaron 4 renglón(es)');
    await tes
      .getByRole('row')
      .filter({ hasText: 'ACREDITACION CHEQUE' })
      .getByText('Conciliado (automático) junto con otros 1 renglón(es)')
      .waitFor();
    // Se deshace el grupo y se vuelve a armar a mano.
    d = await abrir(
      tes,
      tes.getByRole('row').filter({ hasText: 'ACREDITACION CHEQUE' }).getByRole('button', { name: /^Desconciliar/ }),
      'Desconciliar renglón',
    );
    await confirmar(tes, d, 'Desconciliar', 'Se desconcilió el renglón.');
    d = await abrir(tes, 'Conciliar en grupo', 'Conciliar en grupo');
    await d.getByRole('checkbox', { name: /DEPOSITO EFECTIVO/ }).check();
    await d.getByRole('checkbox', { name: /ACREDITACION CHEQUE/ }).check();
    await d.getByRole('checkbox', { name: /Depósito de PRUEBA-E2E Caja 1/ }).check();
    await d.getByText('Suman lo mismo.').waitFor();
    await confirmar(tes, d, 'Conciliar', 'Se concilió el grupo.');
    await tes
      .getByRole('row')
      .filter({ hasText: 'ACREDITACION CHEQUE' })
      .getByText('Conciliado junto con otros 1 renglón(es)')
      .waitFor();
    const intereses = tes.getByRole('row').filter({ hasText: 'INTERESES' });
    await intereses.getByText('Sin conciliar: no está en el libro').waitFor();
    d = await abrir(tes, intereses.getByRole('button', { name: /^Registrar en el libro/ }), 'Registrar en el libro');
    assert.equal(await d.getByLabel('Tipo').inputValue(), 'credito_bancario', 'sugiere el tipo por el concepto');
    await confirmar(tes, d, 'Registrar', 'Se registró en el libro y quedó conciliado.');
    await tes.getByText('El libro y el banco coinciden.').waitFor();
    d = await abrir(tes, 'Cerrar conciliación', 'Cerrar conciliación');
    await confirmar(tes, d, 'Cerrar', 'Se cerró la conciliación.');
    await tes.getByText(/Cerrada el/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliacion-cerrada.png'), fullPage: true });
    const urlConciliacion = tes.url();
    await tes.getByText('Saldo según el extracto').first().waitFor();
    ok(
      'concilia el San Juan: pega el extracto con encabezado y saldos, concilia solo 4 renglones (el depósito en dos ' +
        'partes, agrupado; se deshace y se rearma a mano), registra los intereses con el tipo sugerido y la cierra',
    );

    const enBase = sql(
      "SELECT (SELECT string_agg(m.tipo || ':' || m.importe, ',' ORDER BY m.tipo, m.importe) FROM bancos.movimiento m " +
        "JOIN tesoreria.cuenta c ON c.id = m.cuenta_id WHERE c.banco = '" +
        BANCO_A +
        "' AND NOT m.anulado) || '/' || (SELECT count(*) FROM bancos.renglon r JOIN bancos.extracto e ON e.id = r.extracto_id " +
        "JOIN tesoreria.cuenta c ON c.id = e.cuenta_id WHERE c.banco = '" +
        BANCO_A +
        "' AND r.grupo_id IS NOT NULL) || '/' || (SELECT e.saldo_libro || ':' || e.cerrado FROM bancos.extracto e " +
        "JOIN tesoreria.cuenta c ON c.id = e.cuenta_id WHERE c.banco = '" +
        BANCO_A +
        "') || '/' || (SELECT s.efectivo_contado || ':' || s.diferencia FROM caja.sesion s JOIN caja.caja j ON j.id = s.caja_id " +
        `WHERE j.nombre = '${CAJA}')`,
    );
    assert.equal(
      enBase,
      'credito_bancario:250.00,debito_bancario:1500.00,deposito:20000.00,transferencia_salida:20000.00/5/98750.00:true/4900.00:-100.00',
    );
    ok('en la base: 4 movimientos vigentes en el San Juan, 5 renglones conciliados, saldo $ 98.750 y la caja con -$ 100');

    // --- Contaduría consulta sin operar ---
    await conta.goto(`${WEB}/tesoreria/bancos`);
    await conta.getByText(`Conciliada hasta el ${HOY_AR}.`).waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Transferir entre cuentas' }).count(), 0);
    await conta.goto(urlConciliacion);
    await conta.getByText('El libro y el banco coinciden.').waitFor();
    await conta.goto(`${WEB}/tesoreria/conciliaciones`);
    await conta.getByRole('heading', { name: 'Conciliaciones bancarias' }).waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Nueva conciliación' }).count(), 0);
    await conta.goto(`${WEB}/tesoreria/caja`);
    await conta.getByText('Abren, cobran y cierran los integrantes de la oficina de Tesorería.').waitFor();
    assert.equal(await conta.getByRole('button', { name: /^Abrir caja/ }).count(), 0);
    const respuesta = await conta.request.get(`${WEB}/tesoreria/caja`);
    assert.equal(respuesta.status(), 200);
    ok('Contaduría ve bancos, la conciliación cerrada y la caja, sin botones para operar');

    // --- Contaduría vincula las cuentas contables y la conciliación propone los asientos ---
    await conta.goto(`${urlConciliacion}${urlConciliacion.includes('?') ? '&' : '?'}vista=asientos`);
    const asientos = conta.getByRole('region', { name: 'Asientos propuestos' });
    await asientos.getByText(/^Falta vincular la cuenta contable de:/).waitFor();
    await conta.goto(`${WEB}/tesoreria/configuracion`);
    d = await abrir(conta, 'Vincular cuentas contables', 'Cuentas contables de bancos, movimientos y retenciones');
    for (const [que, i] of [
      [CUENTA_A, 0],
      [CUENTA_B, 1],
      ['Depósito', 2],
      ['Débito del banco', 4],
    ]) {
      await d.getByLabel(que, { exact: true }).selectOption({ label: contable(i) });
    }
    // Un ingreso contra una partida de recursos (cargadas en la migración 0017).
    await d.getByLabel('Crédito del banco', { exact: true }).selectOption({ label: PARTIDA_RECURSO });
    await confirmar(conta, d, 'Guardar', 'Se guardaron las cuentas contables (5 cambios).');
    await conta
      .getByRole('region', { name: 'Cuentas contables' })
      .getByText(contable(4), { exact: true })
      .waitFor();
    await conta.getByRole('region', { name: 'Cuentas contables' }).getByText(PARTIDA_RECURSO, { exact: true }).waitFor();
    await conta.goto(`${urlConciliacion}${urlConciliacion.includes('?') ? '&' : '?'}vista=asientos`);
    await asientos.getByText(contable(4), { exact: true }).waitFor();
    assert.equal(await asientos.getByText(/^Falta vincular/).count(), 0, 'no falta ningún vínculo');
    const debito = asientos.getByRole('rowgroup').filter({ hasText: 'Débito del banco' });
    assert.deepEqual(
      (await debito.getByRole('row').allInnerTexts()).slice(1).map((t) => t.replace(/\s+/g, ' ').trim()),
      [`${contable(4)} $ 1.500,00`, `${contable(0)} $ 1.500,00`],
    );
    await asientos.getByText(contable(1), { exact: true }).waitFor(); // la transferencia al BBVA
    await conta.screenshot({ path: path.join(CAPTURAS, 'asientos-propuestos.png'), fullPage: true });
    ok('Contaduría vincula cuentas patrimoniales y una partida de recursos; la conciliación muestra los asientos completos');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    for (const [url, nombre] of [
      [urlConciliacion, 'conciliacion'],
      [urlDia, 'caja'],
      [`${WEB}/tesoreria/bancos`, 'bancos'],
    ]) {
      await m.goto(url);
      await m.waitForLoadState('networkidle');
      const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 1, `${nombre}: la página no se desborda en celular (sobra ${ancho}px)`);
      await m.screenshot({ path: path.join(CAPTURAS, `${nombre}-celular.png`), fullPage: true });
    }
    ok('vista en celular sin desbordes (conciliación, caja y bancos)');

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
