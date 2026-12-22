/* Prueba de punta a punta del idioma: con el navegador en INGLÉS, las fechas se ven día/mes/año y
 * los adjuntos, los avisos de validación y el ingreso salen en castellano.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo:
 *
 *   node apps/web/e2e/idioma.cjs
 *
 * No guarda nada: abre formularios con admin.prueba y revisa lo que muestran. Nunca apuntar a
 * producción.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
for (const url of [WEB, KEYCLOAK]) {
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
const aviso = (campo) => campo.evaluate((e) => {
  e.form.requestSubmit();
  return e.validationMessage;
});

/** Pantallas del menú y sus subsecciones, para buscar campos del navegador sin reemplazar. */
async function recorrer(p) {
  const pendientes = ['/inicio'];
  const vistas = new Set();
  while (pendientes.length && vistas.size < 120) {
    const ruta = pendientes.shift();
    if (vistas.has(ruta)) continue;
    vistas.add(ruta);
    const r = await p.goto(`${WEB}${ruta}`);
    if (!(r?.headers()['content-type'] ?? '').includes('text/html')) continue;
    assert.ok(r.status() < 400, `${ruta}: ${r.status()}`);
    const nativos = await p
      .locator('input[type=date], input[type=time], input[type=month], input[type=datetime-local]')
      .count();
    assert.equal(nativos, 0, `${ruta} tiene un campo de fecha del navegador`);
    const sueltos = await p.locator('input[type=file]:not([title]):visible').count();
    assert.equal(sueltos, 0, `${ruta} tiene un campo de archivo del navegador`);
    const texto = await p.locator('body').innerText();
    assert.doesNotMatch(texto, /\b20\d{2}-\d{2}-\d{2}\b/, `${ruta} muestra una fecha sin formato`);
    const enlaces = await p.locator('a[href^="/"]').evaluateAll((as) => as.map((a) => a.getAttribute('href')));
    for (const e of enlaces) {
      const limpio = e.split(/[?#]/)[0];
      if (!/^\/(auth|proveedores|habilitacion)(\/|$)|\.\w+$|pdf|excel|descarg|exportar/.test(limpio)) pendientes.push(limpio);
    }
  }
  return vistas.size;
}

async function main() {
  const navegador = await chromium.launch({ args: ['--lang=en-US'] });
  const contexto = await navegador.newContext({ locale: 'en-US', deviceScaleFactor: 2 });
  const p = await contexto.newPage();
  const errores = [];
  p.on('pageerror', (e) => errores.push(e.message));

  console.log('Ingreso');
  await p.goto(`${WEB}/auth/login`);
  await p.waitForURL(`${KEYCLOAK}/**`);
  await p.getByRole('button', { name: 'Ingresar', exact: true }).waitFor();
  await p.getByRole('link', { name: '¿Olvidaste tu contraseña?' }).click();
  await p.getByText('te mandamos un enlace para crear una contraseña nueva').waitFor();
  await p.screenshot({ path: path.join(CAPTURAS, 'idioma-recuperar.png') });
  await p.goto(`${WEB}/auth/login`);
  await p.fill('#username', 'admin.prueba');
  await p.fill('#password', 'Prueba-Admin-2026');
  await p.getByRole('button', { name: 'Ingresar', exact: true }).click();
  await p.waitForURL(`${WEB}/**`);
  ok('el ingreso y la recuperación están en castellano');

  console.log('Fecha');
  await p.goto(`${WEB}/contabilidad/diario?desde=2026-03-01&hasta=2026-03-31`);
  const desde = p.getByLabel('Desde', { exact: true });
  assert.equal(await desde.inputValue(), '01/03/2026');
  await desde.fill('');
  await desde.pressSequentially('05032026');
  assert.equal(await desde.inputValue(), '05/03/2026');
  assert.equal(await p.locator('input[name="desde"]').inputValue(), '2026-03-05');
  ok('se escribe día/mes/año y viaja bien al servidor');
  await desde.fill('12/22/2026');
  assert.equal(await aviso(desde), 'Esa fecha no existe. Revisá el día y el mes.');
  await desde.fill('');
  assert.equal(await aviso(desde), 'Completá este campo.');
  ok('los avisos del campo están en castellano');
  await desde.fill('05/03/2026');
  await p.getByRole('button', { name: 'Abrir el calendario' }).first().click();
  const calendario = p.getByRole('dialog', { name: 'Elegir fecha' });
  await calendario.getByText('marzo de 2026').waitFor();
  await p.screenshot({ path: path.join(CAPTURAS, 'idioma-calendario.png') });
  await p.keyboard.press('ArrowDown');
  await p.keyboard.press('Enter');
  assert.equal(await desde.inputValue(), '12/03/2026');
  await p.getByRole('button', { name: 'Abrir el calendario' }).first().click();
  await calendario.getByRole('button', { name: 'Mes siguiente' }).click();
  await calendario.getByRole('button', { name: '3 de abril de 2026', exact: true }).click();
  assert.equal(await desde.inputValue(), '03/04/2026');
  await desde.fill('01/03/2026');
  await desde.press('Enter');
  await p.waitForURL(/desde=2026-03-01/);
  ok('el calendario anda con el teclado y con el mouse, y el filtro se aplica');

  console.log('Archivo');
  await p.goto(`${WEB}/configuracion`);
  const archivo = p.locator('input[type=file][name=imagen]').first();
  const marco = archivo.locator('..');
  await marco.getByText('Ningún archivo elegido').waitFor();
  assert.equal(await aviso(archivo), 'Elegí un archivo.');
  await archivo.setInputFiles({ name: 'escudo-prueba.png', mimeType: 'image/png', buffer: Buffer.from('x') });
  await marco.getByText('escudo-prueba.png').waitFor();
  assert.equal(await archivo.evaluate((e) => e.validity.valid), true, 'el aviso no deja el campo trabado');
  await marco.scrollIntoViewIfNeeded();
  await p.screenshot({ path: path.join(CAPTURAS, 'idioma-archivo.png') });
  ok('adjuntar un archivo está en castellano');

  console.log('Todas las pantallas del menú');
  const cuantas = await recorrer(p);
  assert.ok(cuantas > 20, `solo se recorrieron ${cuantas}`);
  ok(`${cuantas} pantallas sin campos del navegador ni fechas sin formato`);
  assert.deepEqual(errores, []);

  await navegador.close();
  console.log(`\nListo: ${pasos} comprobaciones.`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
