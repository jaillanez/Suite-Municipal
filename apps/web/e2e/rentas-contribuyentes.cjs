/* Prueba de punta a punta de los contribuyentes de Rentas (informes del sistema actual), en un navegador real.
 *
 * Mismos requisitos y cuidados que rentas.cjs (servicios locales, datos ficticios PRUEBA-E2E, que se
 * borran al terminar; no corre si ya existen). Necesita E2E_DB_URL y uv, que arma los Excel ficticios.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/rentas-contribuyentes.cjs
 *
 * Rentas sube un padrón, una cuenta corriente y los planes, busca, abre un inmueble y borra; una oficina
 * que no es de Rentas no entra.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, DB_URL]) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra «${url}»`);
  }
}

const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
const EXCEL = fs.mkdtempSync(path.join(os.tmpdir(), 'rentas-e2e-'));
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function sql(sentencia) {
  return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
}

// Los renglones ficticios de las pruebas unitarias, repetidos con otros nombres y números.
const ARMAR = `
import sys
from pathlib import Path
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_rentas_informes import cuenta, padron, planes

NOMBRES = ["ABRIL", "BENITO", "CLARA", "DARIO", "ELENA", "FABIO", "GRETA", "HUGO"]
carpeta = Path(sys.argv[1])
p, c, q = padron(), cuenta(), planes()

def otro(fila, cambios):
    return [cambios.get(i, x) for i, x in enumerate(fila)]

i = next(n for n, f in enumerate(p) if f and f[0] == "990000000001")
nuevos = [otro(p[i], {0: f"9900000001{n:02d}", 2: f"PRUEBA-E2E {x}", 13: str(n + 1)}) for n, x in enumerate(NOMBRES)]
p = [*p[:i], *nuevos, p[i + 2]]
c = [otro(f, {3: "990000000100"}) if f and f[0].startswith("Nomenclatura") else f for f in c]
c = [otro(f, {3: "PRUEBA-E2E ABRIL"}) if f and f[0].startswith("Nombre") else f for f in c]
i = next(n for n, f in enumerate(q) if "107001" in f)
nuevos = [
    otro(q[i], {0: f"9900000001{n:02d}", 1: f"PRUEBA-E2E {x}", 4: str(907001 + n), 9: str(n % 4), 10: f"PRUEBA-E2E {x}"})
    for n, x in enumerate(NOMBRES[:6])
]
q = [*q[:i], *nuevos, q[-1]]
for nombre, filas in (("padron", p), ("cuenta", c), ("planes", q)):
    (carpeta / f"{nombre}.xlsx").write_bytes(_xlsx([list(f) for f in filas]))
`;

let previa = null;

function limpiar() {
  fs.rmSync(EXCEL, { recursive: true, force: true });
  if (previa === null) return;
  sql('DELETE FROM rentas.informe'); // no había ninguno al empezar
  sql(`UPDATE rentas.configuracion SET oficina_rentas = '${previa}'`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBC'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBC'");
}

function preparar() {
  const ya = sql(
    "SELECT (SELECT count(*) FROM rentas.informe) + (SELECT count(*) FROM expedientes.oficina WHERE codigo = 'PRBC')",
  );
  if (ya !== '0') throw new Error('La base ya tiene informes de Rentas o datos PRUEBA-E2E: esta prueba no corre.');
  execFileSync('uv', ['run', 'python', '-c', ARMAR, EXCEL], {
    cwd: path.join(__dirname, '..', '..', 'api'),
    stdio: 'pipe',
  });
  previa = sql('SELECT oficina_rentas FROM rentas.configuracion');
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES ('PRBC', 'PRUEBA-E2E Rentas', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRBC', 'contador.prueba@rivadavia.test', 'PRUEBA-E2E Rentas', true, now(), 'PRUEBA-E2E')",
  );
  sql("UPDATE rentas.configuracion SET oficina_rentas = 'PRBC'");
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

/** Abre «Subir informe» (reintenta si la página todavía no respondía). */
async function abrirSubida(pagina) {
  const dialogo = pagina.getByRole('dialog', { name: 'Subir informe' });
  const boton = pagina.getByRole('button', { name: 'Subir informe', exact: true });
  await boton.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await boton.click();
    await dialogo.waitFor();
  }
  return dialogo;
}

