/* Prueba de punta a punta del portal del comercio y de su bandeja en la oficina, en un navegador real.
 *
 * Mismos requisitos y cuidados que comercio.cjs, más el realm «comercios» en Keycloak y la bandeja de
 * correo simulada (Mailpit). Datos ficticios PRUEBA-E2E, que se borran al terminar. Necesita E2E_DB_URL.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/portal-comercio.cjs
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const CORREO = process.env.E2E_CORREO_URL ?? 'http://localhost:8025';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, CORREO, DB_URL]) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra «${url}»`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}
const sql = (s) => execFileSync('psql', [DB_URL, '-tAc', s], { stdio: 'pipe' }).toString().trim();

const VUELTA = Date.now().toString(36);
const MAIL = `prueba-e2e-${VUELTA}@ejemplo.test`;
const OTRO_MAIL = `prueba-e2e-${VUELTA}-otro@ejemplo.test`;
const CLAVE = 'Prueba-Comercio-2026';
const CLAVE_NUEVA = 'Prueba-Comercio-2027';
const CUIT = '30500000003'; // ficticio
const SOLICITUD = '00000000-0000-4000-8000-000000000171';
const FICHA = '00000000-0000-4000-8000-000000000172';
let previa = null;

const PAPEL = {
  name: 'PRUEBA-E2E.png',
  mimeType: 'image/png',
  buffer: Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
    'base64',
  ),
};

function limpiar() {
  if (!previa) return;
  const d = `SELECT id FROM declaraciones.declaracion WHERE cuit = '${CUIT}'`;
  // El historial no se puede borrar (es a prueba de cambios): solo acá, en la base de la prueba.
  sql(
    'BEGIN; SET LOCAL session_replication_role = replica; ' +
      `DELETE FROM declaraciones.historial WHERE declaracion_id IN (${d}); ` +
      `DELETE FROM declaraciones.archivo WHERE declaracion_id IN (${d}); ` +
      `DELETE FROM declaraciones.declaracion WHERE cuit = '${CUIT}'; COMMIT`,
  );
  sql(
    `UPDATE declaraciones.ejercicio SET abierta = ${previa.abierta}, ultimo_numero = ${previa.numero} WHERE anio = 2027`,
  );
  sql(`DELETE FROM rentas.cambio WHERE comercio_id = '${FICHA}' OR contribuyente_id = '${FICHA}'`);
  sql(`DELETE FROM rentas.comercio WHERE id = '${FICHA}'`);
  sql(`DELETE FROM rentas.contribuyente WHERE id = '${FICHA}'`);
  sql(`DELETE FROM habilitaciones.solicitud WHERE id = '${SOLICITUD}'`);
  sql(`UPDATE habilitaciones.configuracion SET oficina_comercio = '${previa.oficina}'`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRPC'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRPC'");
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM declaraciones.declaracion WHERE cuit = '${CUIT}') + ` +
      `(SELECT count(*) FROM rentas.contribuyente WHERE documento = '${CUIT}')`,
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E: esta prueba no corre.');
  const [abierta, numero] = sql('SELECT abierta, ultimo_numero FROM declaraciones.ejercicio WHERE anio = 2027').split('|');
  previa = {
    abierta: abierta === 't',
    numero,
    oficina: sql('SELECT oficina_comercio FROM habilitaciones.configuracion'),
  };
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES ('PRPC', 'PRUEBA-E2E Comercio', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRPC', 'usuario.prueba@rivadavia.test', 'PRUEBA-E2E', true, now(), 'PRUEBA-E2E')",
  );
  sql("UPDATE habilitaciones.configuracion SET oficina_comercio = 'PRPC'");
  sql(
    'INSERT INTO habilitaciones.solicitud (id, anio, numero, estado, origen, titular_nombre, titular_apellido, dni, ' +
      'razon_social, nombre_fantasia, calle, numero_puerta, nomenclatura_catastral, rubro, telefono, email, motivo, ' +
      `tomada_por, enlace_hash, enlace_vence_en, presentada_en, actualizado_en) VALUES ('${SOLICITUD}', 1999, 71, ` +
      "'FALTA_DOCUMENTACION', 'WEB', 'MARTA', 'PRUEBA-E2E', '20000071', 'PRUEBA-E2E Panadería', 'PRUEBA-E2E Panadería', " +
      `'Calle PRUEBA', '71', '', 'Panadería', '2640000000', '${MAIL}', 'Falta el plano del local.', '', ` +
      "'PRUEBA-E2E-P', now(), now(), now())",
  );
}

/** El último correo a esa dirección. Mailpit es la bandeja simulada: no sale nada afuera. */
async function correo(para, asunto) {
  for (let i = 0; i < 40; i += 1) {
    const r = await fetch(`${CORREO}/api/v1/search?query=${encodeURIComponent(`to:${para}`)}`);
    const m = (await r.json()).messages.find((x) => asunto.test(x.Subject));
    if (m) return (await (await fetch(`${CORREO}/api/v1/message/${m.ID}`)).json()).Text;
    await new Promise((s) => setTimeout(s, 250));
  }
  throw new Error(`No llegó el correo ${asunto}`);
}
const enlace = (texto) => texto.match(/https?:\/\/\S+/)[0];

