/* Prueba de punta a punta de la firma electrónica y de «Verificar integridad», en un navegador real.
 *
 * Requiere los servicios de desarrollo (API :8000, frontend :3000, Keycloak con mesa.prueba,
 * compras.prueba y contador.prueba). Usa Playwright (ver docs/desarrollo.md).
 *
 *   E2E_DB_URL=postgresql://municipal_migrator:...@localhost:5433/municipal node apps/web/e2e/firma.cjs
 *
 * Con datos ficticios (oficinas PRBA/PRBB, expediente 99902-ZZZ-2026): Compras crea su clave de
 * firma, firma una nota (la clave equivocada se rechaza), verifica la integridad; Mesa de Entradas
 * hace obligatoria la firma; quien no tiene clave ve el aviso; Mesa de Entradas borra una clave.
 * Solo corre si no hay datos de prueba ni firma obligatoria; al terminar borra todo y deja la firma
 * opcional. Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const crypto = require('node:crypto');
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

const IDENT = '99902-ZZZ-2026';
const SIN_TIPO = '99903-ZZZ-2026';
const COMPRAS = 'PRUEBA-E2E Compras';
const CONTADURIA = 'PRUEBA-E2E Contaduría';
const TRAMITE = 'PRUEBA-E2E Trámite';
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

function limpiar() {
  sql("DELETE FROM expedientes.clave_firma WHERE email IN ('compras.prueba@rivadavia.test', 'contador.prueba@rivadavia.test')");
  sql('UPDATE expedientes.configuracion SET firma_obligatoria = false');
  const sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  sql(`DELETE FROM expedientes.expediente_vinculo WHERE expediente_id IN (${sub}) OR vinculado_id IN (${sub})`);
  sql("UPDATE expedientes.expediente SET agregado_a = NULL WHERE letra = 'ZZZ'");
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql(
    "DELETE FROM expedientes.flujo_flecha WHERE flujo_id IN (SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU')",
  );
  sql(
    "DELETE FROM expedientes.flujo_paso WHERE flujo_id IN (SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU')",
  );
  sql("DELETE FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU'");
  sql("DELETE FROM expedientes.tipo_tramite WHERE codigo = 'PRBFLU'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
}

function preparar() {
  const ahora = "now(), 'prueba e2e'";
  sql(
    `INSERT INTO expedientes.oficina (codigo, nombre, letra, activa, actualizado_en, actualizado_por) VALUES ` +
      `('PRBA', '${COMPRAS}', 'PRBA', true, ${ahora}), ('PRBB', '${CONTADURIA}', 'PRBB', true, ${ahora})`,
  );
  sql(
    `INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ` +
      `('${crypto.randomUUID()}', 'PRBA', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, ${ahora}), ` +
      `('${crypto.randomUUID()}', 'PRBB', 'contador.prueba@rivadavia.test', 'Contadora De Prueba', true, ${ahora})`,
  );
  sql(`INSERT INTO expedientes.tipo_tramite VALUES ('PRBFLU', '${TRAMITE}', true, ${ahora})`);
  const flujo = crypto.randomUUID();
  sql(`INSERT INTO expedientes.flujo VALUES ('${flujo}', 'PRBFLU', 1, ${ahora})`);
  const pasosFlujo = [
    [null, 'Nota de pedido', [{ requisito: 'actuacion' }]],
    ['PRBB', 'Da el OK', [{ requisito: 'aprobacion', oficina: 'PRBB' }]],
    ['PRBA', 'Cierre', [{ requisito: 'actuacion' }]],
  ];
  pasosFlujo.forEach(([oficina, tarea, req], i) => {
    sql(
      `INSERT INTO expedientes.flujo_paso VALUES ('${flujo}', ${i + 1}, ${oficina ? `'${oficina}'` : 'NULL'}, ` +
        `'${tarea}', '${JSON.stringify(req)}'::jsonb)`,
    );
  });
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

async function recibir(pagina, url) {
  await pagina.goto(url);
  await pagina.getByRole('button', { name: 'Recibir expediente' }).click();
  await confirmar(
    pagina,
    pagina.getByRole('dialog', { name: /Recibir el expediente/ }),
    'Confirmar recepción',
    'Recibiste el expediente',
  );
}

async function actuar(pagina, boton, texto) {
  await pagina.getByRole('button', { name: boton, exact: true }).click();
  const d = pagina.getByRole('dialog', { name: boton });
  await d.getByLabel('Texto', { exact: true }).fill(texto);
  await confirmar(pagina, d, 'Agregar', 'Se agregó la actuación al expediente.');
}

async function darPase(pagina, oficina) {
  await pagina.getByRole('button', { name: `Dar pase a ${oficina}` }).click();
  const d = pagina.getByRole('dialog', { name: 'Dar pase a otra oficina' });
  const opciones = await d.getByLabel('Pasar a').locator('option:not([disabled])').allTextContents();
  assert.deepEqual(opciones, [oficina], 'el pase solo ofrece la oficina que sigue en el recorrido');
  await d.getByLabel('Providencia').fill(`Pasen las presentes actuaciones a ${oficina}.`);
  await confirmar(pagina, d, 'Dar pase', 'Se dio el pase.');
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM expedientes.tipo_tramite WHERE codigo = 'PRBFLU') + " +
      "(SELECT count(*) FROM expedientes.clave_firma WHERE email IN ('compras.prueba@rivadavia.test', 'contador.prueba@rivadavia.test')) + " +
      "(SELECT count(*) FROM expedientes.configuracion WHERE firma_obligatoria)",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba o la firma obligatoria: esta prueba no corre para no tocarlos.');
  }
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async () => {
    const ctx = await navegador.newContext({ locale: 'es-AR', acceptDownloads: true });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    let d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99902');
    await d.getByLabel('Letra').fill('zzz');
    await d.getByLabel('Año').fill('2026');
    await d.getByLabel('Fecha de la carátula').fill('2026-12-01');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Asunto').fill('Firma de prueba PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const url = mesa.url().split('?')[0];
    ok(`registra ${IDENT}`);

    // --- Compras crea su clave de firma (con el botón de mostrar) ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(`${WEB}/expedientes`);
    await compras.getByRole('navigation', { name: 'Secciones de expedientes' }).getByRole('link', { name: 'Mi clave de firma' }).click();
    await compras.waitForURL(`${WEB}/expedientes/firma`);
    await compras.getByText('Todavía no creaste tu clave de firma.').waitFor();
    await compras.getByRole('button', { name: 'Crear mi clave de firma' }).click();
    d = compras.getByRole('dialog', { name: 'Crear mi clave de firma' });
    const campo = d.getByLabel('Clave de firma', { exact: true });
    await campo.fill('Firma-Compras-1');
    assert.equal(await campo.getAttribute('type'), 'password');
    await d.getByRole('button', { name: 'Mostrar la clave' }).first().click();
    assert.equal(await campo.getAttribute('type'), 'text', 'el botón muestra lo escrito');
    await d.getByLabel('Repetila').fill('Firma-Compras-1');
    await confirmar(compras, d, 'Guardar', 'Listo: tu clave de firma quedó guardada.');
    await compras.getByText('Ya tenés tu clave de firma.').waitFor();
    ok('Compras crea su clave de firma; el campo tiene botón para mostrarla');

    // --- Firma una actuación: con clave equivocada no sale ---
    await compras.goto(url);
    await compras.getByRole('button', { name: 'Agregar la nota inicial' }).click();
    d = compras.getByRole('dialog', { name: 'Agregar la nota inicial' });
    await d.getByLabel('Texto', { exact: true }).fill('Nota firmada de prueba (PRUEBA-E2E).');
    await d.getByLabel('Clave de firma').fill('equivocada');
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'La clave de firma no es correcta.' }).waitFor();
    await d.getByLabel('Clave de firma').fill('Firma-Compras-1');
    await confirmar(compras, d, 'Agregar', 'Se agregó la actuación al expediente.');
    await compras.getByText('Firmada electrónicamente por Compras De Prueba').waitFor();
    await compras.getByText(/Huella [0-9a-f]{8}/).waitFor();
    ok('firma la nota con su clave (la equivocada se rechaza); se ve «Firmada electrónicamente» y la huella');

    await compras.getByRole('button', { name: 'Verificar integridad' }).click();
    d = compras.getByRole('dialog', { name: 'Verificar la integridad del expediente' });
    await confirmar(compras, d, 'Verificar', 'Integridad verificada: la actuación y sus archivos');
    ok('«Verificar integridad» confirma que no se tocó nada');

    const [descarga] = await Promise.all([
      compras.waitForEvent('download'),
      compras.getByRole('link', { name: 'Descargar expediente completo (PDF)' }).click(),
    ]);
    assert.match(descarga.suggestedFilename(), /^expediente-\d+-[A-Z]+-\d{4}\.pdf$/);
    const bytes = fs.readFileSync(await descarga.path());
    assert.equal(bytes.subarray(0, 5).toString(), '%PDF-', 'la descarga es un PDF');
    ok('descarga el expediente completo en un PDF');

    // --- Mesa de Entradas lo marca como reservado ---
    await mesa.goto(url);
    await mesa.getByRole('button', { name: 'Marcar como reservado' }).click();
    const dRes = mesa.getByRole('dialog', { name: 'Marcar el expediente como reservado' });
    await dRes.getByLabel('Motivo').fill('Sumario de prueba (PRUEBA-E2E).');
    await confirmar(mesa, dRes, 'Marcar como reservado', 'El expediente quedó reservado.');
    await mesa.getByRole('note').filter({ hasText: 'Expediente reservado.' }).waitFor();
    await compras.goto(url);
    await compras.getByText('Motivo: Sumario de prueba (PRUEBA-E2E).', { exact: false }).waitFor();
    await mesa.getByRole('button', { name: 'Quitar la reserva' }).click();
    const dQuitar = mesa.getByRole('dialog', { name: 'Quitar la reserva del expediente' });
    await dQuitar.getByLabel('Motivo').fill('Terminó el sumario de prueba.');
    await confirmar(mesa, dQuitar, 'Quitar la reserva', 'Se quitó la reserva del expediente.');
    ok('Mesa de Entradas lo marca como reservado con motivo (la oficina lo sigue viendo) y le quita la reserva');

    // --- Vincular y agregar otro expediente ---
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99903');
    await d.getByLabel('Letra').fill('zzz');
    await d.getByLabel('Año').fill('2026');
    await d.getByLabel('Fecha de la carátula').fill('2026-12-01');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Asunto').fill('Expediente para agregar PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${SIN_TIPO}` }).waitFor();
    const urlOtro = mesa.url().split('?')[0];

    await compras.goto(url);
    await compras.getByRole('button', { name: 'Vincular expediente' }).click();
    d = compras.getByRole('dialog', { name: 'Vincular con otro expediente' });
    await d.getByLabel('Número del otro expediente').fill(SIN_TIPO);
    await d.getByLabel('Motivo').fill('Tratan el mismo pedido.');
    await confirmar(compras, d, 'Vincular', 'Se vinculó el expediente.');
    const vinculos = compras.getByRole('region', { name: 'Expedientes vinculados' });
    await vinculos.getByText('Vinculado con:').waitFor();
    await vinculos.getByRole('button', { name: `Quitar vínculo con ${SIN_TIPO}` }).click();
    d = compras.getByRole('dialog', { name: `Quitar el vínculo con ${SIN_TIPO}` });
    await d.getByLabel('Motivo').fill('Se vinculó por error.');
    await confirmar(compras, d, 'Quitar vínculo', 'Se quitó el vínculo.');

    await compras.getByRole('button', { name: 'Agregar un expediente' }).click();
    d = compras.getByRole('dialog', { name: 'Agregar otro expediente a este' });
    await d.getByLabel('Número del otro expediente').fill(SIN_TIPO);
    await d.getByLabel('Motivo').fill('Se tramitan juntos.');
    await confirmar(compras, d, 'Agregar', 'Se agregó el expediente.');
    await vinculos.getByText('Agregado a este:').waitFor();
    await compras.goto(urlOtro);
    await compras.getByText(`al expediente ${IDENT}`, { exact: false }).first().waitFor();
    assert.equal(await compras.getByRole('button', { name: 'Agregar actuación' }).count(), 0, 'en el agregado no se actúa');
    ok('Compras vincula otro expediente, quita el vínculo y lo agrega; en el agregado no se actúa');

    await mesa.goto(urlOtro);
    await mesa.getByRole('button', { name: 'Desagregar' }).click();
    d = mesa.getByRole('dialog', { name: `Desagregar el expediente ${SIN_TIPO}` });
    await d.getByLabel('Motivo').fill('Se tramita por separado.');
    await confirmar(mesa, d, 'Desagregar', 'El expediente se desagregó');
    ok('Mesa de Entradas lo desagrega y vuelve a circular solo');
    await compras.screenshot({ path: path.join(CAPTURAS, 'firma-actuacion.png'), fullPage: true });

    // --- Mesa de Entradas hace la firma obligatoria y ve las claves ---
    await mesa.goto(`${WEB}/expedientes/firma`);
    await mesa.getByRole('cell', { name: 'compras.prueba@rivadavia.test' }).waitFor();
    await mesa.getByRole('button', { name: 'Hacer la firma obligatoria' }).click();
    d = mesa.getByRole('dialog', { name: 'Hacer la firma obligatoria' });
    await confirmar(mesa, d, 'Confirmar', 'Desde ahora las actuaciones se firman siempre.');
    ok('Mesa de Entradas ve quién tiene clave y hace obligatoria la firma');

    // Sin clave, Contaduría no puede actuar: se le indica crearla.
    await compras.goto(url);
    await compras.getByRole('button', { name: /^Dar pase/ }).click();
    d = compras.getByRole('dialog', { name: 'Dar pase a otra oficina' });
    await d.getByLabel('Pasar a').selectOption({ label: CONTADURIA });
    await d.getByLabel('Providencia').fill(`Pasen las presentes actuaciones a ${CONTADURIA}.`);
    assert.equal(await d.getByLabel('Clave de firma').getAttribute('required'), '', 'la clave es obligatoria');
    await d.getByLabel('Clave de firma').fill('Firma-Compras-1');
    await confirmar(compras, d, 'Dar pase', 'Se dio el pase.');
    const conta = await nueva();
    await ingresar(conta, 'contador.prueba', 'Prueba-Contador-2026');
    await recibir(conta, url);
    await conta.getByRole('button', { name: 'Agregar actuación' }).click();
    d = conta.getByRole('dialog', { name: 'Agregar actuación' });
    await d.getByRole('note').filter({ hasText: 'todavía no creaste tu clave de firma' }).waitFor();
    await d.getByRole('link', { name: 'Crear mi clave de firma' }).waitFor();
    ok('con firma obligatoria, quien no tiene clave ve el aviso y el enlace para crearla');

    // Mesa de Entradas borra la clave de Compras (la olvidó).
    await mesa.goto(`${WEB}/expedientes/firma`);
    await mesa.getByRole('button', { name: 'Borrar clave de Compras De Prueba' }).click();
    d = mesa.getByRole('dialog', { name: 'Borrar la clave de firma de Compras De Prueba' });
    await confirmar(mesa, d, 'Borrar clave', 'Se borró la clave');
    ok('Mesa de Entradas borra la clave de quien la olvidó');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('sin errores en la consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos verificados. Se borraron los datos de prueba y la firma volvió a opcional.`);
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano PRBA/PRBB, PRBFLU, ZZZ y las claves de firma de prueba.');
  }
  process.exit(1);
});
