/* Prueba de punta a punta de Flota (mantenimiento de vehículos), en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios de prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/flota.cjs
 *
 * Todo con datos ficticios: oficinas «PRUEBA-E2E Flota» (usuario.prueba) y «PRUEBA-E2E Consulta»
 * (contador.prueba), una sede «PRUEBA-E2E Corralón» y patentes que empiezan con ZZ. El administrador
 * elige las oficinas; Flota agrega la sede, da de alta una unidad (y prueba que no se duplica),
 * la confirma, carga una VTV vencida (queda «no debe salir»), una lectura y un pedido, lo resuelve,
 * importa una planilla patrimonial (prueba y confirma), imprime el QR y lo abre sin sesión.
 * La oficina de consulta ve sin poder operar. Se revisan la base, el celular y la consola.
 *
 * Solo corre si la base no tiene ya esos datos. Al terminar los borra y deja la configuración de
 * Flota como estaba. Para borrar usa psql: dentro del contenedor de la base (por defecto) o con
 * E2E_DB_URL (rol dueño de los esquemas). Nunca apuntar a producción.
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
for (const url of [WEB, KEYCLOAK, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const OF = {
  flota: ['PRBFL', 'PRUEBA-E2E Flota', 'usuario.prueba', 'Prueba-Usuario-2026'],
  consulta: ['PRBCO', 'PRUEBA-E2E Consulta', 'contador.prueba', 'Prueba-Contador-2026'],
};
const ADMIN = ['admin.prueba', 'Prueba-Admin-2026'];
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
const SEDE = 'PRUEBA-E2E Corralón';
const PATENTE = 'ZZ 901 EE';
const PATENTE_PLANILLA = 'ZZ 902 EE';
const TELEFONO = '264 000 0000';
const CAPTURAS = path.join(__dirname, 'resultados');
fs.mkdirSync(CAPTURAS, { recursive: true });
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

const UNIDADES = "SELECT id FROM flota.unidad WHERE dominio LIKE 'ZZ9%EE' OR sede = 'PRUEBA-E2E Corralón'";
let previo = null;

function limpiar() {
  for (const t of ['pedido', 'alta_idempotencia', 'legajo', 'asignacion', 'lectura', 'documento', 'procedencia']) {
    sql(`DELETE FROM flota.${t} WHERE unidad_id IN (${UNIDADES})`);
  }
  sql(`UPDATE flota.unidad SET foto_principal_id = NULL, padre_id = NULL WHERE id IN (${UNIDADES})`);
  sql(`DELETE FROM flota.evidencia WHERE unidad_id IN (${UNIDADES})`);
  sql(`DELETE FROM flota.unidad WHERE id IN (${UNIDADES})`);
  sql("DELETE FROM flota.catalogo WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM flota.correlativo WHERE prefijo LIKE 'FL-ZZE-%'");
  if (previo) {
    sql(`UPDATE flota.configuracion SET ${previo} WHERE id = 1`);
  }
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      `(SELECT count(*) FROM (${UNIDADES}) u) + ` +
      "(SELECT count(*) FROM flota.catalogo WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba de Flota: esta prueba no corre.');
  // La configuración de Flota tal como está, para dejarla igual al final.
  previo = sql(
    "SELECT format('oficina_flota = %L, oficinas_consulta = %L::text[], telefono_contacto = %L, " +
      "actualizado_en = %L, actualizado_por = %L', oficina_flota, oficinas_consulta, telefono_contacto, " +
      'actualizado_en, actualizado_por) FROM flota.configuracion WHERE id = 1',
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
  // Si el botón se toca antes de que la página termine de cargar (hidratación), no abre nada:
  // se vuelve a tocar una vez.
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
    // --- Sin oficina asignada, la oficina de Flota no entra ---
    const fl = await nueva();
    await ingresar(fl, OF.flota[2], OF.flota[3]);
    await fl.goto(`${WEB}/flota`);
    await fl.getByText('No tenés acceso a Flota.').waitFor();
    ok('antes de configurar, la oficina de Flota no tiene acceso');

    // --- El administrador elige las oficinas y el teléfono ---
    const adm = await nueva();
    await ingresar(adm, ...ADMIN);
    await adm.goto(`${WEB}/flota/configuracion`);
    let d = await abrir(adm, 'Modificar configuración', 'Configuración de Flota');
    await d.getByLabel('Oficina de Flota (carga y opera)').selectOption(OF.flota[0]);
    await d.getByLabel(`${OF.consulta[1]} (${OF.consulta[0]})`).check();
    await d.getByLabel('Teléfono de contacto de Flota').fill(TELEFONO);
    await confirmar(adm, d, 'Guardar', 'Se guardó la configuración de Flota.');
    assert.equal(
      sql('SELECT oficina_flota || array_to_string(oficinas_consulta, \',\') || telefono_contacto FROM flota.configuracion'),
      `${OF.flota[0]}${OF.consulta[0]}${TELEFONO}`,
    );
    ok('el administrador elige la oficina de Flota, la de consulta y el teléfono (queda en la base)');

    // --- Flota agrega una sede ---
    await fl.goto(`${WEB}/flota/configuracion`);
    assert.equal(await fl.getByRole('combobox', { name: 'Oficina de Flota (carga y opera)' }).count(), 0);
    d = await abrir(fl, 'Agregar sede', 'Agregar sede');
    await d.getByLabel('Nombre').fill(SEDE);
    await d.getByLabel(/^Sigla/).fill('zze');
    await confirmar(fl, d, 'Agregar', 'Se agregó a la lista.');
    await fl.getByRole('cell', { name: SEDE, exact: true }).waitFor();
    assert.equal(sql(`SELECT sigla FROM flota.catalogo WHERE nombre = '${SEDE}'`), 'ZZE');
    ok('Flota agrega una sede con su sigla; no puede cambiar las oficinas');

    // --- Alta de unidad: se crea un borrador y un reenvío no la duplica ---
    await fl.goto(`${WEB}/flota/alta`);
    await fl.getByLabel('Patente', { exact: true }).fill(PATENTE.toLowerCase());
    await fl.getByLabel('Tipo', { exact: true }).selectOption({ label: 'Camión' });
    await fl.getByLabel(/^Sede/).selectOption(SEDE);
    await fl.getByLabel('Marca', { exact: true }).fill('PRUEBA-E2E Marca');
    await fl.getByLabel('Modelo', { exact: true }).fill('Modelo 1');
    await fl.getByLabel('Año', { exact: true }).fill('2015');
    await fl.getByLabel('Kilómetros (u horas) del tablero').fill('120500');
    await fl.getByRole('button', { name: 'Dar de alta' }).click();
    await fl.getByRole('status').filter({ hasText: 'Se dio de alta la unidad como borrador.' }).waitFor();
    // Misma patente otra vez (nuevo formulario): completa la existente, no duplica.
    await fl.goto(`${WEB}/flota/alta`);
    await fl.getByLabel('Patente', { exact: true }).fill(PATENTE);
    await fl.getByLabel('Tipo', { exact: true }).selectOption({ label: 'Camión' });
    await fl.getByLabel('Color', { exact: true }).fill('Blanco');
    await fl.getByRole('button', { name: 'Dar de alta' }).click();
    await fl.getByRole('status').filter({ hasText: 'Esa patente ya estaba en el padrón' }).waitFor();
    assert.equal(sql("SELECT count(*) || estado || color FROM flota.unidad WHERE dominio = 'ZZ901EE' GROUP BY estado, color"), '1BORRADORBlanco');
    ok('alta de unidad como borrador; repetir la patente completa la misma unidad sin duplicarla');

    // --- Confirmar el borrador ---
    await fl.goto(`${WEB}/flota/borradores`);
    await fl.getByLabel(`Elegir ${PATENTE}`).check();
    await fl.getByRole('button', { name: /^Confirmar 1 elegido/ }).click();
    await fl.getByRole('status').filter({ hasText: 'Se confirmaron 1 unidad(es).' }).waitFor();
    const codigo = sql("SELECT codigo FROM flota.unidad WHERE dominio = 'ZZ901EE'");
    assert.equal(codigo, 'FL-ZZE-CA-001');
    ok(`el borrador se confirma y recibe el código interno ${codigo}`);

    // --- Ficha: VTV vencida, lectura, pedido ---
    await fl.goto(`${WEB}/flota?q=${encodeURIComponent(PATENTE)}`);
    await fl.getByRole('link', { name: PATENTE, exact: true }).click();
    await fl.getByRole('heading', { name: PATENTE }).waitFor();
    const urlFicha = fl.url();
    d = await abrir(fl, 'Cargar documento', 'Cargar documento');
    await d.getByLabel('Documento').selectOption('VTV');
    await d.getByLabel(/^Vence el/).fill('2026-01-31');
    await confirmar(fl, d, 'Guardar', 'Se cargó el documento.');
    await fl.getByText('No debe salir: VTV vencido').waitFor();
    d = await abrir(fl, 'Registrar lectura', 'Registrar lectura');
    await d.getByLabel('Odómetro (km)').fill('121000');
    await confirmar(fl, d, 'Guardar', 'Se registró la lectura.');
    d = await abrir(fl, 'Nuevo pedido', 'Nuevo pedido de mantenimiento');
    await d.getByLabel('¿Qué le pasa?').fill('PRUEBA-E2E pierde aceite');
    await d.getByLabel('Prioridad').selectOption('ALTA');
    await confirmar(fl, d, 'Guardar', 'Se cargó el pedido');
    assert.equal(
      sql(
        "SELECT (SELECT count(*) FROM flota.documento d JOIN flota.unidad u ON u.id = d.unidad_id WHERE u.dominio = 'ZZ901EE')" +
          " || '/' || (SELECT max(valor)::int FROM flota.lectura l JOIN flota.unidad u ON u.id = l.unidad_id WHERE u.dominio = 'ZZ901EE')" +
          " || '/' || (SELECT p.estado || p.prioridad FROM flota.pedido p JOIN flota.unidad u ON u.id = p.unidad_id WHERE u.dominio = 'ZZ901EE')",
      ),
      '1/121000/NUEVAALTA',
    );
    await fl.screenshot({ path: path.join(CAPTURAS, 'flota-ficha.png'), fullPage: true });
    ok('ficha: VTV vencida marca «no debe salir»; lectura y pedido quedan en la base');

    // --- Pedidos: se resuelve ---
    await fl.goto(`${WEB}/flota/pedidos`);
    const item = fl.getByRole('listitem').filter({ hasText: 'PRUEBA-E2E pierde aceite' });
    d = await abrir(fl, item.getByRole('button', { name: /^Actualizar/ }), /^Actualizar el pedido S-/);
    await d.getByLabel('Estado').selectOption('RESUELTA');
    await confirmar(fl, d, 'Guardar', 'Se actualizó el pedido.');
    await fl.goto(`${WEB}/flota/pedidos?estado=RESUELTA`);
    await fl.getByText('PRUEBA-E2E pierde aceite').waitFor();
    ok('el pedido se marca como resuelto y aparece en el filtro');

    // --- Importar planilla patrimonial ---
    const csv = path.join(os.tmpdir(), 'flota-e2e-patrimonial.csv');
    fs.writeFileSync(csv, `Dominio;Tipo;Marca;Modelo;Año;Sede\n${PATENTE_PLANILLA};Camioneta;PRUEBA-E2E Marca;Hilux;2019;${SEDE}\nXX;Moto;;;;\n`);
    await fl.goto(`${WEB}/flota/importar`);
    const seccion = fl.getByRole('region', { name: 'Planilla patrimonial' });
    await seccion.getByLabel(/^Planilla/).setInputFiles(csv);
    await seccion.getByRole('button', { name: 'Leer planilla' }).click();
    await seccion.getByText('La planilla tiene 2 fila(s).').waitFor();
    assert.equal(await seccion.getByLabel('Dominio (patente)', { exact: true }).inputValue(), 'Dominio');
    await seccion.getByRole('button', { name: 'Probar sin guardar' }).click();
    await seccion.getByText(/Prueba \(todavía no se guardó nada\): 1 fila\(s\) correctas, 1 con error/).waitFor();
    assert.equal(sql("SELECT count(*) FROM flota.unidad WHERE dominio = 'ZZ902EE'"), '0', 'la prueba no guarda');
    await seccion.getByRole('button', { name: 'Importar 1 fila(s)' }).click();
    await fl.getByRole('status').filter({ hasText: 'Se importó la planilla patrimonial: 1 fila(s) correctas, 1 con error.' }).waitFor();
    assert.equal(sql("SELECT estado FROM flota.unidad WHERE dominio = 'ZZ902EE'"), 'BORRADOR');
    fs.rmSync(csv);
    ok('planilla patrimonial: lee columnas, sugiere el mapeo, prueba sin guardar e importa (la fila mala no entra)');

    // --- QR: hoja imprimible y página pública sin sesión ---
    const id = sql("SELECT id FROM flota.unidad WHERE dominio = 'ZZ901EE'");
    const codigoQr = sql("SELECT codigo_qr FROM flota.unidad WHERE dominio = 'ZZ901EE'");
    await fl.goto(`${WEB}/flota/qr?ids=${id}`);
    await fl.getByText(codigo, { exact: true }).waitFor();
    assert.equal(await fl.locator('li').filter({ hasText: codigo }).locator('svg').count(), 1, 'una etiqueta con su QR');
    const publica = await nueva();
    await publica.goto(`${WEB}/f/${codigoQr}`);
    await publica.getByText(PATENTE, { exact: true }).waitFor();
    await publica.getByRole('link', { name: TELEFONO }).waitFor();
    assert.equal(await publica.getByText('PRUEBA-E2E Marca').count(), 0, 'la página pública no muestra más datos');
    await publica.goto(`${WEB}/f/AAAAAAAAAA`);
    await publica.getByText('Este código no corresponde a ningún vehículo del municipio.').waitFor();
    ok('hoja de QR y página pública del QR (sin sesión, solo patente, tipo, sede y teléfono)');

    // --- La oficina de consulta ve sin operar ---
    const con = await nueva();
    await ingresar(con, OF.consulta[2], OF.consulta[3]);
    await con.goto(urlFicha);
    await con.getByRole('heading', { name: PATENTE }).waitFor();
    for (const b of ['Cargar documento', 'Nuevo pedido', 'Cambiar estado', 'Corregir datos']) {
      assert.equal(await con.getByRole('button', { name: b }).count(), 0, `consulta no ve «${b}»`);
    }
    const tabs = con.getByRole('navigation', { name: 'Secciones de Flota' });
    assert.equal(await tabs.getByRole('link', { name: 'Alta de unidad' }).count(), 0);
    await con.goto(`${WEB}/flota/importar`);
    await con.getByText('Importar planillas lo hace la oficina de Flota o un administrador.').waitFor();
    ok('la oficina de consulta ve la ficha sin botones para operar');

    // --- Celular ---
    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, OF.flota[2], OF.flota[3]);
    for (const [url, nombre] of [
      [`${WEB}/flota`, 'padron'],
      [urlFicha, 'ficha'],
      [`${WEB}/flota/alta`, 'alta'],
      [`${WEB}/flota/configuracion`, 'configuracion'],
    ]) {
      await m.goto(url);
      await m.waitForLoadState('networkidle');
      const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 1, `${nombre}: la página no se desborda en celular (sobra ${ancho}px)`);
      await m.screenshot({ path: path.join(CAPTURAS, `flota-${nombre}-celular.png`), fullPage: true });
    }
    ok('vista en celular sin desbordes (padrón, ficha, alta y configuración)');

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
    console.error('No se pudo limpiar: borrar a mano los datos de prueba de Flota y revisar su configuración.');
  }
  process.exit(1);
});