async function foto(p, nombre) {
  await p.waitForLoadState('networkidle');
  await p.screenshot({ path: path.join(CAPTURAS, `portal-${nombre}.png`), fullPage: true });
}

async function crearCuenta(p, mail) {
  await p.goto(`${WEB}/mi-cuenta`);
  await p.getByRole('link', { name: 'Crear una cuenta' }).click();
  await p.waitForURL(`${KEYCLOAK}/**`);
  await p.fill('#firstName', 'Marta');
  await p.fill('#lastName', 'PRUEBA-E2E');
  await p.fill('#email', mail);
}
const enviar = (p) => p.locator('input[type=submit], button[type=submit]').first().click();

/** El enlace del correo confirma la dirección; recién ahí se elige la contraseña. */
async function confirmar(p, mail) {
  await p.goto(enlace(await correo(mail, /Verificá/)));
  const seguir = p.getByRole('link', { name: /seguir/ });
  await p.locator('#password-new').or(seguir).first().waitFor();
  if (await seguir.count()) await seguir.click();
  await p.fill('#password-new', CLAVE);
  await p.fill('#password-confirm', CLAVE);
}

async function ingresar(p, usuario, clave) {
  await p.goto(`${WEB}/auth/login`);
  await p.fill('#username', usuario);
  await p.fill('#password', clave);
  await p.click('#kc-login');
  await p.waitForURL(`${WEB}/inicio`);
}

