/* Prueba de punta a punta del ingreso (DNI y contraseña de Riva+), permisos, configuración y
 * administración de usuarios.
 *
 * Requiere los servicios de desarrollo levantados (infra/docker-compose.yml), la API en :8000 con
 * MUNICIPAL_USUARIOS_PRUEBA=true, el frontend en :3000 y los usuarios de prueba cargados (DNI
 * 99xxxxxx). Usa Playwright (no es dependencia del proyecto: ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/recorrido.cjs
 *
 * La recuperación de contraseña es de Riva+ (1908 solo enlaza a su página). Agrega una persona
 * FICTICIA con DNI 98xxxxxx desde Configuración → Usuarios y la borra al terminar (psql dentro del
 * contenedor de la base, o con E2E_DB_URL). Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const { chromium } = require('playwright');

const { dniDe } = require('./usuarios-prueba.cjs');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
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

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/`);
  await pagina.getByRole('link', { name: 'Ingresar con mi usuario' }).first().click();
  await pagina.waitForURL(`${WEB}/ingresar**`);
  await pagina.fill('#dni', dniDe(usuario));
  await pagina.fill('#password', clave);
  await pagina.click('#ingresar');
}

async function salir(pagina) {
  await pagina.getByRole('button', { name: 'Salir' }).first().click();
  await pagina.waitForURL(`${WEB}/?aviso=sesion-cerrada`);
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
    await p.waitForURL(`${WEB}/ingresar?volver=%2Finicio`);
    ok('/inicio sin sesión lleva a la pantalla de ingreso');
    await p.context().close();
  }

  console.log('Ingreso: mostrar y ocultar contraseña, datos incorrectos y recuperación');
  {
    const p = await nuevaPagina();
    await p.goto(`${WEB}/ingresar`);
    await p.getByText('misma contraseña de Riva+').waitFor();
    await p.fill('#password', 'texto-de-prueba');
    assert.equal(await p.getAttribute('#password', 'type'), 'password');
    await p.getByRole('button', { name: 'Mostrar la contraseña' }).click();
    assert.equal(await p.getAttribute('#password', 'type'), 'text');
    await p.getByRole('button', { name: 'Ocultar la contraseña' }).click();
    assert.equal(await p.getAttribute('#password', 'type'), 'password');
    ok('el botón muestra y oculta lo escrito');
    const recuperar = await p.getByRole('link', { name: '¿Olvidaste tu contraseña?' }).getAttribute('href');
    assert.equal(recuperar, 'https://rivaplus.rivadavia.gob.ar/recuperar');
    ok('«¿Olvidaste tu contraseña?» lleva a la recuperación de Riva+');
    await p.fill('#dni', '20.12');
    await p.click('#ingresar');
    await p.getByText('Escribí tu DNI, solo números').waitFor();
    ok('un DNI mal escrito se avisa sin consultar a nadie');
    // DNI de prueba inexistente y al azar: no suma intentos fallidos a los usuarios de prueba.
    const inexistente = `99${String(100000 + Math.floor(Math.random() * 899999))}`;
    await p.fill('#dni', inexistente);
    await p.fill('#password', 'clave-incorrecta');
    await p.click('#ingresar');
    await p.getByText('DNI o contraseña incorrectos.').waitFor();
    assert.equal(p.url(), `${WEB}/ingresar`);
    ok('datos incorrectos muestran un error sin decir cuál falló, y no ingresa');
    await p.screenshot({ path: path.join(CAPTURAS, 'ingreso-error.png'), fullPage: true });
    await p.context().close();
  }

  console.log('Administrador: dashboard y configuración');
  {
    const p = await nuevaPagina();
    await ingresar(p, 'admin.prueba', 'Prueba-Admin-2026');
    await p.waitForURL(`${WEB}/inicio`);
    await p.getByRole('heading', { name: 'Hola, Administración' }).waitFor();
    ok('ingresa con DNI y contraseña y ve el dashboard');
    await p.screenshot({ path: path.join(CAPTURAS, 'inicio-admin.png'), fullPage: true });
    const cookie = (await p.context().cookies()).find((c) => c.name === 'municipal_sesion');
    assert.ok(cookie && cookie.httpOnly, 'la cookie de sesión debe ser httpOnly');
    assert.ok(cookie.value.length < 3800, `cookie de sesión demasiado grande: ${cookie.value.length}`);
    ok(`cookie de sesión cifrada y httpOnly (${cookie.value.length} bytes)`);

    await p.getByRole('link', { name: 'Configuración' }).first().click();
    await p.waitForURL(`${WEB}/configuracion`);
    await p.getByRole('heading', { name: 'Documentación exigida a proveedores' }).waitFor();
    assert.equal(await p.getByText('Nombre del municipio', { exact: true }).count(), 0);
    ok('la configuración ya no ofrece cambiar el municipio ni la provincia');
    await p.screenshot({ path: path.join(CAPTURAS, 'configuracion-admin.png'), fullPage: true });

    const publico = await (await fetch(`${WEB.replace(':3000', ':8000')}/api/v1/publico/municipio`)).json();
    assert.deepEqual(publico, { municipio_nombre: 'Rivadavia', municipio_provincia: 'San Juan' });
    ok('el municipio y la provincia siguen fijos: Rivadavia, San Juan');

    console.log('Administrador: usuarios (roles por DNI)');
    const dniNuevo = `98${String(100000 + Math.floor(Math.random() * 899999))}`;
    const nombreNuevo = `Persona Ficticia E2E ${dniNuevo.slice(-4)}`;
    try {
      await p.goto(`${WEB}/configuracion`);
      await p.getByRole('link', { name: 'Administrar usuarios' }).click();
      await p.waitForURL(`${WEB}/configuracion/usuarios`);
      await p.getByText('Mesa de Entradas De Prueba', { exact: true }).waitFor();
      ok('ve la lista de usuarios con sus roles');
      await p.getByRole('button', { name: 'Agregar persona' }).click();
      const alta = p.getByRole('dialog');
      await alta.getByLabel('DNI').fill(dniNuevo.replace(/(\d{2})(\d{3})(\d{3})/, '$1.$2.$3'));
      await alta.getByLabel('Nombre y apellido').fill(nombreNuevo);
      await alta.getByLabel(/^Expedientes/).check();
      await alta.getByRole('button', { name: 'Guardar' }).click();
      await p.getByRole('status').filter({ hasText: `Se agregó a ${nombreNuevo}` }).waitFor();
      const fila = p.getByRole('listitem').filter({ hasText: nombreNuevo });
      await fila.getByText('Expedientes (Mesa de Entradas)', { exact: true }).first().waitFor();
      await fila.getByText('Todavía no ingresó').waitFor();
      assert.equal(await fila.getByText(dniNuevo).count(), 0, 'el DNI completo no debe mostrarse');
      ok('agrega una persona por DNI con sus roles (el DNI se ve enmascarado)');
      await p.screenshot({ path: path.join(CAPTURAS, 'usuarios-admin.png'), fullPage: true });
      await fila.getByRole('button', { name: 'Modificar' }).click();
      const cambio = p.getByRole('dialog').filter({ hasText: `Modificar a ${nombreNuevo}` });
      await cambio.getByLabel(/^Puede entrar a 1908/).uncheck();
      await cambio.getByRole('button', { name: 'Guardar' }).click();
      await p.getByRole('status').filter({ hasText: `Se guardaron los cambios de ${nombreNuevo}` }).waitFor();
      await p.getByRole('listitem').filter({ hasText: nombreNuevo }).getByText('Sin acceso', { exact: true }).waitFor();
      assert.equal(sql(`select activo from identidad.usuario where dni = '${dniNuevo}'`), 'f');
      ok('le quita el acceso (queda registrado en la base)');
      assert.ok(
        Number(sql(`select count(*) from auditoria.evento where accion in ('usuario_agregado','usuario_modificado') and ocurrido_en > now() - interval '5 minutes'`)) >= 2,
      );
      ok('el alta y el cambio quedan en la auditoría');
    } finally {
      sql(`delete from identidad.usuario where dni = '${dniNuevo}'`);
    }

    await salir(p);
    await p.goto(`${WEB}/inicio`);
    await p.waitForURL(`${WEB}/ingresar?volver=%2Finicio`);
    ok('al salir se cierra la sesión');
    await p.context().close();
  }

  console.log('Usuario sin rol de administrador');
  {
    const p = await nuevaPagina();
    await ingresar(p, 'usuario.prueba', 'Prueba-Usuario-2026');
    await p.waitForURL(`${WEB}/inicio`);
    await p.goto(`${WEB}/configuracion`);
    await p.getByText('Solo los administradores pueden modificarlas.').waitFor();
    assert.equal(await p.getByRole('button', { name: 'Modificar' }).count(), 0);
    ok('ve la configuración en modo lectura');
    assert.equal(await p.getByRole('link', { name: 'Administrar usuarios' }).count(), 0);
    await p.goto(`${WEB}/configuracion/usuarios`);
    await p.getByText('Solo los administradores pueden ver y asignar los roles').waitFor();
    ok('no ve ni puede abrir la administración de usuarios');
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

  await navegador.close();
  console.log(`\n${pasos} comprobaciones correctas.`);
}

main().catch((error) => {
  console.error(`\n✗ ${error.message}`);
  process.exit(1);
});
