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
  sql("DELETE FROM bancos.correo_mensaje WHERE message_id = 'subida:prueba-e2e-liq'");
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

/** Un PDF mínimo válido, de una hoja con un texto. */
function pdfFicticio(texto) {
  const dibujo = `BT /F1 20 Tf 60 760 Td (${texto}) Tj ET`;
  const objetos = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${dibujo.length} >>\nstream\n${dibujo}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ];
  let salida = '%PDF-1.4\n';
  const lugares = objetos.map((o, i) => {
    const lugar = salida.length;
    salida += `${i + 1} 0 obj\n${o}\nendobj\n`;
    return `${String(lugar).padStart(10, '0')} 00000 n \n`;
  });
  const xref = salida.length;
  salida += `xref\n0 6\n0000000000 65535 f \n${lugares.join('')}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(salida, 'latin1');
}

let idExtracto = '';

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%') + " +
      "(SELECT count(*) FROM bancos.canal WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre.');
  // Una liquidación del canal con un PDF ficticio, para verla en «Ver el día». El tipo es genérico,
  // como lo declaran los correos de algunas empresas.
  const pdf = pdfFicticio('PRUEBA-E2E Liquidacion ficticia').toString('hex');
  sql(
    'INSERT INTO bancos.correo_mensaje (id, message_id, uid, carpeta, remitente, asunto, recibido_en, texto, ' +
      "omitidos, estado, nota, leido_en) VALUES (gen_random_uuid(), 'subida:prueba-e2e-liq', 0, 'Subida a mano', " +
      `'PRUEBA-E2E', 'Liquidación ${CANAL}: liq-e2e.pdf', now(), '', '', 'pendiente', '', now())`,
  );
  sql(
    'INSERT INTO bancos.correo_adjunto (id, mensaje_id, nombre, tipo, tamanio, contenido) SELECT gen_random_uuid(), ' +
      "id, 'liq-e2e.pdf', 'application/octet-stream', " +
      `${pdf.length / 2}, decode('${pdf}', 'hex') FROM bancos.correo_mensaje ` +
      "WHERE message_id = 'subida:prueba-e2e-liq'",
  );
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
      `actualizado_en, actualizado_por) VALUES (gen_random_uuid(), '${CANAL}', 'PRUEBA CR CANAL', '', '', 'bruto', 99, ` +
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
    // Dos parecidos al mismo renglón del banco: el automático no elige; la pista sí.
    ['PRUEBA TRANSF ANA GOMEZ', '600.30'],
    ['PRUEBA TRANSF ANA GOMEZ BIS', '599.80'],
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
      `creado_en) VALUES (gen_random_uuid(), '${cuenta}', '${INICIO}', '${HOY}', 0, 2370.00, false, ` +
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
    const url = `${WEB}/tesoreria/conciliaciones/${idExtracto}`;
    await tes.goto(url);
    d = await abrir(tes, 'Pegar o subir renglones', 'Cargar renglones del extracto');
    await d.locator('textarea[name="texto"]').fill(
      [
        'FECHA;CONCEPTO;IMPORTE;SALDO',
        `${HOY_AR};CR POR DEBIN PRUEBA JUAN;1.000,00;1.000,00`,
        `${HOY_AR};CR PRUEBA CR CANAL LOTE A;450,00;1.450,00`,
        `${HOY_AR};CR PRUEBA CR CANAL LOTE B;320,00;1.770,00`,
        `${HOY_AR};CR POR DEBIN PRUEBA ANA;600,00;2.370,00`,
      ].join('\n'),
    );
    await confirmar(tes, d, 'Cargar', 'Se cargaron 4 renglón(es) del extracto.');
    assert.equal(
      await tes.getByRole('button', { name: /^Registrar recaudación/ }).count(),
      0,
      'con el libro del sistema anterior no se ofrece registrar la recaudación (la duplicaría)',
    );
    assert.equal(await tes.getByText(/Cargada por/).count(), 0, 'sin la leyenda de quién la cargó');
    await tes.getByRole('heading', { name: 'Extracto bancario (4)' }).waitFor();
    await tes.getByRole('link', { name: 'Libro banco (5)' }).waitFor();
    // Por día: sin «Expandir todo» el día se abre con su flecha.
    await tes.getByLabel(/Expandir todo/).uncheck();
    const juan = tes.locator('section[aria-labelledby="t-renglones"]').getByRole('cell', { name: /^CR POR DEBIN PRUEBA JUAN/ });
    assert.equal(await juan.isVisible(), false, 'el día empieza cerrado');
    await tes.getByRole('button', { name: new RegExp(`^${HOY_AR.replace(/\//g, '\\/')} \\(4 movimientos\\)`) }).click();
    await juan.waitFor();
    await tes.getByLabel(/Expandir todo/).check();
    ok('pantalla simple: sin leyendas de más, sin «Registrar recaudación» y con las dos listas');

    // Un solo botón hace todo lo seguro: acá, la pareja casi igual de Juan con su ajuste.
    d = await abrir(tes, 'Conciliar automáticamente', 'Conciliar automáticamente');
    await confirmar(tes, d, 'Conciliar', 'Se conciliaron 1 renglón(es) (entre ellos, 1 pareja(s) casi iguales con su ajuste)');
    assert.equal(
      sql(
        "SELECT tipo || ':' || importe FROM bancos.movimiento m JOIN tesoreria.cuenta c ON c.id = m.cuenta_id " +
          `WHERE c.banco = '${BANCO}' AND m.tipo LIKE 'ajuste%'`,
      ),
      'ajuste_egreso:0.40',
    );
    ok('«Conciliar automáticamente» concilia la pareja casi igual y deja el ajuste de 40 centavos');

    // Pistas: lo parecido del libro (Ana) y lo del canal ese día.
    await tes.getByText(/Parecido en el libro: .* PRUEBA TRANSF ANA GOMEZ BIS .*diferencia\s*\$\s?0,20/).waitFor();
    await tes.getByText(/PRUEBA-E2E Canal por mes el .*: banco \$\s?770,00 \(2 lote\(s\)\), libro \$\s?800,00/).first().waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliacion-pistas.png'), fullPage: true });
    d = await abrir(tes, tes.getByRole('button', { name: 'Conciliar con ajuste CR POR DEBIN PRUEBA ANA' }), 'Conciliar con ajuste');
    await confirmar(tes, d, 'Conciliar', 'Se concilió con un ajuste por la diferencia.');
    assert.equal(await tes.getByLabel('Fecha desde').inputValue(), INICIO.split('-').reverse().join('/'), 'las fechas arrancan con el período');
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${CANAL} del ${HOY_AR}` }), `${CANAL}: ${HOY_AR}`);
    // Nada suma exacto: no marca nada solo y ofrece la más cercana (320 contra 300).
    assert.equal(await d.locator('input[name="renglon_dia"]:checked').count(), 0, 'sin fundamento no se marca');
    await d.getByText(/La combinación más cercana queda a \$\s?20,00, pero puede ser casualidad/).waitFor();
    await d.getByRole('button', { name: 'Marcar la más cercana' }).click();
    await d.getByText(/Diferencia \(libro − banco\): -\s?\$\s?20,00|Diferencia \(libro − banco\): \$\s?-20,00/).waitFor();
    await tes.screenshot({ path: path.join(CAPTURAS, 'ver-el-dia-propuesta.png') });
    await d.getByRole('button', { name: 'Marcar todo lo del día' }).click();
    // La liquidación se ve en su propia ventana; al cerrarla sigue la conciliación con lo marcado.
    await d.getByRole('checkbox', { name: /PRUEBA CR CANAL LOTE B/ }).uncheck();
    await d.getByRole('button', { name: 'Ver liq-e2e.pdf' }).click();
    const previa = tes.getByRole('dialog', { name: 'liq-e2e.pdf' });
    const marco = previa.locator('iframe[title="Liquidación: liq-e2e.pdf"]');
    await marco.waitFor();
    const archivo = await tes.request.get(new URL(await marco.getAttribute('src'), WEB).toString());
    assert.equal(archivo.status(), 200);
    assert.ok(archivo.headers()['content-disposition'].startsWith('inline;'), 'el PDF se muestra, no se baja');
    assert.equal(archivo.headers()['x-frame-options'], 'SAMEORIGIN', 'se puede mostrar en un marco del sitio');
    assert.equal(archivo.headers()['content-type'], 'application/pdf');
    await previa.getByRole('link', { name: 'Abrir en otra pestaña' }).waitFor();
    await tes.waitForTimeout(1500);
    await tes.screenshot({ path: path.join(CAPTURAS, 'liquidacion-vista-previa.png') });
    await previa.getByRole('button', { name: 'Cerrar', exact: true }).click();
    await previa.waitFor({ state: 'hidden' });
    // Con Escape se cierra solo la vista previa, no la conciliación.
    await d.getByRole('button', { name: 'Ver liq-e2e.pdf' }).click();
    await previa.waitFor();
    await tes.keyboard.press('Escape');
    await previa.waitFor({ state: 'hidden' });
    assert.ok(await d.isVisible(), 'la conciliación sigue abierta');
    assert.equal(await d.getByRole('checkbox', { name: /PRUEBA CR CANAL LOTE B/ }).isChecked(), false, 'no se pierde lo marcado');
    await d.getByRole('checkbox', { name: /PRUEBA CR CANAL LOTE B/ }).check();
    // Todo lo del día: 2 lotes (770) contra 2 cobros (800).
    await d.getByText('Diferencia (libro − banco): $').waitFor();
    await d.getByRole('checkbox', { name: /PRUEBA CR CANAL LOTE B/ }).uncheck();
    await d.getByRole('checkbox', { name: /PRUEBA LIBRO CANAL dia 2/ }).uncheck();
    await d.getByText(/Diferencia \(libro − banco\): \$\s?50,00/).waitFor();
    await confirmar(tes, d, 'Conciliar los marcados', `Se concilió ${CANAL}: 1 lote(s) del banco con 1 cobro(s) del libro.`);
    // El aviso sale un instante antes que la lista nueva: «Ver el día» pasa del lote A, ya
    // conciliado, al B. Abrirlo desde el renglón viejo lo cierra cuando ese renglón se va.
    await tes.getByRole('row', { name: /PRUEBA CR CANAL LOTE A/ }).waitFor({ state: 'detached' });
    d = await abrir(tes, tes.getByRole('button', { name: `Ver el día ${CANAL} del ${HOY_AR}` }), `${CANAL}: ${HOY_AR}`);
    await d.getByRole('button', { name: 'Marcar todo lo del día' }).click();
    await confirmar(tes, d, 'Conciliar los marcados', `Se concilió ${CANAL}: 1 lote(s) del banco con 1 cobro(s) del libro.`);
    await tes.getByText('El libro y el banco coinciden.').waitFor();
    ok('desde las pistas se concilia la pareja parecida y, en «Ver el día», el canal lote por lote; el libro y el banco coinciden');

    d = await abrir(tes, 'Cerrar conciliación', 'Cerrar conciliación');
    await confirmar(tes, d, 'Cerrar', 'Se cerró la conciliación.');
    assert.equal(sql(`SELECT diferencias_canal FROM bancos.extracto WHERE id = '${idExtracto}'`), '30.00');
    await tes.screenshot({ path: path.join(CAPTURAS, 'conciliacion-canal-cerrada.png'), fullPage: true });
    ok('la conciliación cierra (queda en el libro el otro movimiento de Ana como pendiente)');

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
