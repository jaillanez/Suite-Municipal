/* Prueba de punta a punta del asistente de IA del expediente, en un navegador real.
 *
 * Requiere los servicios de desarrollo (API :8000, web :3000, Keycloak con los usuarios de prueba)
 * y un servicio de IA FALSO: la API se arranca con MUNICIPAL_IA_BASE_URL=http://127.0.0.1:<puerto>
 * y MUNICIPAL_IA_API_KEY con cualquier valor (ver docs/desarrollo.md). Nunca usa el servicio real.
 *
 *   E2E_DB_URL=postgresql://... E2E_IA_ULTIMO=/tmp/iafalsa/ultimo.txt node apps/web/e2e/asistente.cjs
 *
 * El administrador enciende el asistente en Configuración; Mesa de Entradas arma una oficina de
 * prueba y registra la carátula 99901-ZZZ (ve el panel para resumir); Compras pide el resumen y un borrador de pase, lo
 * cambia y da el pase; se verifica lo registrado (resumen sin usar, pase «editada») y que no se
 * mandaron los nombres de quienes firmaron. Al terminar deja el asistente como estaba y borra todo.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { chromium, devices } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
const ULTIMO = process.env.E2E_IA_ULTIMO ?? '';
const ANIO = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan', year: 'numeric' }).format(
  new Date(),
);
const IDENT = `99901-ZZZ-${ANIO}`;
const COMPRAS = 'PRUEBA-E2E Compras';
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function sql(sentencia) {
  if (!DB_URL) throw new Error('Falta E2E_DB_URL (rol dueño del esquema, nunca producción).');
  return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
}

let configPrevia = null;

function limpiar() {
  if (configPrevia) {
    const [activo, oficinas, tope, dias] = configPrevia.split('|');
    sql(
      `UPDATE asistente.configuracion SET activo = ${activo === 't'}, oficinas = '${oficinas}', ` +
        `tope_mensual_usd = ${Number(tope)}, dias_parado = ${dias === '' ? 'NULL' : Number(dias)} WHERE id = 1`,
    );
  }
  const cual = "letra = 'ZZZ' OR oficina_iniciadora = 'PRBA'";
  const sub = `SELECT id FROM expedientes.expediente WHERE ${cual}`;
  sql(`DELETE FROM asistente.sugerencia WHERE expediente_id IN (${sub})`);
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql(`DELETE FROM expedientes.expediente WHERE ${cual}`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBA'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBA'");
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo = 'PRBA') + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ')",
  );
  if (previos !== '0') throw new Error('La base ya tiene la oficina PRBA o expedientes ZZZ: la prueba no corre.');
  configPrevia = sql(
    "SELECT activo || '|' || oficinas::text || '|' || tope_mensual_usd || '|' || coalesce(dias_parado::text, '') " +
      'FROM asistente.configuracion WHERE id = 1',
  );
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
    // --- El administrador enciende el asistente ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/configuracion`);
    const seccion = admin.getByRole('region', { name: 'Asistente de IA de expedientes' });
    await seccion.waitFor();
    assert.equal(await seccion.getByText('Falta configurar el servicio de IA').count(), 0);
    await seccion.getByLabel('Asistente encendido').check();
    await seccion.getByLabel(/Tope de gasto por mes/).fill('5');
    await seccion.getByLabel(/Avisar si un expediente/).fill('30');
    await seccion.getByRole('button', { name: 'Guardar' }).click();
    await seccion.getByRole('status').filter({ hasText: 'Se guardó la configuración del asistente.' }).waitFor();
    await admin.screenshot({ path: path.join(CAPTURAS, 'asistente-configuracion.png'), fullPage: true });
    ok('el administrador enciende el asistente con tope de US$ 5 y aviso a los 30 días');

    // --- Mesa de Entradas: oficina de prueba, persona y carátula ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes/oficinas`);
    await mesa.getByRole('button', { name: 'Agregar oficina' }).click();
    let d = mesa.getByRole('dialog', { name: 'Agregar oficina' });
    await d.getByLabel('Código').fill('PRBA');
    await d.getByLabel('Nombre').fill(COMPRAS);
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await mesa.getByRole('status').filter({ hasText: 'Se agregó la oficina.' }).waitFor();
    await mesa.getByRole('button', { name: 'Agregar persona' }).click();
    d = mesa.getByRole('dialog', { name: 'Agregar persona a una oficina' });
    await d.getByLabel('Oficina').selectOption({ label: COMPRAS });
    await d.getByLabel('Nombre y apellido').fill('Compras De Prueba');
    await d.getByLabel('Correo con el que ingresa').fill('compras.prueba@rivadavia.test');
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await mesa.getByRole('status').filter({ hasText: 'Se agregó a la persona a la oficina.' }).waitFor();
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99901');
    await d.getByLabel('Letra').fill('ZZZ');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Asunto').fill('Compra de insumos de prueba PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const url = mesa.url().split('?')[0];
    // Habilitado para todas las oficinas: Mesa de Entradas puede pedir el resumen (no redactar: no lo tiene).
    await mesa.getByRole('region', { name: 'Asistente' }).waitFor();
    ok(`Mesa de Entradas registra ${IDENT} en la oficina de prueba`);

    // --- Compras: resumen y borrador de pase ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(url);
    const panel = compras.getByRole('region', { name: 'Asistente' });
    await panel.getByRole('button', { name: 'Resumir el expediente' }).click();
    await panel.getByText('PRUEBA-Resumen').waitFor();
    await panel.getByText('PRUEBA-Revisar el importe').waitFor();
    ok('Compras pide el resumen y ve las advertencias');

    await panel.getByRole('button', { name: 'Hacer una pregunta' }).click();
    await panel.getByRole('button', { name: 'Preguntar' }).click();
    await panel.getByRole('alert').filter({ hasText: 'Escribí la pregunta.' }).waitFor();
    await panel.getByLabel('Preguntale al asistente').fill('¿Qué se compra?');
    await panel.getByRole('button', { name: 'Preguntar' }).click();
    await panel.getByRole('status', { name: 'Respuesta del asistente' }).getByText('PRUEBA-Respuesta').waitFor();
    ok('Compras le hace una pregunta libre y ve la respuesta');

    await compras.getByRole('button', { name: 'Dar pase' }).click();
    d = compras.getByRole('dialog', { name: 'Dar pase a otra oficina' });
    await d.getByRole('button', { name: 'Redactar' }).click();
    await d.getByRole('alert').filter({ hasText: 'Elegí primero la oficina de destino.' }).waitFor();
    await d.getByLabel('Pasar a').selectOption({ label: 'Contaduría' });
    await d.getByLabel(/Redactar con IA/).fill('para la factibilidad financiera');
    await d.getByRole('button', { name: 'Redactar' }).click();
    const providencia = d.getByLabel('Providencia');
    await d.getByText('El borrador está en el campo de arriba.').waitFor();
    assert.match(await providencia.inputValue(), /^PRUEBA-Pasen las presentes actuaciones/);
    await compras.screenshot({ path: path.join(CAPTURAS, 'asistente-borrador-pase.png'), fullPage: true });
    await d.getByRole('button', { name: 'Deshacer' }).click();
    assert.equal(await providencia.inputValue(), '');
    await d.getByRole('button', { name: 'Redactar' }).click();
    await d.getByText('El borrador está en el campo de arriba.').waitFor();
    await providencia.fill(`${await providencia.inputValue()} Urgente.`);
    await d.getByRole('button', { name: 'Dar pase', exact: true }).click();
    await compras.getByRole('status').filter({ hasText: 'Se dio el pase.' }).waitFor();
    ok('Compras pide el borrador, lo deshace, pide otro, lo cambia y da el pase');

    const filas = sql(
      "SELECT tipo || ':' || resultado FROM asistente.sugerencia WHERE expediente_id IN " +
        "(SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ') ORDER BY creada_en",
    ).split('\n');
    assert.deepEqual(filas, ['resumen:sugerida', 'pregunta:sugerida', 'pase:descartada', 'pase:editada']);
    const texto = sql(
      "SELECT a.texto FROM expedientes.actuacion a JOIN expedientes.expediente e ON e.id = a.expediente_id " +
        "WHERE e.letra = 'ZZZ' AND a.tipo = 'pase'",
    );
    assert.match(texto, /Urgente\.$/);
    ok('queda registrado: resumen sin usar, primer borrador descartado, segundo usado con cambios');

    if (ULTIMO) {
      const enviado = fs.readFileSync(ULTIMO, 'utf8');
      assert.ok(enviado.includes(IDENT) && !enviado.includes('Compras De Prueba'));
      ok('al servicio de IA va el expediente, sin el nombre de quien firmó');
    }

    // --- Celular ---
    const cel = await nueva({ ...devices['Pixel 7'] });
    await ingresar(cel, 'mesa.prueba', 'Prueba-Mesa-2026');
    await cel.goto(url);
    await cel.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    await cel.screenshot({ path: path.join(CAPTURAS, 'asistente-celular.png'), fullPage: true });
    ok('la pantalla se ve en el celular');

    assert.deepEqual(erroresConsola, [], `errores en consola: ${erroresConsola.join(' | ')}`);
    ok('sin errores en consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos OK`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
