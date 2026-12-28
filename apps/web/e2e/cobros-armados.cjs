/* Prueba de punta a punta: cobros armados con varios depósitos, anulaciones y cobros repetidos.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/cobros-armados.cjs
 *
 * Datos ficticios marcados PRUEBA-E2E: una cuenta inventada con su libro «del sistema anterior», un
 * cobro que el banco acreditó en tres depósitos (dos de antes del libro, que vienen en un PDF), el
 * mismo cobro cargado otra vez y un pago con su anulación.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra y deja la
 * configuración como estaba. Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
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
// El libro empieza el mes pasado; hay un depósito del anterior, que viene en el PDF.
const dia = (meses, d) => {
  const x = new Date(Date.UTC(Number(HOY.slice(0, 4)), Number(HOY.slice(5, 7)) - 1 + meses, d));
  return x.toISOString().slice(0, 10);
};
const ar = (iso) => iso.split('-').reverse().join('/');
const INICIO = dia(-1, 1);
const FIN = dia(0, 0);
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const BANCO = 'PRUEBA-E2E Banco Armados';
const EMPRESA = 'PRUEBA-E2E Empresa';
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
  sql(`DELETE FROM bancos.deposito_anterior WHERE cuenta_id IN (${cuentas})`);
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
    'INSERT INTO bancos.canal (id, nombre, frases_credito, frases_comision, frases_libro, acredita, tasas_comision, ' +
      `orden, activo, actualizado_en, actualizado_por) VALUES (gen_random_uuid(), '${EMPRESA}', 'PRUEBA CR EMPRESA', ` +
      "'', 'PRUEBA LIBRO EMPRESA', 'bruto', '1,15; 2,15', 98, true, now(), 'PRUEBA-E2E')",
  );
  const cuenta = sql(
    'INSERT INTO tesoreria.cuenta (id, banco, numero, denominacion, activa, actualizado_en, actualizado_por) VALUES ' +
      `(gen_random_uuid(), '${BANCO}', '999/1', 'Conciliación (prueba)', true, now(), 'PRUEBA-E2E') RETURNING id`,
  ).split('\n')[0];
  sql(
    'INSERT INTO bancos.libro (cuenta_id, fecha_inicio, saldo_inicial, actualizado_en, actualizado_por) ' +
      `VALUES ('${cuenta}', '${INICIO}', 0, now(), 'PRUEBA-E2E')`,
  );
  const movs = [
    [dia(-1, 12), 'PRUEBA LIBRO EMPRESA', '1944461.20', 'ingreso', '10196'],
    [dia(-1, 12), 'PRUEBA LIBRO EMPRESA', '1944461.20', 'ingreso', '10197'],
    [dia(-1, 12), 'Transferencia a Cta. · PRUEBA PROVEEDOR · Exp. 99992025', '123886.36', 'egreso', '247'],
    [dia(-1, 13), 'DEBITOS VARIOS · Anul.Transferencia a Cta. · Exp. 99992025', '123886.36', 'ingreso', '247'],
    [dia(-1, 20), 'PRUEBA LIBRO EMPRESA', '88000.00', 'ingreso', '10201'],
  ]
    .map(
      ([fecha, concepto, importe, sentido, comprobante]) =>
        `(gen_random_uuid(), '${cuenta}', '${fecha}', '${sentido}_anterior', '${sentido}', ${importe}, ` +
        `'${concepto}', '${comprobante}', 'importado', false, '', 'PRUEBA-E2E', now())`,
    )
    .join(', ');
  sql(
    'INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, concepto, comprobante, origen, ' +
      `anulado, motivo_anulacion, creado_por, creado_en) VALUES ${movs}`,
  );
  idExtracto = sql(
    'INSERT INTO bancos.extracto (id, cuenta_id, desde, hasta, saldo_inicial, saldo_final, cerrado, creado_por, ' +
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${FIN}', 1393229.79, 2032461.26, false, ` +
      "'PRUEBA-E2E', now()) RETURNING id",
  ).split('\n')[0];
}

/** Un resumen mínimo en PDF, con la forma del que baja el Banco San Juan. */
function resumenAnterior() {
  const corta = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
  const d = corta(new Date(Date.parse(`${dia(-1, 9)}T00:00:00Z`) - 28 * 86400000).toISOString().slice(0, 10));
  const mov = (concepto, credito, saldo) =>
    `  ${d}     ${concepto.padEnd(60)}${''.padStart(14)}${credito.padStart(20)}${saldo.padStart(20)}`;
  const lineas = [
    `${'Hoja: 1'.padStart(147)}`,
    '',
    `       PRUEBA MUNICIPALIDAD${''.padEnd(45)}Periodo del ${corta(dia(-2, 1))} al ${corta(dia(-1, 0))}`,
    `       CALLE FALSA 123${''.padEnd(50)}RESUMEN QUINCENAL: CUENTA CORRIENTE`,
    '',
    ' MOVIMIENTOS DE CUENTA CORRIENTE:  999/1-018',
    '   Fecha                                     Concepto                    Debito              Credito                Saldo',
    `${''.padEnd(15)}SALDO DEL PERIODO ANTERIOR${''.padEnd(60)}0,00`,
    mov('PRUEBA CR EMPRESA NRO.0000000001', '1.372.347,99', '1.372.347,99'),
    mov('PRUEBA CR EMPRESA NRO.0000000002', '20.881,80', '1.393.229,79'),
    `   >>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-018${''.padEnd(50)}1.393.229,79`,
  ];
  const flujo = `BT /F1 6 Tf 8 TL 10 800 Td ${lineas.map((x) => `(${x.replace(/[\\()]/g, '\\$&')}) Tj T*`).join(' ')} ET`;
  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',
    `<< /Length ${flujo.length} >>\nstream\n${flujo}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>',
  ];
  let salida = '%PDF-1.4\n';
  const posiciones = objetos.map((o, i) => {
    const p = salida.length;
    salida += `${i + 1} 0 obj\n${o}\nendobj\n`;
    return p;
  });
  const xref = salida.length;
  salida += `xref\n0 6\n0000000000 65535 f \n${posiciones.map((p) => `${String(p).padStart(10, '0')} 00000 n \n`).join('')}`;
  return Buffer.from(`${salida}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`, 'latin1');
}

/** Un .xlsx mínimo (ZIP sin comprimir), con textos y números. */
function planillaPrueba(filas) {
  const m = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  const r = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const celda = (v, i, j) => {
    const ref = `${'ABCDEFGH'[j]}${i + 1}`;
    return typeof v === 'number' ? `<c r="${ref}"><v>${v}</v></c>` : `<c r="${ref}" t="inlineStr"><is><t>${v}</t></is></c>`;
  };
  const archivos = {
    'xl/workbook.xml': `<workbook xmlns="${m}" xmlns:r="${r}"><sheets><sheet name="Hoja1" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    'xl/_rels/workbook.xml.rels':
      '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
      '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>',
    'xl/worksheets/sheet1.xml': `<worksheet xmlns="${m}"><sheetData>${filas
      .map((f, i) => `<row r="${i + 1}">${f.map((v, j) => celda(v, i, j)).join('')}</row>`)
      .join('')}</sheetData></worksheet>`,
  };
  const partes = [];
  const indice = [];
  let posicion = 0;
  for (const [nombre, texto] of Object.entries(archivos)) {
    const n = Buffer.from(nombre);
    const datos = Buffer.from(texto);
    const comun = Buffer.alloc(26);
    comun.writeUInt16LE(20, 0);
    comun.writeUInt32LE(zlib.crc32(datos), 10);
    comun.writeUInt32LE(datos.length, 14);
    comun.writeUInt32LE(datos.length, 18);
    comun.writeUInt16LE(n.length, 22);
    const local = Buffer.concat([Buffer.from('PK\x03\x04', 'latin1'), comun, n, datos]);
    const fin = Buffer.alloc(14);
    fin.writeUInt32LE(posicion, 10);
    indice.push(Buffer.concat([Buffer.from('PK\x01\x02\x14\x00', 'latin1'), comun, fin, n]));
    partes.push(local);
    posicion += local.length;
  }
  const central = Buffer.concat(indice);
  const cierre = Buffer.alloc(22);
  cierre.write('PK\x05\x06', 0, 'latin1');
  cierre.writeUInt16LE(indice.length, 8);
  cierre.writeUInt16LE(indice.length, 10);
  cierre.writeUInt32LE(central.length, 12);
  cierre.writeUInt32LE(posicion, 16);
  return Buffer.concat([...partes, central, cierre]);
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
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}`;
    await tes.goto(url);
    let d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;COMPROBANTE;IMPORTE',
        `${ar(dia(-1, 9))};PRUEBA CR EMPRESA;11;551231,47`,
        `${ar(dia(-1, 20))};PRUEBA CR EMPRESA;12;60000,00`,
        `${ar(dia(-1, 21))};PRUEBA CR EMPRESA;13;28000,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 3 renglón(es) del extracto.');

    // --- Los nombres que usa el municipio ---
    await tes.getByRole('link', { name: 'Extracto bancario (3)' }).waitFor();
    await tes.getByRole('link', { name: 'Libro banco (5)' }).waitFor();
    await tes.getByRole('heading', { name: 'Extracto bancario (3)' }).waitFor();
    ok('las pestañas se llaman «Extracto bancario» y «Libro banco»');

    // --- El extracto anterior al comienzo del libro ---
    const armados = tes.getByRole('region', { name: /^Cobros armados/ });
    d = await abrir(tes, 'Subir el extracto anterior', 'Subir el extracto anterior al comienzo del libro');
    await d.locator('input[type="file"]').setInputFiles({
      name: 'resumen-prueba.pdf',
      mimeType: 'application/pdf',
      buffer: resumenAnterior(),
    });
    await confirmar(tes, d, 'Subir', 'Se tomaron 2 depósito(s) del extracto anterior.');
    const cobro = armados.getByRole('listitem', { name: /^Cobro de .* por \$\s?1\.944\.461,20$/ });
    await cobro.waitFor();
    assert.equal(await cobro.getByText('antes del comienzo del libro').count(), 2);
    await cobro.getByText(/Diferencia de -?\$\s?-?0,06 por redondeo/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'cobros-armados.png'), fullPage: true });
    ok('con el extracto anterior arma el cobro con sus tres depósitos');

    // --- El renglón del depósito dice de qué cobro es parte ---
    const fila = tes.getByRole('row', { name: /Comprobante 11/ });
    await fila.getByText('Sin conciliar: es parte de un cobro del libro').waitFor();
    await fila.getByText(/por \$\s?1\.944\.461,20, junto con otros 2 depósitos por \$\s?1\.393\.229,79/).waitFor();
    await fila.getByRole('button', { name: /^Conciliar con ese cobro/ }).waitFor();
    await fila.screenshot({ path: path.join(CAPTURAS, 'cobros-renglon.png') });
    ok('el renglón del banco dice de qué cobro es parte y deja conciliarlo ahí');

    // --- Registrar en el libro avisa ---
    d = await abrir(tes, fila.getByRole('button', { name: /^Registrar en el libro/ }), 'Registrar en el libro');
    await d.getByRole('alert').filter({ hasText: /ya está dentro del cobro del .* por \$\s?1\.944\.461,20/ }).waitFor();
    assert.equal(await d.getByLabel(/no es parte de ese cobro/).getAttribute('required') !== null, true);
    await tes.screenshot({ path: path.join(CAPTURAS, 'cobros-armados-aviso.png') });
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('«Registrar en el libro» avisa que el depósito ya está dentro de un cobro');

    // --- Con la planilla: el cobro en tres depósitos, uno con un error de tipeo ---
    d = await abrir(tes, 'Conciliar con planilla', 'Conciliar con una planilla');
    const previa = new Date(Date.parse(`${dia(-1, 9)}T00:00:00Z`) - 28 * 86400000).toISOString().slice(0, 10);
    await d.locator('input[type="file"]').setInputFiles({
      name: 'cobros-prueba.xlsx',
      mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      buffer: planillaPrueba([
        ['contable', 'extracto'],
        [ar(dia(-1, 12)), ar(dia(-1, 9)), 551231.77],
        [ar(dia(-1, 12)), ar(previa), 1372347.99],
        [ar(dia(-1, 12)), ar(previa), 20881.8],
        [ar(dia(-1, 12)), ar(previa), 15.5],
      ]),
    });
    await d.getByRole('button', { name: 'Revisar', exact: true }).click();
    await d.getByRole('heading', { name: 'Cobros que coinciden (1)' }).waitFor();
    await d.getByText(/la planilla dice \$\s?551\.231,77 y el banco, \$\s?551\.231,47/).waitFor();
    await d.getByText(/por \$\s?15,50 no está entre los del banco/).waitFor();
    await d.getByText('3 depósitos').click();
    await tes.screenshot({ path: path.join(CAPTURAS, 'planilla-revisar.png') });
    await confirmar(tes, d, 'Conciliar 1 cobro', 'Se concilió 1 cobro de la planilla con sus depósitos.');
    await cobro.waitFor({ state: 'detached' });
    ok('con la planilla se revisa y se concilia sin agregar nada al libro');
    await tes.getByText('Cobros con varios depósitos (').first().click();
    d = await abrir(
      tes,
      tes.getByRole('listitem').filter({ hasText: '551.231,47' }).getByRole('button', { name: /^Deshacer/ }),
      'Deshacer',
    );
    await confirmar(tes, d, 'Deshacer', 'Se deshizo');
    await cobro.waitFor();
    ok('lo conciliado con la planilla se puede deshacer');

    // --- Conciliar el cobro ---
    d = await abrir(tes, cobro.getByRole('button', { name: /^Conciliar/ }), 'Conciliar el cobro con sus depósitos');
    await confirmar(tes, d, 'Conciliar', 'Se concilió el cobro con sus depósitos.');
    await cobro.waitFor({ state: 'detached' });
    await tes.getByRole('link', { name: 'Libro banco (4)' }).waitFor();
    ok('se concilia con un botón');

    // --- La anulación, sola ---
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', /Se conciliaron 1 pago\(s\) del libro con su anulación/);
    await tes.getByText('Pagos del libro con su anulación (1)').click();
    await tes.getByText(/Anul\.Transferencia a Cta\./).filter({ visible: true }).waitFor();
    ok('el automático concilia el pago con su anulación');

    // --- El repetido ---
    await tes.getByRole('link', { name: /^Libro banco/ }).click();
    await tes.getByText(/Puede estar cargado dos veces: hay otro igual en el libro: .*10196/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'cobros-repetido.png'), fullPage: true });
    d = await abrir(tes, tes.getByRole('button', { name: /^Cargado dos veces/ }), 'Cargado dos veces');
    await confirmar(tes, d, 'Pasar a Diferencias', 'Quedó en Tesorería → Diferencias');
    await tes.goto(`${WEB}/tesoreria/diferencias`);
    await tes.getByText(/Cobro cargado dos veces ·/).waitFor();
    await tes.getByRole('checkbox', { name: new RegExp(`^Marcar ${EMPRESA} del`) }).check();
    d = await abrir(tes, 'Pasar al libro', 'Pasar al libro');
    await d.getByText(/Se agrega al libro un egreso de \$\s?1\.944\.461,20/).waitFor();
    await d.getByText(/contrapartida del cobro cargado dos veces/).waitFor();
    await d.getByLabel(/contrapartida no está en el libro/).check();
    await tes.screenshot({ path: path.join(CAPTURAS, 'cobros-contrapartida.png') });
    await confirmar(tes, d, 'Pasar al libro', 'Se agregó 1 movimiento al libro.');
    assert.equal(
      sql(
        "SELECT m.sentido || ' ' || m.importe FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id " +
          `WHERE c.banco = '${BANCO}' AND m.origen = 'extracto' AND NOT m.anulado`,
      ),
      'egreso 1944461.20',
    );
    ok('el repetido pasa a Diferencias y desde ahí se hace la contrapartida');

    await tes.goto(url);
    await tes.getByText('El libro y el banco coinciden.').waitFor();
    ok('la conciliación cierra: el libro y el banco coinciden');

    await tes.getByText('Cobros con varios depósitos (').first().click();
    d = await abrir(
      tes,
      tes.getByRole('listitem').filter({ hasText: '551.231,47' }).getByRole('button', { name: /^Deshacer/ }),
      'Deshacer',
    );
    await confirmar(tes, d, 'Deshacer', 'Se deshizo');
    await cobro.waitFor();
    ok('se puede deshacer y vuelve a proponerse');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(url);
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
