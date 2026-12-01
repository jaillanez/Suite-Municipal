/* Prueba de punta a punta del ingreso, permisos, configuración y recuperación de contraseña.
 *
 * Requiere los servicios de desarrollo levantados (infra/docker-compose.yml), la API en :8000 y el
 * frontend en :3000. Usa Playwright (no es dependencia del proyecto: ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/recorrido.cjs
 *
 * Solo usa los usuarios de prueba del realm de desarrollo y crea un usuario descartable para la
 * recuperación de contraseña, que borra al terminar. Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const MAILPIT = process.env.E2E_MAILPIT_URL ?? 'http://localhost:8025';
const REALM = 'rivadavia';
// Credenciales del administrador de Keycloak de desarrollo (docker-compose). Solo desarrollo.
const KC_ADMIN = process.env.E2E_KC_ADMIN ?? 'admin';
const KC_ADMIN_CLAVE = process.env.E2E_KC_ADMIN_CLAVE ?? 'admin_dev';

for (const url of [WEB, KEYCLOAK, MAILPIT]) {
  if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/`);
  await pagina.getByRole('link', { name: 'Ingresar con mi usuario' }).first().click();
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
}

async function salir(pagina) {
  await pagina.getByRole('button', { name: 'Salir' }).first().click();
  await pagina.waitForURL(`${WEB}/`);
}

async function tokenAdminKeycloak() {
  const r = await fetch(`${KEYCLOAK}/realms/master/protocol/openid-connect/token`, {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'password',
      client_id: 'admin-cli',
      username: KC_ADMIN,
      password: KC_ADMIN_CLAVE,
    }),
  });
  assert.equal(r.status, 200, 'No se pudo obtener el token de administración de Keycloak');
  return (await r.json()).access_token;
}

async function kc(token, metodo, ruta, cuerpo) {
  const r = await fetch(`${KEYCLOAK}/admin/realms/${REALM}${ruta}`, {
    method: metodo,
    headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
    body: cuerpo ? JSON.stringify(cuerpo) : undefined,
  });
  if (r.status >= 300) throw new Error(`Keycloak ${metodo} ${ruta}: ${r.status}`);
  return r.status === 204 || r.status === 201 ? r : r.json();
}

async function mensajesPara(email) {
  const r = await fetch(`${MAILPIT}/api/v1/search?query=${encodeURIComponent(`to:${email}`)}`);
  return (await r.json()).messages ?? [];
}

async function esperarMensaje(email, cantidadPrevia) {
  for (let i = 0; i < 30; i += 1) {
    const lista = await mensajesPara(email);
    if (lista.length > cantidadPrevia) return lista[0];
    await new Promise((res) => setTimeout(res, 500));
  }
  throw new Error(`No llegó el correo a ${email}`);
}

async function main() {
  const navegador = await chromium.launch();
  const nuevaPagina = async () => (await navegador.newContext({ locale: 'es-AR' })).newPage();

  console.log('Página pública y protección del área privada');
  {
    const p = await nuevaPagina();
    await p.goto(`${WEB}/`);
    await p.getByRole('link', { name: 'Ingresar con mi usuario' }).first().waitFor();
    ok('la página pública ofrece el ingreso');
    await p.goto(`${WEB}/inicio`);
    await p.waitForURL(`${KEYCLOAK}/**`);
    ok('/inicio sin sesión lleva al login');
    await p.context().close();
  }

  console.log('Login: mostrar y ocultar contraseña');
  {
    const p = await nuevaPagina();
    await p.goto(`${WEB}/auth/login`);
    await p.waitForURL(`${KEYCLOAK}/**`);
    await p.fill('#password', 'texto-de-prueba');
    assert.equal(await p.getAttribute('#password', 'type'), 'password');
    await p.getByRole('button', { name: 'Mostrar contraseña' }).click();
    assert.equal(await p.getAttribute('#password', 'type'), 'text');
    await p.getByRole('button', { name: 'Ocultar contraseña' }).click();
    assert.equal(await p.getAttribute('#password', 'type'), 'password');
    ok('el botón muestra y oculta lo escrito');
    // Usuario inexistente: así la prueba no suma intentos fallidos (y bloqueos) a los de prueba.
    await p.fill('#username', 'no.existe');
    await p.fill('#password', 'clave-incorrecta');
    await p.click('#kc-login');
    await p.getByText('Usuario o contraseña incorrectos.').waitFor();
    ok('una contraseña incorrecta muestra un error y no ingresa');
    await p.context().close();
  }

  console.log('Administrador: dashboard y edición de configuración');
  {
    const p = await nuevaPagina();
    await ingresar(p, 'admin.prueba', 'Prueba-Admin-2026');
    await p.waitForURL(`${WEB}/inicio`);
    await p.getByRole('heading', { name: 'Hola, Administración' }).waitFor();
    ok('ingresa y ve el dashboard (la API validó el token real de Keycloak)');
    await p.screenshot({ path: path.join(CAPTURAS, 'inicio-admin.png'), fullPage: true });
    const cookie = (await p.context().cookies()).find((c) => c.name === 'municipal_sesion');
    assert.ok(cookie && cookie.httpOnly, 'la cookie de sesión debe ser httpOnly');
    assert.ok(cookie.value.length < 3800, `cookie de sesión demasiado grande: ${cookie.value.length}`);
    ok(`cookie de sesión cifrada y httpOnly (${cookie.value.length} bytes)`);

    await p.getByRole('link', { name: 'Configuración' }).first().click();
    await p.waitForURL(`${WEB}/configuracion`);
    const fila = p.locator('li').filter({ has: p.getByText('Nombre del municipio', { exact: true }) });
    const original = (await fila.locator('p.font-medium').innerText()).trim();
    const nuevo = `${original} (prueba e2e)`;
    await fila.getByRole('button', { name: 'Modificar' }).click();
    const dialogo = p.getByRole('dialog');
    await dialogo.getByRole('textbox').fill('   ');
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await dialogo.getByRole('alert').filter({ hasText: 'El valor es obligatorio.' }).waitFor();
    ok('un valor vacío no se guarda');
    await dialogo.getByRole('textbox').fill(nuevo);
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await fila.getByRole('status').waitFor();
    await fila.locator('p.font-medium', { hasText: nuevo }).waitFor();
    ok('modifica el nombre del municipio y ve la confirmación');
    await p.screenshot({ path: path.join(CAPTURAS, 'configuracion-admin.png'), fullPage: true });

    const publico = await (await fetch(`${WEB.replace(':3000', ':8000')}/api/v1/publico/municipio`)).json();
    assert.equal(publico.municipio_nombre, nuevo);
    ok('el cambio quedó guardado en la base');

    await fila.getByRole('button', { name: 'Modificar' }).click();
    await dialogo.getByRole('textbox').fill(original);
    await dialogo.getByRole('button', { name: 'Guardar' }).click();
    await fila.locator('p.font-medium', { hasText: new RegExp(`^${original}$`) }).waitFor();
    ok('vuelve al valor original');

    await salir(p);
    await p.goto(`${WEB}/inicio`);
    await p.waitForURL(`${KEYCLOAK}/**`);
    ok('al salir se cierra también la sesión de Keycloak');
    await p.context().close();
  }

  console.log('Usuario sin rol de administrador');
  {
    const p = await nuevaPagina();
    await ingresar(p, 'usuario.prueba', 'Prueba-Usuario-2026');
    await p.waitForURL(`${WEB}/inicio`);
    await p.goto(`${WEB}/configuracion`);
    await p.getByText('Solo los administradores pueden modificarlos.').waitFor();
    assert.equal(await p.getByRole('button', { name: 'Modificar' }).count(), 0);
    ok('ve la configuración en modo lectura');
    await p.screenshot({ path: path.join(CAPTURAS, 'configuracion-usuario.png'), fullPage: true });
    await salir(p);
    await p.context().close();
  }

  console.log('Usuario sin acceso a suite-municipal');
  {
    const p = await nuevaPagina();
    await ingresar(p, 'sin.acceso', 'Prueba-SinAcceso-2026');
    await p.waitForURL(`${WEB}/inicio`);
    await p.getByRole('heading', { name: 'Sin acceso' }).waitFor();
    assert.equal(await p.getByRole('link', { name: 'Configuración' }).count(), 0);
    ok('ve la pantalla "Sin acceso" y ningún menú');
    await p.screenshot({ path: path.join(CAPTURAS, 'sin-acceso.png'), fullPage: true });
    await salir(p);
    await p.context().close();
  }

  console.log('Recuperación de contraseña');
  const token = await tokenAdminKeycloak();
  const sufijo = Date.now();
  const usuario = `recupero.${sufijo}`;
  const email = `${usuario}@rivadavia.test`;
  const respuesta = await kc(token, 'POST', '/users', {
    username: usuario,
    email,
    emailVerified: true,
    enabled: true,
    firstName: 'Recupero',
    lastName: 'De Prueba',
    credentials: [{ type: 'password', value: `Inicial-${sufijo}`, temporary: false }],
  });
  const idUsuario = respuesta.headers.get('location').split('/').pop();
  try {
    const cliente = (await kc(token, 'GET', '/clients?clientId=suite-municipal-web'))[0];
    const rol = await kc(token, 'GET', `/clients/${cliente.id}/roles/usuario`);
    await kc(token, 'POST', `/users/${idUsuario}/role-mappings/clients/${cliente.id}`, [rol]);

    const p = await nuevaPagina();
    await p.goto(`${WEB}/auth/login`);
    await p.waitForURL(`${KEYCLOAK}/**`);
    await p.getByRole('link', { name: /olvidado tu contraseña/i }).click();
    const textoPedido = async (direccion) => {
      await p.fill('#username', direccion);
      await p.locator('form [type=submit]').click();
      return (await p.locator('body').innerText()).replace(/\s+/g, ' ');
    };
    const sinCuenta = await textoPedido(`no.existe.${sufijo}@rivadavia.test`);
    await p.goto(`${WEB}/auth/login`);
    await p.getByRole('link', { name: /olvidado tu contraseña/i }).click();
    const previos = (await mensajesPara(email)).length;
    const conCuenta = await textoPedido(email);
    const AVISO = 'En breve deberías recibir un mensaje con más instrucciones.';
    assert.ok(conCuenta.includes(AVISO) && sinCuenta.includes(AVISO), 'falta el aviso de envío');
    assert.equal(conCuenta, sinCuenta, 'la respuesta no debe revelar si el correo existe');
    ok('la respuesta es la misma para un correo registrado y uno inexistente');

    const mensaje = await esperarMensaje(email, previos);
    const detalle = await (await fetch(`${MAILPIT}/api/v1/message/${mensaje.ID}`)).json();
    const enlace = detalle.Text.match(/https?:\/\/\S+action-token\S+/)?.[0];
    assert.ok(enlace, 'el correo debe traer el enlace');
    assert.ok(new URL(enlace).searchParams.get('key'), 'el enlace lleva un token');
    ok('llega el correo con el enlace (Mailpit)');

    const clave = `Nueva-Clave-${sufijo}`;
    await p.goto(enlace);
    await p.fill('#password-new', 'corta');
    await p.fill('#password-confirm', 'corta');
    await p.locator('form [type=submit]').click();
    await p.locator('#password-new').waitFor();
    assert.match(await p.locator('body').innerText(), /longitud|caracteres|length/i);
    ok('rechaza una contraseña que no cumple la política');
    await p.fill('#password-new', clave);
    await p.fill('#password-confirm', clave);
    await p.locator('form [type=submit]').click();
    await p.waitForURL(`${WEB}/inicio`);
    await p.getByRole('heading', { name: 'Hola, Recupero' }).waitFor();
    ok('establece la nueva contraseña y entra al sistema');
    await salir(p);

    await p.goto(enlace);
    const reuso = (await p.locator('body').innerText()).replace(/\s+/g, ' ');
    assert.doesNotMatch(reuso, /Hola, Recupero/);
    assert.equal(await p.locator('#password-new').count(), 0, 'el enlace no debe servir dos veces');
    ok('el enlace no se puede volver a usar');

    await ingresar(p, usuario, clave);
    await p.waitForURL(`${WEB}/inicio`);
    ok('ingresa con la nueva contraseña');
    await p.context().close();
  } finally {
    await kc(token, 'DELETE', `/users/${idUsuario}`);
  }

  await navegador.close();
  console.log(`\n${pasos} comprobaciones correctas.`);
}

main().catch((error) => {
  console.error(`\n✗ ${error.message}`);
  process.exit(1);
});