async function subir(p, etiqueta) {
  const f = p.locator('form').filter({ hasText: etiqueta });
  await f.locator('input[type=file]').setInputFiles(PAPEL);
  await f.getByRole('button', { name: 'Subir' }).click();
  await f.locator('p', { hasText: PAPEL.name }).waitFor();
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const errores = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
    const p = await ctx.newPage();
    p.setDefaultTimeout(8000);
    p.on('console', (m) => m.type() === 'error' && errores.push(`${p.url()} ${m.text().slice(0, 300)}`));
    return p;
  };
  try {
    // --- La cuenta ---
    const p = await nueva({ ...devices['iPhone 13'] });
    await p.goto(`${WEB}/mi-cuenta`);
    await foto(p, '1-entrada');
    await crearCuenta(p, MAIL);
    await foto(p, '2-registro');
    await enviar(p);
    await p.getByText(MAIL).waitFor();
    // Con la clave sin elegir y el correo sin confirmar, no hay forma de entrar.
    await p.goto(`${WEB}/mi-cuenta/declaraciones/nueva?anio=2027`);
    assert.ok(p.url().startsWith(KEYCLOAK), 'sin confirmar el correo no se entra');
    ok('la cuenta se crea y no entra hasta confirmar el correo');
    // El enlace se abre en otro navegador, como el del correo del celular.
    const celular = await nueva({ ...devices['iPhone 13'] });
    await confirmar(celular, MAIL);
    assert.ok((await celular.locator('[data-password-toggle]').count()) > 0, 'la contraseña se puede mostrar');
    await foto(celular, '2b-contrasena');
    await enviar(celular);
    await celular.waitForLoadState('networkidle');
    await p.context().clearCookies();
    await p.goto(`${WEB}/mi-cuenta/ingresar`);
    await p.fill('#username', MAIL);
    await p.fill('#password', CLAVE);
    await p.click('#kc-login');
    await p.waitForURL(`${WEB}/mi-cuenta`);
    await p.getByRole('heading', { name: 'Mis trámites' }).waitFor();
    ok('confirmado el correo, entra a su cuenta');

    // --- Habilitación ---
    await p.getByRole('link', { name: /PRUEBA-E2E Panadería/ }).click();
    await p.getByText('Falta el plano del local.').waitFor();
    await foto(p, '3-habilitacion');
    ok('ve la solicitud de habilitación hecha con ese correo');

    // --- Declaración: cerrada, después abierta por la oficina ---
    await p.goto(`${WEB}/mi-cuenta`);
    await p.getByText('todavía no está abierta').waitFor();
    const o = await nueva();
    await ingresar(o, 'usuario.prueba', 'Prueba-Usuario-2026');
    await o.goto(`${WEB}/comercio/ddjj/configuracion`);
    await o.waitForLoadState('networkidle');
    await o.getByRole('button', { name: 'Cambiar 2027' }).click();
    await o.getByLabel('Los comercios pueden presentarla por internet').check();
    await o.getByRole('button', { name: 'Guardar' }).click();
    await o.getByRole('status').filter({ hasText: 'Cambios guardados' }).waitFor();
    await foto(o, '8-configuracion');
    ok('la oficina abre la presentación por internet');

    await p.reload();
    await foto(p, '4-tramites');
    await p.getByRole('link', { name: 'Presentar la declaración 2027' }).click();
    await p.getByLabel('CUIT').fill('30-50000000-4');
    await p.getByLabel(/Nombre o razón social/).fill('PRUEBA-E2E Panadería SRL');
    await p.getByLabel('Nombre del comercio').fill('PRUEBA-E2E Panadería');
    await p.getByLabel('Domicilio del local').fill('Calle PRUEBA 71');
    await p.getByLabel('Facturación del período').fill('30.000.000,01');
    await p.getByLabel('Nombre y apellido').fill('Marta PRUEBA-E2E');
    await p.getByLabel('DNI').fill('20000071');
    await p.getByLabel('Teléfono').fill('2640000000');
    await p.getByRole('button', { name: 'Guardar y seguir' }).click();
    await p.getByText('El CUIT no es válido').waitFor();
    assert.equal(await p.getByLabel('Facturación del período').inputValue(), '30.000.000,01');
    ok('un CUIT mal escrito se avisa sin borrar lo cargado');
    await p.getByLabel('CUIT').fill('30-50000000-3');
    await foto(p, '5-datos');
    await p.getByRole('button', { name: 'Guardar y seguir' }).click();
    await p.waitForURL(/declaraciones\/[0-9a-f-]{36}$/);
    const mia = p.url();
    const id = mia.split('/').pop();
    assert.ok(await p.getByRole('button', { name: 'Presentar la declaración' }).isDisabled());
    const hoja = await p.request.get(`${mia}/hoja`);
    assert.equal(hoja.headers()['content-type'], 'application/pdf');
    fs.writeFileSync(path.join(CAPTURAS, 'portal-hoja.pdf'), await hoja.body());
    ok('sin la firma y la constancia no se puede presentar; la hoja para firmar se descarga');

    // La oficina no ve lo que todavía no se presentó.
    await o.goto(`${WEB}/comercio/ddjj`);
    await o.getByText('Todavía no se presentó ninguna.').waitFor();

    await p.waitForLoadState('networkidle');
    await subir(p, 'Declaración jurada firmada');
    await subir(p, 'Constancia de inscripción en ARCA');
    await foto(p, '6-pasos');
    await p.getByRole('button', { name: 'Presentar la declaración' }).click();
    await p.getByRole('link', { name: 'Descargar comprobante' }).waitFor();
    await foto(p, '7-presentada');
    const comprobante = await p.request.get(`${mia}/comprobante`);
    assert.equal(comprobante.headers()['content-type'], 'application/pdf');
    fs.writeFileSync(path.join(CAPTURAS, 'portal-comprobante.pdf'), await comprobante.body());
    assert.ok((await correo(MAIL, /presentada/)).includes('/mi-cuenta/declaraciones/'));
    ok('la presenta desde el celular, con comprobante y aviso por correo');

    // --- Otra cuenta y otra oficina ---
    const ajena = await nueva();
    await crearCuenta(ajena, OTRO_MAIL);
    await enviar(ajena);
    await confirmar(ajena, OTRO_MAIL);
    await enviar(ajena);
    await ajena.waitForURL(`${WEB}/mi-cuenta`);
    assert.equal(await ajena.getByText('Panadería').count(), 0);
    await ajena.goto(mia);
    assert.equal(await ajena.getByText('Panadería').count(), 0);
    assert.equal((await ajena.request.get(`${mia}/comprobante`)).status(), 404);
    await ajena.goto(`${WEB}/comercio/ddjj`);
    assert.ok(ajena.url().startsWith(KEYCLOAK), 'la cuenta del comercio no entra al sistema');
    ok('otra cuenta no ve nada de esta, ni entra al sistema del municipio');
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(`${WEB}/comercio/ddjj/${id}`);
    await compras.getByText('No tenés acceso a Comercio.').waitFor();
    assert.equal(await compras.getByText('Panadería').count(), 0);
    ok('otra oficina no ve las declaraciones');

    // --- La oficina pide una corrección ---
    await o.goto(`${WEB}/comercio/ddjj`);
    await o.waitForLoadState('networkidle');
    await foto(o, '9-bandeja');
    await o.getByRole('searchbox').or(o.getByLabel('Buscar')).first().fill('30-50000000-3');
    await o.getByRole('button', { name: 'Buscar' }).click();
    await o.getByRole('link', { name: /\/2027$/ }).click();
    await o.getByText('Sin verificar en ARCA.').waitFor();
    await o.getByRole('heading', { name: 'Categoría II', exact: true }).waitFor();
    await foto(o, '10-ficha');
    ok('la oficina la ve con su categoría: un centavo por encima de $ 30.000.000 es la II');
    await o.getByRole('button', { name: 'Pedir corrección' }).click();
    await o.getByLabel(/Qué tiene que corregir/).fill('PRUEBA-E2E: la foto no se lee.');
    await o.getByRole('dialog').getByRole('button', { name: 'Pedir corrección' }).click();
    await o.getByRole('status').filter({ hasText: 'la corrija' }).waitFor();
    await correo(MAIL, /corregir/);
    await p.reload();
    await p.getByText('PRUEBA-E2E: la foto no se lee.').waitFor();
    await p.waitForLoadState('networkidle');
    await subir(p, 'Declaración jurada firmada');
    await p.getByRole('button', { name: 'Presentar la declaración' }).click();
    await p.getByRole('link', { name: 'Descargar comprobante' }).waitFor();
    ok('el comercio corrige y la vuelve a presentar');

    // --- La oficina compara con ARCA y acepta ---
    await o.reload();
    await o.waitForLoadState('networkidle');
    await o.getByRole('button', { name: 'Anotar la comparación' }).click();
    await o.getByLabel('Coinciden', { exact: true }).check();
    await o.getByRole('dialog').getByRole('button', { name: 'Guardar' }).click();
    await o.getByText('Comparado a mano por').waitFor();
    await o.getByRole('button', { name: 'Aceptar', exact: true }).click();
    await o.getByRole('dialog').getByLabel('Zona').selectOption('A');
    await foto(o, '11-aceptar');
    await o.getByRole('dialog').getByRole('button', { name: 'Aceptar' }).click();
    await o.getByRole('button', { name: 'Volver a revisar' }).waitFor();
    await correo(MAIL, /aceptada/);
    ok('la oficina anota la comparación con ARCA, acepta y el comercio recibe el aviso');

    // --- Rectificativa ---
    await p.reload();
    await p.waitForLoadState('networkidle');
    await p.getByRole('button', { name: 'Corregir lo presentado' }).click();
    await p.getByRole('button', { name: 'Corregir', exact: true }).click();
    await p.waitForURL(/\/datos$/);
    await p.getByLabel('Facturación del período').fill('30.000.000');
    await p.getByRole('button', { name: 'Guardar y seguir' }).click();
    await p.waitForURL(/declaraciones\/[0-9a-f-]{36}$/);
    await p.waitForLoadState('networkidle');
    await subir(p, 'Declaración jurada firmada');
    if (await p.getByText('Falta subir: Constancia').count()) await subir(p, 'Constancia de inscripción en ARCA');
    await p.getByRole('button', { name: 'Presentar la declaración' }).click();
    await p.getByText(/Corrige la n\.º/).waitFor();
    await o.reload();
    await o.getByText('Reemplazada', { exact: true }).first().waitFor();
    ok('la rectificativa conserva la anterior como reemplazada');

    // --- Carga en papel ---
    await o.goto(`${WEB}/comercio/ddjj/nueva?anio=2027`);
    await o.getByLabel('CUIT').fill('30-50000000-3');
    await o.getByLabel(/Nombre o razón social/).fill('PRUEBA-E2E Panadería SRL');
    await o.getByLabel('Nombre del comercio').fill('PRUEBA-E2E Sucursal');
    await o.getByLabel('Domicilio del local').fill('Calle PRUEBA 72');
    await o.getByLabel('Facturación del período').fill('1.000.000');
    await o.getByLabel('Nombre y apellido').fill('Marta PRUEBA-E2E');
    await o.getByLabel('DNI').fill('20000071');
    await o.getByLabel('Constancia de inscripción en ARCA').setInputFiles(PAPEL);
    await o.getByLabel('Declaración jurada firmada').setInputFiles(PAPEL);
    await foto(o, '12-papel');
    await o.getByRole('button', { name: 'Cargar la declaración' }).click();
    await o.getByText(', en papel').waitFor();
    const archivo = await o.getByRole('link', { name: 'Constancia de inscripción en ARCA' }).getAttribute('href');
    assert.equal((await o.request.get(`${WEB}${archivo}`)).headers()['content-type'], 'image/png');
    ok('la oficina carga una que llegó en papel y abre sus archivos');

    // --- Contraseña olvidada ---
    await p.goto(`${WEB}/mi-cuenta`);
    await p.getByRole('button', { name: 'Salir' }).click();
    await p.getByRole('heading', { name: 'La cuenta de tu comercio' }).waitFor();
    const pedir = async (mail) => {
      await p.goto(`${WEB}/mi-cuenta/ingresar`);
      await p.locator('a[href*="reset-credentials"]').click();
      await p.fill('#username', mail);
      await enviar(p);
      await p.waitForLoadState('networkidle');
      return (await p.locator('.pf-v5-c-alert, [class*=alert]').first().innerText()).trim();
    };
    const noExiste = await pedir('nadie-prueba-e2e@ejemplo.test');
    assert.equal(await pedir(MAIL), noExiste);
    const recuperar = enlace(await correo(MAIL, /contrase/i));
    await p.goto(recuperar);
    await p.waitForLoadState('networkidle');
    await p.fill('#password-new', CLAVE_NUEVA);
    await p.fill('#password-confirm', CLAVE_NUEVA);
    await enviar(p);
    await p.waitForLoadState('networkidle');
    const usado = await nueva();
    await usado.goto(recuperar);
    assert.equal(await usado.locator('#password-new').count(), 0);
    await usado.goto(`${WEB}/mi-cuenta/ingresar`);
    await usado.fill('#username', MAIL);
    await usado.fill('#password', CLAVE_NUEVA);
    await foto(usado, '13-ingreso');
    await usado.click('#kc-login');
    await usado.waitForURL(`${WEB}/mi-cuenta`);
    await foto(usado, '14-tramites-pc');
    ok('recupera la contraseña: no dice si el correo existe y el enlace sirve una vez');

    for (const q of [p, usado]) {
      await q.goto(`${WEB}/mi-cuenta`);
      const sobra = await q.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(sobra <= 0, 'no se desplaza a lo ancho');
    }
    assert.deepEqual(errores.filter((e) => !e.startsWith(KEYCLOAK) && !e.includes('404')), []);
    ok('sin errores en la consola del navegador');
    console.log(`\n${pasos} pasos OK`);
  } catch (e) {
    // Para ver en qué pantalla quedó cada uno.
    const abiertas = navegador.contexts().flatMap((c) => c.pages());
    for (const [i, q] of abiertas.entries()) {
      await q.screenshot({ path: path.join(CAPTURAS, `portal-falla-${i}.png`), fullPage: true }).catch(() => {});
    }
    throw e;
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
