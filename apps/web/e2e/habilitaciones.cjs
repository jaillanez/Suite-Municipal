/* Prueba de punta a punta de Habilitaciones comerciales, en un navegador real.
 *
 * Requiere los servicios de desarrollo (con Mailpit), la API en :8000 y el frontend en :3000, con
 * el realm de Keycloak que trae los usuarios de prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/habilitaciones.cjs
 *
 * Todo con datos ficticios: oficinas «PRUEBA-E2E Comercio» (usuario.prueba) y «PRUEBA-E2E Consulta
 * hab» (contador.prueba), calles y rubro «PRUEBA-E2E …», razón social «PRUEBA-E2E …», correo
 * @prueba.test (queda en Mailpit, no sale) y decretos con número 9xxxxx.
 * Recorre: el administrador elige las oficinas; Comercio carga calles y un rubro con requisito; un
 * vecino pide la habilitación desde el sitio público con sus papeles y recibe el enlace por correo;
 * Comercio pide documentación, el vecino la adjunta, Comercio aprueba y emite la provisoria;
 * inspección con observaciones y después conforme (con acta), definitiva, decreto con número
 * tipeado, decreto para imprimir, certificado con QR y verificación pública sin sesión. La oficina
 * de consulta ve sin operar. Se revisan la base, el celular y la consola.
 *
 * Solo corre si la base no tiene ya esos datos. Al terminar los borra y deja la configuración como
 * estaba. Para borrar usa psql (E2E_DB_URL o el contenedor de la base). Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const MAILPIT = process.env.E2E_MAILPIT_URL ?? 'http://localhost:8025';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, MAILPIT, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const OF = {
  comercio: ['PRBHC', 'PRUEBA-E2E Comercio', 'usuario.prueba', 'Prueba-Usuario-2026'],
  consulta: ['PRBHQ', 'PRUEBA-E2E Consulta hab', 'contador.prueba', 'Prueba-Contador-2026'],
};
const ADMIN = ['admin.prueba', 'Prueba-Admin-2026'];
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const CALLE = 'PRUEBA-E2E Calle Uno';
const RUBRO = 'PRUEBA-E2E Almacén';
const REQUISITO = 'PRUEBA-E2E Libreta sanitaria';
const RAZON = 'PRUEBA-E2E Almacén SRL';
const FANTASIA = 'PRUEBA-E2E Don Pepe';
const EMAIL = `e2e-habilitacion-${Date.now()}@prueba.test`;
const NUMERO_DECRETO = 900000 + Math.floor(Math.random() * 89999);
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
const PDF = path.join(os.tmpdir(), 'prueba-e2e-papel.pdf');
fs.writeFileSync(
  PDF,
  '%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n' +
    '3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 400]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n',
);
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

/** El papel se dibuja en la ventana, sin otra pestaña. Devuelve la dirección para bajarlo. */
async function verEnVentana(p) {
  const ventana = p.locator('dialog[open]');
  await ventana.locator('canvas[data-lista=true]').waitFor();
  assert.equal(p.context().pages().length, 1, 'no se abre otra pestaña');
  const direccion = await ventana.getByRole('link', { name: 'Descargar' }).getAttribute('href');
  await ventana.getByRole('button', { name: 'Cerrar', exact: true }).click();
  await ventana.waitFor({ state: 'detached' });
  return direccion;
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

const SOL = "SELECT id FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-E2E%'";
const HAB = `SELECT id FROM habilitaciones.habilitacion WHERE solicitud_id IN (${SOL})`;
let previo = null;
let correlativo = null;

function limpiar() {
  sql(`UPDATE habilitaciones.decreto SET deja_sin_efecto_id = NULL WHERE habilitacion_id IN (${HAB})`);
  for (const t of ['decreto', 'inspeccion', 'habilitacion_historial']) {
    sql(`DELETE FROM habilitaciones.${t} WHERE habilitacion_id IN (${HAB})`);
  }
  sql(`DELETE FROM habilitaciones.habilitacion WHERE solicitud_id IN (${SOL})`);
  for (const t of ['solicitud_archivo', 'solicitud_historial']) {
    sql(`DELETE FROM habilitaciones.${t} WHERE solicitud_id IN (${SOL})`);
  }
  sql("DELETE FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM habilitaciones.calle WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM habilitaciones.requisito WHERE texto LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM habilitaciones.rubro WHERE nombre LIKE 'PRUEBA-E2E%'");
  if (previo) sql(`UPDATE habilitaciones.configuracion SET ${previo} WHERE id = 1`);
  if (correlativo !== null) {
    sql(
      correlativo === ''
        ? 'DELETE FROM habilitaciones.correlativo WHERE anio = extract(year from now())::int'
        : `UPDATE habilitaciones.correlativo SET ultimo = ${Number(correlativo)} WHERE anio = extract(year from now())::int`,
    );
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      `(SELECT count(*) FROM (${SOL}) s) + ` +
      "(SELECT count(*) FROM habilitaciones.calle WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba de Habilitaciones: esta prueba no corre.');
  previo = sql(
    "SELECT format('oficina_comercio = %L, oficinas_consulta = %L::text[], firmante = %L, " +
      "actualizado_en = %L, actualizado_por = %L', oficina_comercio, oficinas_consulta, firmante, " +
      'actualizado_en, actualizado_por) FROM habilitaciones.configuracion WHERE id = 1',
  );
  correlativo = sql(
    'SELECT ultimo FROM habilitaciones.correlativo WHERE anio = extract(year from now())::int',
  );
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
}

async function mensajesPara(email) {
  const r = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${email}`)}`);
  return (await r.json()).messages ?? [];
}

async function ultimoCorreo(email, cantidadPrevia) {
  for (let i = 0; i < 40; i += 1) {
    const lista = await mensajesPara(email);
    if (lista.length > cantidadPrevia) {
      const r = await fetch(`${MAILPIT}/api/v1/message/${lista[0].ID}`);
      const m = await r.json();
      const enlace = m.Text.match(/http:\/\/\S+\/habilitacion\/seguimiento\/\S+/);
      return { enlace: enlace ? enlace[0] : null, texto: m.Text };
    }
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error(`No llegó el correo a ${email}`);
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
    // --- Sin oficina asignada, Comercio no entra ---
    const com = await nueva();
    await ingresar(com, OF.comercio[2], OF.comercio[3]);
    await com.goto(`${WEB}/habilitaciones`);
    await com.getByText('No tenés acceso a Habilitaciones.').waitFor();
    ok('antes de configurar, la oficina de Comercio no tiene acceso');

    // --- El administrador elige las oficinas y el firmante ---
    const adm = await nueva();
    await ingresar(adm, ...ADMIN);
    await adm.goto(`${WEB}/habilitaciones/configuracion`);
    let d = await abrir(adm, 'Modificar configuración', 'Configuración de Habilitaciones');
    await d.getByLabel('Oficina de Comercio (opera el trámite)').selectOption(OF.comercio[0]);
    await d.getByLabel(`${OF.consulta[1]} (${OF.consulta[0]})`).check();
    await d.getByLabel('Firmante sugerido').fill('PRUEBA-E2E Intendente');
    await confirmar(adm, d, 'Guardar', 'Configuración guardada.');
    assert.equal(
      sql("SELECT oficina_comercio || array_to_string(oficinas_consulta, ',') FROM habilitaciones.configuracion"),
      `${OF.comercio[0]}${OF.consulta[0]}`,
    );
    ok('el administrador elige la oficina de Comercio y la de consulta (queda en la base)');

    // --- Comercio carga calles (pegando una lista) y un rubro con su requisito ---
    await com.goto(`${WEB}/habilitaciones/configuracion`);
    assert.equal(await com.getByRole('combobox', { name: 'Oficina de Comercio (opera el trámite)' }).count(), 0);
    await com.getByRole('link', { name: /^Calles/ }).click();
    d = await abrir(com, 'Pegar lista de calles', 'Pegar una lista de calles');
    await d.getByLabel('Calles').fill(`${CALLE}\nPRUEBA-E2E Calle Dos\n${CALLE}`);
    await confirmar(com, d, 'Agregar', 'Se agregaron 2 calle(s).');
    await com.getByRole('link', { name: /^Rubros/ }).click();
    d = await abrir(com, 'Agregar rubro', 'Agregar rubro');
    await d.getByLabel('Nombre').fill(RUBRO);
    await confirmar(com, d, 'Agregar', 'Rubro agregado.');
    d = await abrir(
      com,
      com.getByRole('button', { name: `Agregar requisito ${RUBRO}` }),
      `Requisito para «${RUBRO}»`,
    );
    await d.getByLabel('Requisito').fill(REQUISITO);
    await confirmar(com, d, 'Agregar', 'Requisito agregado.');
    assert.equal(sql("SELECT count(*) FROM habilitaciones.calle WHERE nombre LIKE 'PRUEBA-E2E%'"), '2');
    ok('Comercio pega una lista de calles (sin repetir) y carga un rubro con su requisito');

    // --- Un vecino pide la habilitación desde el sitio público ---
    const vecino = await nueva();
    await vecino.goto(WEB);
    await vecino.getByRole('link', { name: 'Pedir la habilitación' }).click();
    await vecino.waitForURL(`${WEB}/habilitacion`);
    await vecino.getByLabel('Nombre', { exact: true }).fill('Ana');
    await vecino.getByLabel('Apellido').fill('PRUEBA-E2E');
    await vecino.getByRole('textbox', { name: 'DNI' }).fill('30123456');
    await vecino.getByLabel('Razón social o nombre del titular').fill(RAZON);
    await vecino.getByLabel(/^Nombre de fantasía/).fill(FANTASIA);
    await vecino.getByRole('combobox', { name: 'Rubro' }).selectOption(RUBRO);
    await vecino.getByText(REQUISITO).waitFor();
    await vecino.getByRole('combobox', { name: 'Calle' }).selectOption(CALLE);
    await vecino.getByLabel('Número', { exact: true }).fill('123');
    await vecino.getByLabel('Nomenclatura catastral').fill('041234567890');
    await vecino.getByLabel('Teléfono').fill('264 400 0000');
    await vecino.getByLabel('Correo electrónico').fill(EMAIL);
    const obligatorios = vecino.locator('input[type=file][required]');
    const cantidad = await obligatorios.count();
    assert.ok(cantidad >= 4, 'pide los papeles obligatorios de suite-tarjeta');
    for (let i = 0; i < cantidad; i += 1) await obligatorios.nth(i).setInputFiles(PDF);
    await vecino.getByRole('button', { name: 'Enviar solicitud' }).click();
    await vecino.getByRole('heading', { name: 'Solicitud enviada' }).waitFor();
    let correo = await ultimoCorreo(EMAIL, 0);
    assert.ok(correo.enlace, 'el correo trae el enlace de seguimiento');
    await vecino.goto(correo.enlace);
    await vecino.getByText('Recibida', { exact: true }).waitFor();
    await vecino.getByText(FANTASIA).waitFor();
    assert.equal(await vecino.getByText('30123456').count(), 0, 'el seguimiento no muestra el DNI');
    ok('el vecino pide la habilitación con sus papeles, recibe el enlace por correo y ve el estado');

    // --- Comercio revisa: toma la solicitud y pide documentación ---
    await com.goto(`${WEB}/habilitaciones/solicitudes`);
    await com.getByRole('cell', { name: new RegExp(FANTASIA) }).waitFor();
    await com.getByRole('row', { name: new RegExp(FANTASIA) }).getByRole('link').click();
    await com.getByRole('heading', { name: new RegExp(`Solicitud .* · ${FANTASIA}`) }).waitFor();
    await com.getByText(REQUISITO).waitFor();
    await com.getByRole('link', { name: /^Papeles/ }).click();
    await com.getByRole('button', { name: 'prueba-e2e-papel.pdf' }).first().click();
    const archivo = await verEnVentana(com);
    const bajada = await com.request.get(`${WEB}${archivo}`);
    assert.equal(bajada.status(), 200);
    assert.ok((await bajada.body()).toString().startsWith('%PDF'), 'el papel se abre');
    d = await abrir(com, 'Tomar', 'Tomar la solicitud');
    await confirmar(com, d, 'Tomar', 'Tomaste la solicitud.');
    d = await abrir(com, 'Falta documentación', 'Pasar a «falta documentación»');
    await d.getByLabel('Qué falta (lo lee el titular)').fill('La boleta de Contribución está ilegible.');
    await confirmar(com, d, 'Confirmar', 'Se le pidió la documentación al titular por correo.');
    correo = await ultimoCorreo(EMAIL, 1);
    assert.match(correo.texto, /ilegible/);
    ok('Comercio abre los papeles, toma la solicitud y pide documentación (le llega el correo)');

    // --- El vecino adjunta lo pedido con el enlace nuevo ---
    await vecino.goto(correo.enlace);
    await vecino.getByText('La boleta de Contribución está ilegible.').waitFor();
    await vecino.getByLabel('Boleta de Contribución sobre Inmuebles').setInputFiles(PDF);
    await vecino.getByRole('button', { name: 'Enviar papeles' }).click();
    await vecino.getByText('Recibimos los papeles. La solicitud volvió a revisión.').waitFor();
    const idSolicitud = sql(`${SOL} LIMIT 1`);
    assert.equal(sql(`SELECT estado FROM habilitaciones.solicitud WHERE id = '${idSolicitud}'`), 'EN_REVISION');
    ok('el vecino adjunta el papel pedido y la solicitud vuelve a revisión');

    // --- Comercio aprueba y emite la provisoria ---
    await com.reload();
    d = await abrir(com, 'Aprobada', 'Pasar a «aprobada»');
    await confirmar(com, d, 'Confirmar', 'Solicitud aprobada.');
    d = await abrir(com, 'Emitir provisoria', 'Emitir la habilitación provisoria');
    await confirmar(com, d, 'Emitir provisoria', 'Habilitación provisoria emitida.');
    await com.getByRole('link', { name: 'Ver la habilitación' }).click();
    await com.getByRole('heading', { name: FANTASIA }).waitFor();
    await com.getByText('Falta la inspección').first().waitFor();
    const codigo = sql(`SELECT codigo FROM habilitaciones.habilitacion WHERE solicitud_id = '${idSolicitud}'`);
    assert.match(codigo, /^HAB-[A-Z2-9]{4}-[A-Z2-9]{4}$/);
    correo = await ultimoCorreo(EMAIL, 3);
    assert.ok(correo.texto.includes(codigo), 'al vecino le llega el código');
    const urlFicha = com.url();
    ok('Comercio aprueba, emite la provisoria y el vecino recibe el código');

    // --- Inspección con observaciones y después conforme, con acta ---
    d = await abrir(com, 'Registrar inspección', 'Registrar el resultado de la inspección');
    await d.getByLabel('Inspector', { exact: true }).fill('PRUEBA-E2E Inspector');
    await d.getByLabel('Con observaciones (no conforme)').check();
    await d.getByLabel(/^Observaciones del inspector/).fill('Falta matafuego.');
    await confirmar(com, d, 'Registrar', 'Inspección con observaciones registrada');
    await com.getByText('Observaciones a subsanar').waitFor();
    d = await abrir(com, 'Registrar inspección', 'Registrar el resultado de la inspección');
    await d.getByLabel('Inspector', { exact: true }).fill('PRUEBA-E2E Inspector');
    await d.getByLabel('Conforme', { exact: true }).check();
    await d.getByLabel(/^Acta escaneada/).setInputFiles(PDF);
    await confirmar(com, d, 'Registrar', 'Inspección conforme registrada.');
    await com.getByText('Lista para la definitiva').first().waitFor();
    await com.getByRole('link', { name: /^Inspecciones \d/ }).click();
    await com.getByRole('button', { name: /^Acta:/ }).click();
    const acta = await verEnVentana(com);
    assert.equal((await com.request.get(`${WEB}${acta}`)).status(), 200);
    ok('inspección no conforme (abre plazo para subsanar) y después conforme con el acta');

    // --- Definitiva y decreto con el número que da la Intendencia ---
    d = await abrir(com, 'Otorgar definitiva', 'Otorgar la habilitación definitiva');
    await confirmar(com, d, 'Otorgar definitiva', 'Habilitación definitiva otorgada.');
    d = await abrir(com, 'Registrar decreto', 'Registrar el decreto de habilitación');
    assert.equal(await d.getByLabel('Firmante').inputValue(), 'PRUEBA-E2E Intendente');
    await d.getByLabel('Número de decreto').fill(String(NUMERO_DECRETO));
    await confirmar(com, d, 'Registrar', 'Decreto registrado.');
    const anio = new Date().getFullYear();
    await com.getByRole('link', { name: /^Decretos/ }).click();
    await com.getByText(`Decreto ${NUMERO_DECRETO}/${anio} · Otorga la habilitación`).waitFor();
    await com.getByRole('link', { name: 'Ver para imprimir' }).click();
    await com.getByText(`DECRETO N.º ${NUMERO_DECRETO}/${anio}`).waitFor();
    await com.getByText(new RegExp(`establecimiento "${FANTASIA}"`)).waitFor();
    await com.getByRole('button', { name: 'Imprimir' }).waitFor();
    ok('definitiva y decreto con número tipeado; el decreto se ve listo para imprimir');

    // --- Certificado con QR y verificación pública ---
    await com.goto(`${urlFicha}/certificado`);
    await com.getByText(codigo, { exact: true }).waitFor();
    assert.equal(await com.getByRole('img', { name: 'Código QR para verificar la habilitación' }).locator('svg').count(), 1);
    await com.screenshot({ path: path.join(CAPTURAS, 'habilitaciones-certificado.png'), fullPage: true });
    const publica = await nueva();
    await publica.goto(`${WEB}/verificar-habilitacion?codigo=${codigo.replace(/-/g, '').toLowerCase()}`);
    await publica.getByRole('heading', { name: 'Habilitación vigente' }).waitFor();
    await publica.getByText(FANTASIA).waitFor();
    assert.equal(await publica.getByText('PRUEBA-E2E', { exact: false }).filter({ hasText: 'Ana' }).count(), 0);
    await publica.goto(`${WEB}/verificar-habilitacion?codigo=HAB-ZZZZ-ZZZZ`);
    await publica.getByText('No encontramos una habilitación con ese código.', { exact: false }).waitFor();
    ok('certificado con QR y verificación pública sin sesión (sin datos del titular)');

    // --- Comercio carga una solicitud en papel, por pasos ---
    await com.goto(`${WEB}/habilitaciones/solicitudes/nueva`);
    await com.waitForLoadState('networkidle');
    const siguiente = com.getByRole('button', { name: 'Siguiente' });
    await siguiente.click();
    assert.equal(await com.getByLabel('Teléfono').isVisible(), false, 'no avanza si falta algo del paso');
    await com.getByLabel('Nombre', { exact: true }).fill('Luis');
    await com.getByLabel('Apellido').fill('PRUEBA-E2E');
    await com.getByRole('textbox', { name: 'DNI' }).fill('30123457');
    await com.getByLabel('Razón social o nombre del titular').fill(`${RAZON} en papel`);
    await com.getByRole('combobox', { name: 'Rubro' }).selectOption(RUBRO);
    await siguiente.click();
    await com.getByRole('combobox', { name: 'Calle' }).selectOption(CALLE);
    await com.getByLabel('Número', { exact: true }).fill('124');
    await com.getByLabel('Nomenclatura catastral').fill('041234567891');
    await com.getByLabel('Teléfono').fill('264 400 0001');
    await com.getByLabel('Correo electrónico').fill(`papel-${EMAIL}`);
    await com.getByRole('button', { name: 'Anterior' }).click();
    assert.equal(await com.getByLabel('Apellido').inputValue(), 'PRUEBA-E2E', 'al volver no se pierde lo cargado');
    await siguiente.click();
    assert.equal(await com.getByLabel('Número', { exact: true }).inputValue(), '124');
    await siguiente.click();
    await com.locator('input[type=file]').first().setInputFiles(PDF);
    await com.getByRole('button', { name: 'Cargar solicitud' }).click();
    await com.waitForURL(/\/habilitaciones\/solicitudes\/[0-9a-f-]{36}$/);
    await com.getByText('264 400 0001').waitFor();
    await com.getByRole('link', { name: 'Papeles 1' }).click();
    await com.getByRole('button', { name: 'prueba-e2e-papel.pdf' }).waitFor();
    ok('Comercio carga por pasos una solicitud en papel, sin perder datos al volver');

    // --- La oficina de consulta ve sin operar ---
    const con = await nueva();
    await ingresar(con, OF.consulta[2], OF.consulta[3]);
    await con.goto(urlFicha);
    await con.getByRole('heading', { name: FANTASIA }).waitFor();
    for (const b of ['Registrar inspección', 'Corregir decreto', 'Dar de baja', 'Prorrogar']) {
      assert.equal(await con.getByRole('button', { name: b }).count(), 0, `consulta no ve «${b}»`);
    }
    const tabs = con.getByRole('navigation', { name: 'Secciones de Habilitaciones' });
    assert.equal(await tabs.getByRole('link', { name: 'Cargar solicitud' }).count(), 0);
    ok('la oficina de consulta ve la ficha sin botones para operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await m.goto(`${WEB}/habilitacion`);
    await m.waitForLoadState('networkidle');
    let ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `formulario público: no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'habilitaciones-formulario-celular.png'), fullPage: true });
    await ingresar(m, OF.comercio[2], OF.comercio[3]);
    for (const [url, nombre] of [
      [`${WEB}/habilitaciones?todas=1`, 'bandeja'],
      [urlFicha, 'ficha'],
      [`${WEB}/habilitaciones/solicitudes`, 'solicitudes'],
      [`${WEB}/habilitaciones/configuracion`, 'configuracion'],
    ]) {
      await m.goto(url);
      await m.waitForLoadState('networkidle');
      ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 1, `${nombre}: la página no se desborda en celular (sobra ${ancho}px)`);
      await m.screenshot({ path: path.join(CAPTURAS, `habilitaciones-${nombre}-celular.png`), fullPage: true });
    }
    ok('vista en celular sin desbordes (formulario público, bandeja, ficha, solicitudes y configuración)');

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
    console.error('No se pudo limpiar: borrar a mano los datos de prueba de Habilitaciones y revisar su configuración.');
  }
  process.exit(1);
});
