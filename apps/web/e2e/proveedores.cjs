/* Prueba de punta a punta del registro de proveedores, en un navegador real.
 *
 * Requiere los servicios de desarrollo (infra/docker-compose.yml, con Mailpit), la API en :8000 con
 * MUNICIPAL_CORREO_MODO=smtp y el frontend en :3000. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/proveedores.cjs
 *
 * Recorre: configuración de papeles y rubros (administrador), inscripción pública sin cuenta con un
 * PDF, correo con el enlace (Mailpit), seguimiento, permisos, bandeja de revisión, observación,
 * corrección por el proveedor, inscripción final, y vista en celular. Datos ficticios con prefijo
 * PRUEBA-E2E; al terminar desactiva el papel y el rubro de prueba. Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const MAILPIT = process.env.E2E_MAILPIT_URL ?? 'http://localhost:8025';

for (const url of [WEB, KEYCLOAK, MAILPIT]) {
  if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function cuitAlAzar() {
  const pesos = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2];
  for (;;) {
    const base = `30${String(Math.floor(Math.random() * 1e8)).padStart(8, '0')}`;
    const suma = [...base].reduce((s, c, i) => s + Number(c) * pesos[i], 0);
    const dv = 11 - (suma % 11);
    if (dv === 10) continue;
    return `${base}${dv === 11 ? 0 : dv}`;
  }
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

async function mensajesPara(email) {
  const r = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${email}`)}`);
  return (await r.json()).messages ?? [];
}

async function enlaceDelUltimoCorreo(email, cantidadPrevia) {
  for (let i = 0; i < 40; i += 1) {
    const lista = await mensajesPara(email);
    if (lista.length > cantidadPrevia) {
      const r = await fetch(`${MAILPIT}/api/v1/message/${lista[0].ID}`);
      const m = await r.json();
      const enlace = m.Text.match(/http:\/\/\S+\/proveedores\/seguimiento\/\S+/);
      assert.ok(enlace, 'el correo debe traer el enlace de seguimiento');
      return { enlace: enlace[0], texto: m.Text, asunto: m.Subject };
    }
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error(`No llegó el correo a ${email}`);
}

async function main() {
  const sufijo = Math.random().toString(36).slice(2, 8);
  const papel = `PRUEBA-E2E ${sufijo} Constancia de inscripción`;
  const rubro = `PRUEBA-E2E ${sufijo} Ferretería`;
  const email = `prueba-e2e-${sufijo}@prueba.test`;
  const cuit = cuitAlAzar();
  const pdf = path.join(os.tmpdir(), `constancia-${sufijo}.pdf`);
  fs.writeFileSync(pdf, '%PDF-1.4\n% constancia ficticia de prueba\n%%EOF\n');
  const vence = new Date(Date.now() + 200 * 86400000).toISOString().slice(0, 10);

  const navegador = await chromium.launch();
  const nuevaPagina = async (opciones = {}) => (await navegador.newContext({ locale: 'es-AR', ...opciones })).newPage();

  console.log('Configuración: papeles y rubros (administrador)');
  const admin = await nuevaPagina();
  await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
  await admin.goto(`${WEB}/configuracion`);
  await admin.getByRole('button', { name: 'Agregar documento' }).click();
  let dialogo = admin.getByRole('dialog', { name: 'Agregar documento exigido' });
  await dialogo.getByLabel('Nombre del documento').fill(papel);
  await dialogo.getByLabel(/Descripción para el proveedor/).fill('Constancia vigente, ficticia para la prueba.');
  await dialogo.getByLabel('Tiene fecha de vencimiento').check();
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await admin.getByText(`Se guardó «${papel}».`).waitFor();
  ok('el administrador agrega un papel obligatorio con vencimiento');
  await admin.getByRole('button', { name: 'Agregar rubro' }).click();
  dialogo = admin.getByRole('dialog', { name: 'Agregar rubro' });
  await dialogo.getByLabel('Nombre del rubro').fill(rubro);
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await admin.getByText(`Se guardó el rubro «${rubro}».`).waitFor();
  ok('el administrador agrega un rubro');
  await admin.screenshot({ path: path.join(CAPTURAS, 'prov-configuracion.png'), fullPage: true });

  console.log('Inscripción pública, sin cuenta');
  const publico = await nuevaPagina();
  await publico.goto(`${WEB}/`);
  await publico.getByRole('link', { name: 'Inscribirme como proveedor' }).click();
  await publico.waitForURL(`${WEB}/proveedores`);
  await publico.getByRole('heading', { name: 'Inscripción en el registro de proveedores' }).waitFor();
  ok('la página pública lleva al formulario');
  await publico.getByLabel('CUIT').fill(cuit);
  await publico.getByLabel('Razón social o nombre y apellido').fill('PRUEBA-E2E Proveedora SRL');
  await publico.getByLabel('Calle y número').fill('Calle Ficticia 123');
  await publico.getByLabel('Localidad').fill('Rivadavia');
  await publico.getByLabel('Provincia').fill('San Juan');
  await publico.getByLabel('Código postal').fill('5400');
  await publico.getByLabel('Teléfono').fill('264-000-0000');
  await publico.getByLabel('Correo electrónico').fill(email);
  await publico.getByLabel('Condición frente al IVA').selectOption('responsable_inscripto');
  await publico.getByLabel('Número de Ingresos Brutos').fill('000-000000-0');
  await publico.getByLabel(rubro).check();
  const item = publico.locator('li', { hasText: papel });
  await item.locator('input[type=file]').setInputFiles(pdf);
  await item.getByLabel('Fecha de vencimiento del papel').fill(vence);
  await publico.screenshot({ path: path.join(CAPTURAS, 'prov-formulario.png'), fullPage: true });
  const previos = (await mensajesPara(email)).length;
  await publico.getByRole('button', { name: 'Enviar solicitud' }).click();
  await publico.getByRole('heading', { name: 'Solicitud enviada' }).waitFor();
  ok('el proveedor presenta la solicitud con un PDF adjunto');

  let correo = await enlaceDelUltimoCorreo(email, previos);
  assert.match(correo.texto, /Recibimos tu solicitud/);
  ok('llega el correo con el enlace de seguimiento (Mailpit)');
  await publico.goto(correo.enlace);
  await publico.getByText('Presentada, en revisión').waitFor();
  await publico.getByText('constancia-').first().waitFor();
  ok('con el enlace ve el estado y sus papeles');

  console.log('Permisos');
  const comun = await nuevaPagina();
  await ingresar(comun, 'usuario.prueba', 'Prueba-Usuario-2026');
  assert.equal(await comun.getByRole('link', { name: 'Proveedores' }).count(), 0);
  await comun.goto(`${WEB}/registro-proveedores`);
  await comun.getByText('No tenés permiso para revisar el registro de proveedores.').waitFor();
  ok('un usuario sin el rol no ve el menú ni la bandeja');
  await comun.context().close();

  console.log('Revisión: observar');
  const revisor = await nuevaPagina();
  await ingresar(revisor, 'revisor.prueba', 'Prueba-Revisor-2026');
  await revisor.getByRole('heading', { name: 'Registro de proveedores' }).waitFor();
  ok('el inicio del revisor muestra los totales del registro');
  await revisor.getByRole('link', { name: 'Proveedores' }).first().click();
  await revisor.waitForURL(`${WEB}/registro-proveedores`);
  await revisor.getByLabel(/Buscar por razón social/).fill(cuit);
  await revisor.getByRole('button', { name: 'Buscar' }).click();
  await revisor.getByRole('link', { name: /PRUEBA-E2E Proveedora SRL/ }).click();
  await revisor.getByRole('heading', { name: 'PRUEBA-E2E Proveedora SRL' }).waitFor();
  await revisor.screenshot({ path: path.join(CAPTURAS, 'prov-detalle.png'), fullPage: true });
  const enlaceArchivo = await revisor.getByRole('link', { name: /constancia-/ }).getAttribute('href');
  const archivo = await revisor.request.get(`${WEB}${enlaceArchivo}`);
  assert.equal(archivo.status(), 200);
  assert.equal(archivo.headers()['content-type'], 'application/pdf');
  assert.match((await archivo.body()).toString(), /^%PDF-/);
  ok('el revisor abre el PDF presentado');

  await revisor.getByRole('button', { name: 'Observar' }).click();
  dialogo = revisor.getByRole('dialog', { name: 'Observar proveedor' });
  await dialogo.getByLabel(/Motivo/).fill('La constancia no se lee bien. Adjuntá una copia nítida.');
  let previosObs = (await mensajesPara(email)).length;
  await dialogo.getByRole('button', { name: 'Confirmar: observar' }).click();
  await revisor.getByText(/quedó «Observada, debe corregir»/).waitFor();
  ok('el revisor observa la inscripción con un motivo');

  console.log('Corrección del proveedor');
  correo = await enlaceDelUltimoCorreo(email, previosObs);
  assert.match(correo.texto, /no se lee bien/);
  await publico.goto(correo.enlace);
  await publico.getByRole('heading', { name: 'Corregí y volvé a presentar' }).waitFor();
  await publico.getByText('La constancia no se lee bien.').waitFor();
  assert.equal(await publico.getByLabel('CUIT').getAttribute('readonly'), '');
  await publico.getByLabel('Teléfono').fill('264-111-1111');
  const itemCorr = publico.locator('li', { hasText: papel });
  await itemCorr.locator('input[type=file]').setInputFiles(pdf);
  await itemCorr.getByLabel('Fecha de vencimiento del papel').fill(vence);
  await publico.screenshot({ path: path.join(CAPTURAS, 'prov-correccion.png'), fullPage: true });
  previosObs = (await mensajesPara(email)).length;
  await publico.getByRole('button', { name: 'Enviar corrección' }).click();
  await publico.getByText('Recibimos la corrección.').first().waitFor();
  ok('el proveedor corrige y vuelve a presentar con su enlace');

  console.log('Revisión: inscribir');
  correo = await enlaceDelUltimoCorreo(email, previosObs);
  await revisor.reload();
  await revisor.getByText('Presentada, en revisión').first().waitFor();
  await revisor.getByText('264-111-1111').waitFor();
  await revisor.getByRole('button', { name: 'Inscribir' }).click();
  dialogo = revisor.getByRole('dialog', { name: 'Inscribir proveedor' });
  const previosIns = (await mensajesPara(email)).length;
  await dialogo.getByRole('button', { name: 'Confirmar: inscribir' }).click();
  await revisor.getByText(/quedó «Inscripto»/).waitFor();
  ok('el revisor inscribe al proveedor');
  correo = await enlaceDelUltimoCorreo(email, previosIns);
  assert.match(correo.texto, /fue aprobada/);
  await publico.goto(correo.enlace);
  await publico.getByText('Inscripto', { exact: true }).waitFor();
  ok('el proveedor recibe la aprobación y la ve en su enlace');

  console.log('Celular');
  const movil = await nuevaPagina({ ...devices['Pixel 7'] });
  await movil.goto(`${WEB}/proveedores`);
  await movil.getByRole('button', { name: 'Enviar solicitud' }).waitFor();
  const anchoPagina = await movil.evaluate(() => document.documentElement.scrollWidth);
  const anchoVentana = await movil.evaluate(() => window.innerWidth);
  assert.ok(anchoPagina <= anchoVentana, 'el formulario no debe desbordar en el celular');
  await movil.screenshot({ path: path.join(CAPTURAS, 'prov-formulario-movil.png'), fullPage: true });
  ok('el formulario se ve sin desbordes en un celular');
  await movil.context().close();

  console.log('Limpieza');
  await admin.goto(`${WEB}/configuracion`);
  const filaPapel = admin.locator('li', { hasText: papel });
  await filaPapel.getByRole('button', { name: 'Modificar' }).click();
  dialogo = admin.getByRole('dialog', { name: `Modificar «${papel}»` });
  await dialogo.getByLabel(/Se sigue pidiendo/).uncheck();
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await admin.getByText(`Se guardó «${papel}».`).waitFor();
  const filaRubro = admin.locator('li', { hasText: rubro });
  await filaRubro.getByRole('button', { name: 'Modificar' }).click();
  dialogo = admin.getByRole('dialog', { name: `Modificar «${rubro}»` });
  await dialogo.getByLabel(/Se puede elegir en el formulario/).uncheck();
  await dialogo.getByRole('button', { name: 'Guardar' }).click();
  await admin.getByText(`Se guardó el rubro «${rubro}».`).waitFor();
  ok('el papel y el rubro de prueba quedan desactivados');

  await navegador.close();
  fs.rmSync(pdf, { force: true });
  console.log(`\n${pasos} comprobaciones correctas.`);
}

main().catch((error) => {
  console.error(`\n✗ ${error.message}`);
  process.exit(1);
});
