/* Prueba de punta a punta: parejas casi iguales y un canal conciliado por el total del mes.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/conciliacion-canal.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: oficina de Tesorería (hacienda.prueba), una cuenta de banco
 * inventada con su libro (una transferencia cargada con 40 centavos de más y dos cobros diarios
 * de un canal) y una conciliación abierta. Tesorería configura cómo figura el canal en el libro,
 * pega el extracto, concilia la pareja casi igual (con su ajuste) y el canal por el total del mes,
 * y cierra con la diferencia en el resultado. Se revisan la base, la vista en celular y la consola.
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
const BANCO = 'PRUEBA-E2E Banco Casi Iguales';
const CANAL = 'PRUEBA-E2E Canal por mes';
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
  // El canal se crea con el extracto; cómo figura en el libro se carga por pantalla.
  sql(
    'INSERT INTO bancos.canal (id, nombre, frases_credito, frases_comision, frases_libro, acredita, orden, activo, ' +
      `actualizado_en, actualizado_por) VALUES (gen_random_uuid(), '${CANAL}', 'PRUEBA CR CANAL', '', '', 'neto', 99, ` +
      "true, now(), 'PRUEBA-E2E')",
  );
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '640002/1', 'Conciliación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const movs = [
    ['PRUEBA TRANSF JUAN PEREZ', '1000.40'],
    ['PRUEBA LIBRO CANAL dia 1', '500.00'],
    ['PRUEBA LIBRO CANAL dia 2', '300.00'],
  ]
    .map(
      ([concepto, importe]) =>
        `(gen_random_uuid(), '${cuenta}', '${HOY}', 'transferencia_recibida', 'ingreso', ${importe}, ` +
        `'${concepto}', '', 'importado', false, '', 'PRUEBA-E2E', now())`,
    )
    .join(', ');
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      `anulado, motivo_anulacion, creado_por, creado_en) VALUES ${movs}`,
  );
  idExtracto = sql(
    'INSERT INTO bancos.extracto (id, cuenta_id, desde, hasta, saldo_inicial, saldo_final, cerrado, creado_por, ' +
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 1770.00, false, ` +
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
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const tes = await nueva();
    await ingresar(tes, OF.tesoreria[2], OF.tesoreria[3]);

    // --- Configuración: la tolerancia y cómo figura el canal en el libro ---
    await tes.goto(`${WEB}/tesoreria/configuracion`);
    await tes.getByText(/diferencia de hasta\s*\$\s?1,00/).waitFor();
    const seccion = tes.getByRole('region', { name: 'Canales de recaudación' });
    await seccion.getByRole('cell', { name: 'PLUS PAGO; PLUS PAGOS', exact: true }).waitFor();
    let d = await abrir(tes, seccion.getByRole('button', { name: `Editar el canal ${CANAL}` }), `Canal: ${CANAL}`);
    await d.getByLabel(/Cómo figura el cobro en el libro banco/).fill('PRUEBA LIBRO CANAL');
    await confirmar(tes, d, 'Guardar', 'Se guardó el canal de recaudación.');
    assert.equal(sql(`SELECT frases_libro FROM bancos.canal WHERE nombre = '${CANAL}'`), 'PRUEBA LIBRO CANAL');
    ok('Configuración muestra la tolerancia de importe y guarda cómo figura el canal en el libro');

    // --- Conciliación ---
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}?estado=todos`;
    await tes.goto(url);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;IMPORTE;SALDO',
        `${HOY_AR};CR POR DEBIN PRUEBA JUAN;1.000,00;1.000,00`,
        `${HOY_AR};CR PRUEBA CR CANAL LOTE A;450,00;1.450,00`,
        `${HOY_AR};CR PRUEBA CR CANAL LOTE B;320,00;1.770,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 3 renglón(es) del extracto.');
    assert.equal(
      await tes.getByRole('button', { name: /^Registrar recaudación/ }).count(),
      0,
      'con el libro del sistema anterior no se ofrece registrar la recaudación (la duplicaría)',
    );
    ok('con el libro del sistema anterior no aparece «Registrar recaudación»');

    d = await abrir(tes, 'Casi iguales (1)', 'Conciliar las parejas casi iguales');
    await d.getByText('PRUEBA TRANSF JUAN PEREZ').waitFor();
    await d.getByRole('cell', { name: /-\s?\$\s?0,40/ }).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliacion-casi-iguales.png'), fullPage: true });
    await confirmar(tes, d, 'Conciliar 1', 'Se conciliaron 1 pareja(s), cada una con su ajuste en el libro.');
    assert.equal(
      sql(
        "SELECT tipo || ':' || importe FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id " +
          `WHERE c.banco = '${BANCO}' AND m.tipo LIKE 'ajuste%'`,
      ),
      'ajuste_egreso:0.40',
    );
    ok('la pareja casi igual se ve, se concilia y deja un ajuste de 40 centavos en el libro');

    const canales = tes.getByRole('region', { name: 'Cobros por canal: conciliar por el total del mes' });
    await canales.getByRole('cell', { name: CANAL, exact: true }).waitFor();
    await canales.getByText(/cobrado y todavía no acreditado/).waitFor();
    d = await abrir(
      tes,
      canales.getByRole('button', { name: `Conciliar el mes ${CANAL}` }),
      `${CANAL}: conciliar por el total del mes`,
    );
    await confirmar(tes, d, 'Conciliar', `Se concilió ${CANAL} por el total del mes (2 renglón(es) del banco).`);
    await tes.getByText(`por el total del mes de ${CANAL}`).first().waitFor();
    await tes.getByText('− Diferencia de los cobros por canal (libro − banco)').waitFor();
    await tes.getByText('El libro y el banco coinciden.').waitFor();
    ok('el canal se concilia por el total del mes y la diferencia de $ 30 entra en el resultado');

    d = await abrir(tes, 'Cerrar conciliación', 'Cerrar conciliación');
    await confirmar(tes, d, 'Cerrar', 'Se cerró la conciliación.');
    assert.equal(sql(`SELECT diferencias_canal FROM bancos.extracto WHERE id = '${idExtracto}'`), '30.00');
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliacion-canal-cerrada.png'), fullPage: true });
    ok('la conciliación cierra y guarda la diferencia de los canales');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(url);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la conciliación no se desborda en celular (sobra ${ancho}px)`);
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
