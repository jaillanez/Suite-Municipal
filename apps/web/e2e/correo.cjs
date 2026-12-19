/* Prueba de punta a punta del correo de liquidaciones, en un navegador real.
 *
 * Requiere la API en :8000 (con MUNICIPAL_CIFRADO_CLAVE cargada), el frontend en :3000 y el
 * Keycloak de desarrollo con los usuarios de prueba. Usa Playwright y psql (ver docs/desarrollo.md):
 *
 *   E2E_DB_URL=postgresql://postgres@localhost:5433/municipal node apps/web/e2e/correo.cjs
 *
 * NO se conecta a ningún correo real: el servidor configurado es inventado («mail.prueba.invalid»),
 * así que «Probar conexión» tiene que avisar que no pudo conectar. Los correos de la bandeja se
 * insertan en la base (remitente @prueba.test, contenido ficticio). Tesorería configura el correo
 * (la contraseña se guarda cifrada y no vuelve a la pantalla), revisa un correo, descarta otro y
 * baja un adjunto; Contaduría consulta sin poder operar. Se revisan la vista en celular y la consola.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E. Al terminar los borra y deja la configuración
 * (incluida la del correo) como estaba. Nunca apuntar a producción.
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
const OF = {
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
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
const CLAVE = 'Clave-Ficticia-E2E-123';
const COLUMNAS =
  'servidor, puerto, usuario, clave_cifrada, carpeta, frases, hora, activo, uidvalidity, ultimo_uid, ' +
  'ultima_lectura_en, ultimo_dia_programado, ultimo_resultado, ultimo_ok, actualizado_en, actualizado_por';

function limpiar() {
  sql("DELETE FROM bancos.correo_mensaje WHERE remitente LIKE '%@prueba.test%'");
  sql("DELETE FROM bancos.correo_mensaje WHERE message_id LIKE 'subida-%' AND asunto LIKE '%PRUEBA-E2E%'");
  if (previo) {
    sql(`UPDATE tesoreria.configuracion SET oficina_tesoreria = ${previo.tesoreria} WHERE id = 1`);
    sql(`UPDATE gasto.configuracion SET oficina_contaduria = ${previo.contaduria} WHERE id = 1`);
    sql(`UPDATE bancos.correo_config c SET (${COLUMNAS}) = (SELECT ${COLUMNAS} FROM json_populate_record(NULL::bancos.correo_config, '${previo.correo.replaceAll("'", "''")}'::json)) WHERE c.id = 1`);
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function mensaje(asunto, remitente, conAdjunto) {
  const id = sql(
    'INSERT INTO bancos.correo_mensaje (id, message_id, carpeta, uid, remitente, asunto, recibido_en, texto, omitidos, ' +
      `estado, nota, leido_en) VALUES (gen_random_uuid(), '<${asunto.replace(/\W/g, '')}@prueba.test>', ` +
      `'INBOX.PAGO FACIL', 1, '${remitente}', ` +
      `'${asunto}', now() - interval '1 hour', 'Texto ficticio de ${asunto}', '', 'pendiente', '', now()) RETURNING id`,
  ).split('\n')[0];
  if (conAdjunto) {
    sql(
      'INSERT INTO bancos.correo_adjunto (id, mensaje_id, nombre, tipo, tamanio, contenido) VALUES ' +
        `(gen_random_uuid(), '${id}', 'liquidacion-prueba.pdf', 'application/pdf', 17, convert_to('%PDF-1.4 ficticio', 'UTF8'))`,
    );
  }
  return id;
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM bancos.correo_mensaje WHERE remitente LIKE '%@prueba.test%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E: esta prueba no corre.');
  previo = {
    tesoreria: sql("SELECT coalesce(quote_literal(oficina_tesoreria), 'NULL') FROM tesoreria.configuracion WHERE id = 1"),
    contaduria: sql("SELECT coalesce(quote_literal(oficina_contaduria), 'NULL') FROM gasto.configuracion WHERE id = 1"),
    correo: sql('SELECT row_to_json(c) FROM bancos.correo_config c WHERE id = 1'),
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
  sql("UPDATE bancos.correo_config SET servidor = '', usuario = '', clave_cifrada = '', frases = '', activo = false, " +
    "ultima_lectura_en = NULL, ultimo_resultado = '', ultimo_ok = NULL WHERE id = 1");
  mensaje('Liquidacion Pago Facil 26-11 PRUEBA', 'Servicio Electronico de Pago <liq@prueba.test>', true);
  mensaje('Promocion PRUEBA', 'ofertas@prueba.test', false);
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
    const ctx = await navegador.newContext({ locale: 'es-AR', acceptDownloads: true, ...opciones });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      // El 422 de «Probar conexión» es esperado: el navegador lo anota como error de red.
      if (m.type() === 'error' && !/status of 4\d\d/.test(m.text())) erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    // --- Configuración del correo ---
    const t = await nueva();
    await ingresar(t, OF.tesoreria[2], OF.tesoreria[3]);
    await t.goto(`${WEB}/tesoreria/configuracion`);
    const seccion = t.locator('#t-correo');
    await seccion.getByText('Todavía no está configurado.').waitFor();
    let d = await abrir(t, 'Configurar el correo el correo de liquidaciones', 'Correo de liquidaciones');
    await d.getByLabel('Servidor de correo (IMAP)').fill('mail.prueba.invalid');
    await d.getByLabel('Usuario').fill('rentas@prueba.test');
    const clave = d.locator('#co-clave');
    await clave.fill(CLAVE);
    assert.equal(await clave.getAttribute('type'), 'password');
    await d.getByRole('button', { name: 'Mostrar' }).click();
    assert.equal(await clave.getAttribute('type'), 'text', 'la contraseña se puede mostrar');
    await d.getByRole('button', { name: 'Ocultar' }).click();
    assert.equal(await clave.getAttribute('type'), 'password');
    await d.getByLabel('Carpetas').fill('INBOX.PAGO FACIL\nINBOX.RED LINK');
    await d.getByLabel('Frases que reconocen una liquidación').fill('notificaciones@prueba.test');
    await d.getByLabel('Leer el correo todos los días a la hora indicada').check();
    await confirmar(t, d, 'Guardar', 'Se guardó el correo de liquidaciones.');
    await seccion.getByText('Guardada (cifrada)').waitFor();
    await seccion.getByText('Prendida, a las 07:00').waitFor();
    await seccion.getByText('INBOX.PAGO FACIL · INBOX.RED LINK').waitFor();
    const guardada = sql('SELECT clave_cifrada FROM bancos.correo_config WHERE id = 1');
    assert.ok(guardada.length > 20 && !guardada.includes(CLAVE), 'la contraseña se guarda cifrada');
    assert.ok(!(await t.content()).includes(CLAVE), 'la contraseña no vuelve a la pantalla');
    ok('Tesorería configura el correo; la contraseña se puede mostrar al escribirla y queda cifrada');

    d = await abrir(t, 'Probar conexión', 'Probar la conexión con el correo');
    await d.getByRole('button', { name: 'Probar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'No se pudo conectar con mail.prueba.invalid' }).waitFor({ timeout: 60000 });
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('«Probar conexión» avisa claro que no pudo conectar (servidor inventado)');

    // --- Bandeja ---
    await t.goto(`${WEB}/tesoreria/correo`);
    await t.getByRole('link', { name: 'Pendientes (2)' }).waitFor();
    await t.getByText('Todos los días a las 07:00').or(t.getByText(/Prendida, pero el servidor/)).first().waitFor();
    const [bajada] = await Promise.all([
      t.waitForEvent('download'),
      t.getByRole('link', { name: /liquidacion-prueba\.pdf/ }).click(),
    ]);
    const ruta = await bajada.path();
    assert.equal(fs.readFileSync(ruta, 'utf8'), '%PDF-1.4 ficticio');
    await t.getByText('PAGO FACIL ·').first().waitFor();
    ok('la bandeja muestra los dos correos pendientes, su carpeta, y baja el adjunto');

    d = await abrir(t, t.getByRole('button', { name: /^Descartar el correo «Promocion PRUEBA»/ }), 'Descartar el correo «Promocion PRUEBA»');
    await d.getByLabel('Por qué se descarta').fill('Es publicidad');
    await confirmar(t, d, 'Descartar', 'Se descartó el correo.');
    d = await abrir(
      t,
      t.getByRole('button', { name: /^Marcar revisada el correo «Liquidacion Pago Facil/ }),
      'Marcar revisada el correo «Liquidacion Pago Facil 26-11 PRUEBA»',
    );
    await d.getByLabel('Nota').fill('Cargada en la conciliación');
    await confirmar(t, d, 'Marcar revisada', 'Se marcó como revisada.');
    await t.getByText('No hay liquidaciones pendientes de revisión.').waitFor();
    await t.getByRole('link', { name: 'Todas' }).click();
    await t.getByText(/Revisada por .*Cargada en la conciliación/).waitFor();
    await t.getByText(/Descartada .*Es publicidad/).waitFor();
    assert.equal(
      sql("SELECT string_agg(estado, ',' ORDER BY estado) FROM bancos.correo_mensaje WHERE remitente LIKE '%@prueba.test%'"),
      'descartado,revisado',
    );
    await t.screenshot({ path: path.join(CAPTURAS, 'correo-bandeja.png'), fullPage: true });
    ok('Tesorería descarta (con motivo) y marca revisada, y queda guardado');

    // --- Subir una liquidación bajada de una página (Pago Fácil, Plus Pago) ---
    await t.goto(`${WEB}/tesoreria/correo`);
    d = await abrir(t, 'Subir liquidación', 'Subir una liquidación bajada de la página del canal');
    await d.getByLabel('Canal').fill('Plus Pago');
    await d.getByLabel('Archivo de la liquidación').setInputFiles({
      name: 'liq-PRUEBA-E2E.pdf',
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.4 subida ficticia'),
    });
    await d.getByLabel('Detalle (opcional)').fill('Bajada de la página, ficticia');
    await confirmar(t, d, 'Subir', 'Se subió la liquidación: quedó pendiente en la bandeja.');
    await t.getByRole('link', { name: 'Pendientes (1)' }).waitFor();
    await t.getByText('Liquidación Plus Pago: liq-PRUEBA-E2E.pdf', { exact: true }).waitFor();
    await t.getByText(/Subida a mano · Subida por /).waitFor();
    const [subida] = await Promise.all([
      t.waitForEvent('download'),
      t.getByRole('link', { name: /liq-PRUEBA-E2E\.pdf/ }).click(),
    ]);
    assert.equal(fs.readFileSync(await subida.path(), 'utf8'), '%PDF-1.4 subida ficticia');
    assert.equal(
      sql("SELECT carpeta || '|' || estado FROM bancos.correo_mensaje WHERE message_id LIKE 'subida-%' AND asunto LIKE '%PRUEBA-E2E%'"),
      'Subida a mano|pendiente',
    );
    ok('Tesorería sube una liquidación bajada de la página y queda pendiente en la bandeja');

    // --- Contaduría consulta ---
    const c = await nueva();
    await ingresar(c, OF.conta[2], OF.conta[3]);
    await c.goto(`${WEB}/tesoreria/correo?estado=todos`);
    await c.getByText('Liquidacion Pago Facil 26-11 PRUEBA', { exact: true }).waitFor();
    assert.equal(
      await c.getByRole('button', { name: /Volver a pendiente|Leer ahora|Subir liquidación/ }).count(),
      0,
      'Contaduría no opera',
    );
    ok('Contaduría consulta la bandeja sin poder operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.tesoreria[2], OF.tesoreria[3]);
    await m.goto(`${WEB}/tesoreria/correo?estado=todos`);
    await m.waitForLoadState('networkidle');
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'correo-celular.png'), fullPage: true });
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