const foto = (pagina, nombre) =>
  pagina.screenshot({ path: path.join(CAPTURAS, `contribuyentes-${nombre}.png`), fullPage: true });

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const rentas = await nueva();
    await ingresar(rentas, 'contador.prueba', 'Prueba-Contador-2026');
    await rentas.goto(`${WEB}/rentas/contribuyentes`);
    await rentas.getByText(/Todavía no hay contribuyentes/).waitFor();
    await rentas.getByRole('main').getByRole('link', { name: 'Informes subidos' }).last().click();
    await rentas.getByText('Todavía no se subió ninguno.').waitFor();

    // --- Subir: primero dice qué trae; la cuenta corriente pide la fecha ---
    for (const [archivo, titulo, trae] of [
      ['padron', 'Padrón de contribuyentes', 'Trae 8 inmuebles.'],
      ['cuenta', 'Cuenta corriente de un inmueble', 'Trae 2 cuotas.'],
      ['planes', 'Planes de pago', 'Trae 6 planes.'],
    ]) {
      const d = await abrirSubida(rentas);
      await d.locator('input[type=file]').setInputFiles(path.join(EXCEL, `${archivo}.xlsx`));
      await d.getByRole('button', { name: 'Revisar' }).click();
      await d.getByText(trae).waitFor();
      await d.getByText(titulo, { exact: true }).waitFor();
      if (archivo === 'cuenta') {
        await d.getByLabel(/^¿De qué fecha es\?/).fill('02/10/2026');
        await d.getByLabel(/^¿De qué fecha es\?/).press('Tab');
        await foto(rentas, 'subir');
      }
      await d.getByRole('button', { name: 'Subir', exact: true }).click();
      await d.waitFor({ state: 'hidden' });
      await rentas.getByText(`${titulo}, al 02/10/2026`).waitFor();
    }
    const repetido = await abrirSubida(rentas);
    await repetido.locator('input[type=file]').setInputFiles(path.join(EXCEL, 'padron.xlsx'));
    await repetido.getByRole('button', { name: 'Revisar' }).click();
    await repetido.getByRole('alert').filter({ hasText: 'ya está subido' }).waitFor();
    await repetido.getByRole('button', { name: 'Cancelar' }).click();
    await foto(rentas, 'informes');
    ok('Rentas sube los tres informes, con su fecha, y no se repiten');

    // --- Buscar y abrir un inmueble ---
    await rentas.goto(`${WEB}/rentas/contribuyentes`);
    await rentas.getByLabel(/^Nombre, DNI o CUIT/).fill('prueba-e2e');
    await rentas.getByRole('button', { name: 'Buscar' }).click();
    await rentas.getByRole('link', { name: 'PRUEBA-E2E HUGO' }).waitFor();
    assert.ok(!rentas.url().toLowerCase().includes('prueba'), 'lo buscado no queda en la dirección');
    await foto(rentas, 'buscar');
    await rentas.getByLabel(/^Nombre, DNI o CUIT/).fill('nadie con este nombre');
    await rentas.getByLabel(/^Nombre, DNI o CUIT/).press('Enter');
    await rentas.getByText(/No hay nadie que coincida/).waitFor();
    await rentas.getByLabel(/^Nombre, DNI o CUIT/).fill('9900-0000-0100');
    await rentas.getByLabel(/^Nombre, DNI o CUIT/).press('Enter');
    await rentas.getByRole('link', { name: 'PRUEBA-E2E HUGO' }).waitFor({ state: 'detached' });
    await rentas.getByRole('button', { name: 'Ver los que tienen el detalle de cuotas' }).click();
    await rentas.getByRole('button', { name: 'Buscar', exact: true }).waitFor();
    await rentas.getByRole('link', { name: 'PRUEBA-E2E ABRIL' }).click();
    await rentas.getByRole('heading', { name: 'PRUEBA-E2E ABRIL' }).waitFor();
    await rentas.getByText('2 cuotas al 02/10/2026. Hay 1 sin fecha de pago.').waitFor();
    await rentas.getByText('Plan 907001, de 11 cuotas').waitFor();
    await rentas.getByText('$ 8.250,00').waitFor();
    await foto(rentas, 'inmueble');
    await rentas.goto(`${WEB}/rentas/contribuyentes/990000000101`);
    await rentas.getByText(/Falta subir la cuenta corriente de este inmueble/).waitFor();
    await foto(rentas, 'sin-cuenta');
    ok('busca por nombre y nomenclatura, y ve el inmueble con sus planes y su cuenta');

    // --- Planes con cuotas impagas ---
    await rentas.getByRole('link', { name: 'Planes de pago' }).click();
    await rentas.getByRole('heading', { name: 'Planes con cuotas impagas (4)' }).waitFor();
    assert.equal(await rentas.getByText('3 cuotas impagas').count(), 1);
    await foto(rentas, 'planes');
    await rentas.getByRole('link', { name: 'Ver todos los planes' }).click();
    await rentas.getByRole('heading', { name: 'Todos los planes de pago (6)' }).waitFor();
    ok('lista los planes con cuotas impagas y todos');

    // --- En el celular no se desplaza a lo ancho ---
    const admin = await nueva({ ...devices['Pixel 7'] });
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    for (const ruta of ['', '/planes', '/informes', '/990000000100']) {
      await admin.goto(`${WEB}/rentas/contribuyentes${ruta}`);
      await admin.getByRole('navigation', { name: 'Secciones de Contribuyentes' }).waitFor();
      const sobra = await admin.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(sobra <= 0, `en el celular ${ruta || '/'} no se desplaza a lo ancho`);
    }
    await foto(admin, 'celular');
    ok('se usa desde el celular');

    // --- Quien no es de Rentas no entra ---
    const ajeno = await nueva();
    await ingresar(ajeno, 'compras.prueba', 'Prueba-Compras-2026');
    await ajeno.goto(`${WEB}/rentas/contribuyentes/990000000100`);
    await ajeno.waitForLoadState('networkidle');
    assert.equal(await ajeno.getByText('PRUEBA-E2E ABRIL').count(), 0);
    ok('una oficina que no es de Rentas no ve contribuyentes');

    // --- Borrar un informe se lleva sus datos ---
    await rentas.goto(`${WEB}/rentas/contribuyentes/informes`);
    await rentas.getByRole('button', { name: /^Borrar.*Padrón de contribuyentes/ }).click();
    const d = rentas.getByRole('dialog', { name: 'Borrar el informe' });
    await d.getByRole('button', { name: 'Borrar informe' }).click();
    await rentas.getByRole('status').filter({ hasText: 'Se borró el informe con todos sus datos.' }).waitFor();
    assert.equal(sql("SELECT count(*) FROM rentas.informe_inmueble WHERE titular LIKE '%HUGO'"), '0');
    ok('borrar un informe se lleva todo lo que trajo');

    assert.deepEqual(erroresConsola, []);
    ok('sin errores en la consola del navegador');
    console.log(`\n${pasos} pasos OK`);
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
