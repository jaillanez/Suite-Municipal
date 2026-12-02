/* Prueba de punta a punta de contabilidad (plan de cuentas, clasificadores y cuentas patrimoniales), en un navegador real.
 *
 * Requiere los servicios de desarrollo (infra/docker-compose.yml), la API en :8000 y el frontend en
 * :3000. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/contabilidad.cjs
 *
 * Recorre: menú, partidas cargadas desde suite-tarjeta con filtros, objetos del gasto y sectores,
 * importación de cuentas patrimoniales (planilla con error y planilla correcta), alta y baja de una
 * cuenta, modo consulta para un usuario sin el rol de contabilidad, y vista en celular.
 * Las cuentas de prueba usan el prefijo PRUEBA-E2E y se borran al terminar (con psql dentro del
 * contenedor de la base de desarrollo). Nunca apuntar a producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium, devices } = require('playwright');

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

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

function limpiar() {
  const compose = path.join(__dirname, '..', '..', '..', 'infra', 'docker-compose.yml');
  try {
    execFileSync(
      'docker',
      [
        'compose', '-f', compose, 'exec', '-T', 'db', 'psql', '-U', 'postgres', '-d', 'municipal', '-c',
        "DELETE FROM contabilidad.cuenta WHERE nombre LIKE 'PRUEBA-E2E%'",
      ],
      { stdio: 'pipe' },
    );
    return true;
  } catch {
    return false;
  }
}

async function main() {
  const base = `9${Math.floor(Math.random() * 90 + 10)}`;
  const navegador = await chromium.launch();
  try {
    // --- Contador: consulta y administración ---
    const ctx = await navegador.newContext({ locale: 'es-AR' });
    const p = await ctx.newPage();
    const erroresConsola = [];
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    await ingresar(p, 'contador.prueba', 'Prueba-Contador-2026');
    await p.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Contabilidad' }).click();
    await p.waitForURL(`${WEB}/contabilidad/partidas`);
    await p.getByRole('heading', { name: 'Plan de cuentas', level: 2 }).waitFor();
    await p.getByText(/^\d+ partidas$/).waitFor();
    const total = Number((await p.getByText(/^\d+ partidas$/).textContent()).split(' ')[0]);
    assert.ok(total >= 151, `deben verse las 151 partidas de suite-tarjeta (hay ${total})`);
    ok(`El menú lleva a Contabilidad y se ven ${total} partidas`);

    await p.fill('#f-q', 'útiles de oficina');
    await p.getByRole('button', { name: 'Buscar' }).click();
    await p.waitForURL(/q=/);
    await p.locator('li', { hasText: '2-01-02-01-01-02' }).filter({ hasText: 'UTILES DE OFICINA' }).waitFor();
    ok('La búsqueda sin tildes encuentra «UTILES DE OFICINA» (2-01-02-01-01-02)');

    await p.goto(`${WEB}/contabilidad/partidas?sector=CD`);
    const filasCd = await p.locator('li', { hasText: 'Directa · Concejo Deliberante' }).count();
    assert.ok(filasCd > 0);
    assert.equal(await p.getByText('Compartida', { exact: true }).count(), 0);
    ok(`El filtro por sector muestra ${filasCd} partidas directas del Concejo Deliberante`);

    // Abrir y cancelar la edición de una partida real (no se cambia nada).
    await p.goto(`${WEB}/contabilidad/partidas?q=20101010101`);
    await p.getByRole('button', { name: /Modificar la partida 2-01-01-01-01-01/ }).click();
    const dialogoPartida = p.getByRole('dialog', { name: /Modificar partida 2-01-01-01-01-01/ });
    await dialogoPartida.waitFor();
    assert.equal(await dialogoPartida.getByLabel('Código de la partida').getAttribute('readonly'), '');
    assert.ok(await dialogoPartida.getByLabel('Compartida (la usan varios sectores)').isChecked());
    await dialogoPartida.getByRole('button', { name: 'Cancelar' }).click();
    ok('El formulario de una partida muestra el código fijo y su asignación; Cancelar no guarda');

    await p.getByRole('link', { name: 'Objetos del gasto y sectores' }).click();
    await p.getByRole('heading', { name: 'Objetos del gasto' }).waitFor();
    for (const nombre of ['Personal', 'Bienes y Servicios', 'Transferencias', 'Mantenimiento', 'Trabajos Públicos', 'Bienes de Capital']) {
      assert.ok(await p.getByText(nombre, { exact: true }).isVisible(), nombre);
    }
    assert.ok(await p.getByText('Juzgado de Faltas Municipal (JFM)').isVisible());
    await p.screenshot({ path: path.join(CAPTURAS, 'contabilidad-clasificadores.png'), fullPage: true });
    ok('Se ven los 6 objetos del gasto y los sectores');

    // --- Cuentas patrimoniales: importación ---
    await p.getByRole('link', { name: 'Cuentas patrimoniales' }).click();
    await p.getByRole('heading', { name: 'Cuentas patrimoniales', level: 2 }).waitFor();
    const archivo = path.join(os.tmpdir(), `plan-${base}.csv`);
    const malo = `Código;Nombre;Código padre;Imputable\n${base};PRUEBA-E2E Activo;;no\n${base}.1;PRUEBA-E2E Caja;${base}.9;sí\n`;
    fs.writeFileSync(archivo, malo);
    await p.getByRole('button', { name: 'Importar planilla' }).click();
    const dialogo = p.getByRole('dialog', { name: 'Importar cuentas patrimoniales' });
    await dialogo.getByLabel('Archivo CSV').setInputFiles(archivo);
    await dialogo.getByRole('button', { name: 'Revisar planilla' }).click();
    await dialogo.getByText('No se importó ninguna cuenta').waitFor();
    assert.ok(await dialogo.getByText(`Fila 3: la cuenta superior ${base}.9 no existe`).isVisible());
    ok('Una planilla con error muestra la fila y no importa nada');

    const bueno = `Código;Nombre;Código padre;Imputable\n${base};PRUEBA-E2E Activo;;no\n${base}.1;PRUEBA-E2E Caja;${base};sí\n${base}.2;PRUEBA-E2E Bancos;${base};no\n`;
    fs.writeFileSync(archivo, bueno);
    await dialogo.getByLabel('Archivo CSV').setInputFiles(archivo);
    await dialogo.getByRole('button', { name: 'Revisar planilla' }).click();
    await dialogo.getByText('3 cuentas listas para importar').waitFor();
    await dialogo.getByRole('button', { name: 'Importar 3 cuentas' }).click();
    await dialogo.getByText('Se importaron 3 cuentas.').waitFor();
    await dialogo.getByRole('button', { name: 'Cerrar' }).click();
    await p.getByText(`PRUEBA-E2E Caja`).waitFor();
    ok('La planilla correcta se revisa, se confirma y las 3 cuentas aparecen en el plan');

    // --- Alta manual debajo de una cuenta importada ---
    await p.getByRole('button', { name: 'Agregar cuenta' }).click();
    const alta = p.getByRole('dialog', { name: 'Agregar cuenta' });
    const opcion = await alta.locator('option', { hasText: `${base}.2 PRUEBA-E2E Bancos` }).getAttribute('value');
    await alta.getByLabel('Cuenta superior').selectOption(opcion);
    assert.equal(await alta.locator('option', { hasText: `${base}.1 PRUEBA-E2E Caja` }).count(), 0, 'una imputable no se ofrece como superior');
    await alta.getByLabel('Código').fill(`${base}.2.01`);
    await alta.getByLabel('Nombre').fill('PRUEBA-E2E Banco San Juan cuenta corriente');
    await alta.getByLabel('Sí, es imputable (no puede tener cuentas debajo)').check();
    await alta.getByRole('button', { name: 'Guardar' }).click();
    await p.getByText(`Se guardó la cuenta ${base}.2.01 PRUEBA-E2E Banco San Juan cuenta corriente.`).waitFor();
    await p.locator('li', { hasText: `${base}.2.01` }).getByText('Imputable').waitFor();
    ok('Se agrega una cuenta imputable debajo de otra; las imputables no se ofrecen como superiores');

    // --- Baja: con hijas activas no se puede ---
    await p.getByRole('button', { name: `Modificar la cuenta ${base}.2`, exact: true }).click();
    const edicion = p.getByRole('dialog', { name: `Modificar cuenta ${base}.2` });
    await edicion.getByLabel(/Cuenta en uso/).uncheck();
    await edicion.getByRole('button', { name: 'Guardar' }).click();
    await edicion.getByText('La cuenta tiene cuentas activas debajo').waitFor();
    await edicion.getByRole('button', { name: 'Cancelar' }).click();
    ok('No deja dar de baja una cuenta con cuentas activas debajo, y lo explica');

    await p.getByRole('button', { name: `Modificar la cuenta ${base}.2.01`, exact: true }).click();
    const hoja = p.getByRole('dialog', { name: `Modificar cuenta ${base}.2.01` });
    await hoja.getByLabel(/Cuenta en uso/).uncheck();
    await hoja.getByRole('button', { name: 'Guardar' }).click();
    await p.locator('li', { hasText: 'PRUEBA-E2E Banco San Juan' }).getByText('Dada de baja').waitFor();
    await p.screenshot({ path: path.join(CAPTURAS, 'contabilidad-plan.png'), fullPage: true });
    ok('Una cuenta sin hijas se da de baja y queda tachada');
    assert.deepEqual(erroresConsola, [], 'no debe haber errores en la consola del navegador');
    ok('Sin errores en la consola del navegador');
    await ctx.close();

    // --- Usuario sin el rol: solo consulta ---
    const ctxU = await navegador.newContext({ locale: 'es-AR' });
    const u = await ctxU.newPage();
    await ingresar(u, 'usuario.prueba', 'Prueba-Usuario-2026');
    await u.goto(`${WEB}/contabilidad/cuentas-patrimoniales`);
    await u.getByText('PRUEBA-E2E Caja').waitFor();
    assert.equal(await u.getByRole('button', { name: 'Agregar cuenta' }).count(), 0);
    assert.equal(await u.getByRole('button', { name: 'Importar planilla' }).count(), 0);
    assert.equal(await u.getByRole('button', { name: /Modificar/ }).count(), 0);
    await u.goto(`${WEB}/contabilidad/partidas`);
    assert.equal(await u.getByRole('button', { name: 'Agregar partida' }).count(), 0);
    ok('Un usuario sin el rol de contabilidad consulta pero no ve botones para modificar');
    await ctxU.close();

    // --- Celular ---
    const ctxM = await navegador.newContext({ ...devices['iPhone 13'], locale: 'es-AR' });
    const m = await ctxM.newPage();
    await ingresar(m, 'contador.prueba', 'Prueba-Contador-2026');
    await m.goto(`${WEB}/contabilidad/partidas`);
    await m.getByText(/^\d+ partidas$/).waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `no debe haber desplazamiento horizontal (sobran ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'contabilidad-celular.png') });
    ok('En celular la lista de partidas entra en el ancho de la pantalla');
    await ctxM.close();
  } finally {
    await navegador.close();
    if (limpiar()) console.log('  · Cuentas PRUEBA-E2E borradas de la base de desarrollo');
    else console.log('  · No se pudieron borrar las cuentas PRUEBA-E2E (¿docker disponible?)');
  }
  console.log(`\n${pasos} pasos verificados.`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
