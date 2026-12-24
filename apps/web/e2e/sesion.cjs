/* Prueba de punta a punta de la duración de la sesión, en un navegador real.
 *
 * Requiere la API en :8000, el frontend en :3000 y el Keycloak de desarrollo con los usuarios de
 * prueba (ver docs/desarrollo.md): node apps/web/e2e/sesion.cjs
 *
 * Baja por unos minutos el vencimiento del token a 35 segundos en el Keycloak LOCAL, para no
 * esperar 5 minutos, y al terminar lo deja como estaba. No guarda datos en la base. Tarda
 * un minuto y medio. Nunca apuntar a producción.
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
const REALM = `${KEYCLOAK}/admin/realms/rivadavia`;
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
const VENCIDA = /Tu sesión .*venció/;
// La API acepta el token hasta 30 segundos después de vencido: 35 + 30 y un margen.
const ESPERA = 70_000;
const ok = (descripcion) => console.log(`  ✓ ${descripcion}`);

async function admin(ruta, init = {}) {
  const r = await fetch(`${KEYCLOAK}/realms/master/protocol/openid-connect/token`, {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'password',
      client_id: 'admin-cli',
      username: process.env.KC_ADMIN ?? 'admin',
      password: process.env.KC_ADMIN_CLAVE ?? 'admin_dev',
    }),
  });
  const { access_token: token } = await r.json();
  const respuesta = await fetch(`${REALM}${ruta}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
  });
  assert.ok(respuesta.ok, `Keycloak respondió ${respuesta.status} en ${ruta}`);
  return respuesta.status === 204 ? null : respuesta.json();
}
const vencimiento = (segundos) =>
  admin('', { method: 'PUT', body: JSON.stringify({ accessTokenLifespan: segundos }) });

async function ingresar(p, usuario, clave) {
  await p.fill('#username', usuario);
  await p.fill('#password', clave);
  await p.click('#kc-login');
}

async function trabajarEnTesoreria(navegador) {
  const datos = ['admin.prueba', 'Prueba-Admin-2026'];
  const p = await (await navegador.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  await p.goto(`${WEB}/auth/login?volver=/tesoreria/parte`);
  await ingresar(p, ...datos);
  await p.waitForURL(`${WEB}/tesoreria/parte`);
  await p.waitForTimeout(ESPERA);
  await p.getByRole('link', { name: 'Comisiones', exact: true }).click();
  await p.waitForURL(`${WEB}/tesoreria/comisiones`);
  await p.waitForLoadState('networkidle');
  await p.screenshot({ path: path.join(CAPTURAS, 'sesion-tesoreria.png') });
  assert.equal(await p.getByText(VENCIDA).count(), 0, 'la sesión venció al cambiar de pestaña');
  ok('con el token vencido, cambia de pestaña en Tesorería sin perder la sesión');
}

async function guardarConSesionTerminada(navegador) {
  const datos = ['mesa.prueba', 'Prueba-Mesa-2026'];
  const p = await (await navegador.newContext({ viewport: { width: 1280, height: 800 } })).newPage();
  await p.goto(`${WEB}/auth/login?volver=/expedientes/oficinas`);
  await ingresar(p, ...datos);
  await p.waitForURL(`${WEB}/expedientes/oficinas`);
  await p.getByRole('button', { name: 'Agregar oficina' }).click();
  await p.fill('#o-codigo', 'PRBS');
  await p.fill('#o-nombre', 'PRUEBA-E2E no se guarda');
  const [usuario] = await admin('/users?username=mesa.prueba&exact=true');
  await admin(`/users/${usuario.id}/logout`, { method: 'POST' });
  await p.waitForTimeout(ESPERA);
  await p.getByRole('button', { name: 'Agregar', exact: true }).click();
  await p.getByText(VENCIDA).first().waitFor();
  assert.equal(await p.inputValue('#o-nombre'), 'PRUEBA-E2E no se guarda');
  await p.screenshot({ path: path.join(CAPTURAS, 'sesion-al-guardar.png') });
  ok('con la sesión terminada, guardar avisa y conserva lo escrito');

  await p.getByRole('button', { name: 'Cancelar' }).click();
  await p.getByRole('link', { name: 'Expedientes', exact: true }).first().click();
  await p.locator('#username').waitFor();
  await ingresar(p, ...datos);
  await p.waitForURL(`${WEB}/expedientes`);
  ok('con la sesión terminada, tocar el menú lleva al ingreso y vuelve a la pantalla elegida');
}

(async () => {
  const { accessTokenLifespan: original } = await admin('');
  const navegador = await chromium.launch();
  try {
    await vencimiento(35);
    const resultados = await Promise.allSettled([
      trabajarEnTesoreria(navegador),
      guardarConSesionTerminada(navegador),
    ]);
    for (const r of resultados) if (r.status === 'rejected') console.error('  ✗', r.reason);
    if (resultados.some((r) => r.status === 'rejected')) process.exitCode = 1;
  } finally {
    await vencimiento(original);
    await navegador.close();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
