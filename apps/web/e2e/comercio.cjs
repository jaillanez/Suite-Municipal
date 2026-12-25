/* Prueba de punta a punta de la oficina de Comercio, que comparte los contribuyentes con Rentas, en un navegador real.
 *
 * Mismos requisitos y cuidados que rentas.cjs (servicios locales, datos ficticios PRUEBA-E2E, que se
 * borran al terminar; no corre si ya existen). Necesita E2E_DB_URL.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/comercio.cjs
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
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
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}

function sql(sentencia) {
  return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
}

const DOCUMENTOS = "'20000060', '20000061'";
const INMUEBLES = ['990000000160', '990000000161'];
const HABILITACION = '00000000-0000-4000-8000-000000000160';
const OFICINAS = "'PRBR', 'PRBC'";
let previa = null;

function limpiar() {
  if (previa === null) return;
  const fichas = `SELECT id FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})`;
  const comercios = `SELECT id FROM rentas.comercio WHERE contribuyente_id IN (${fichas})`;
  const nomenclaturas = INMUEBLES.map((n) => `'${n}'`).join(', ');
  for (const tabla of ['cambio', 'documento']) {
    sql(
      `DELETE FROM rentas.${tabla} WHERE contribuyente_id IN (${fichas}) OR comercio_id IN (${comercios}) ` +
        `OR nomenclatura IN (${nomenclaturas})`,
    );
  }
  sql(`DELETE FROM rentas.comercio WHERE contribuyente_id IN (${fichas})`);
  sql(`DELETE FROM rentas.contribuyente_inmueble WHERE contribuyente_id IN (${fichas})`);
  sql(`DELETE FROM rentas.inmueble WHERE nomenclatura IN (${nomenclaturas})`);
  sql(`DELETE FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})`);
  sql(`DELETE FROM habilitaciones.inspeccion WHERE habilitacion_id = '${HABILITACION}'`);
  sql(`DELETE FROM habilitaciones.habilitacion WHERE id = '${HABILITACION}'`);
  sql(`DELETE FROM habilitaciones.solicitud WHERE id = '${HABILITACION}'`);
  sql(`UPDATE rentas.configuracion SET oficina_rentas = '${previa.rentas}', comercio_carga = ${previa.carga}, comercio_ve_deuda = ${previa.deuda}`);
  sql(`UPDATE habilitaciones.configuracion SET oficina_comercio = '${previa.comercio}'`);
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${OFICINAS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${OFICINAS})`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})) + ` +
      `(SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${OFICINAS})) + ` +
      `(SELECT count(*) FROM habilitaciones.solicitud WHERE id = '${HABILITACION}')`,
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E: esta prueba no corre.');
  const [rentas, carga, deuda] = sql(
    'SELECT oficina_rentas, comercio_carga, comercio_ve_deuda FROM rentas.configuracion',
  ).split('|');
  previa = {
    rentas,
    carga: carga === 't',
    deuda: deuda === 't',
    comercio: sql('SELECT oficina_comercio FROM habilitaciones.configuracion'),
  };
  for (const [codigo, nombre, email] of [
    ['PRBR', 'PRUEBA-E2E Rentas', 'contador.prueba@rivadavia.test'],
    ['PRBC', 'PRUEBA-E2E Comercio', 'usuario.prueba@rivadavia.test'],
  ]) {
    sql(
      'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
        `VALUES ('${codigo}', '${nombre}', true, now(), 'PRUEBA-E2E')`,
    );
    sql(
      'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
        `VALUES (gen_random_uuid(), '${codigo}', '${email}', '${nombre}', true, now(), 'PRUEBA-E2E')`,
    );
  }
  sql("UPDATE rentas.configuracion SET oficina_rentas = 'PRBR', comercio_carga = true, comercio_ve_deuda = false");
  sql("UPDATE habilitaciones.configuracion SET oficina_comercio = 'PRBC'");
  sql(
    'INSERT INTO habilitaciones.solicitud (id, anio, numero, estado, origen, titular_nombre, titular_apellido, dni, ' +
      'razon_social, nombre_fantasia, calle, numero_puerta, nomenclatura_catastral, rubro, telefono, email, motivo, ' +
      `tomada_por, enlace_hash, enlace_vence_en, presentada_en, actualizado_en) VALUES ('${HABILITACION}', 1999, 60, ` +
      "'APROBADA', 'WEB', 'MARTA', 'PRUEBA-E2E', '20000060', 'PRUEBA-E2E Panadería', 'PRUEBA-E2E Panadería', " +
      "'Calle PRUEBA', '60', '', 'Panadería', '2640000000', 'prueba@ejemplo.test', '', '', 'PRUEBA-E2E-C', now(), now(), now())",
  );
  sql(
    'INSERT INTO habilitaciones.habilitacion (id, codigo, estado, solicitud_id, nombre, rubro, domicilio, provisoria_en, ' +
      'vence_el, prorrogas_usadas, observaciones, subsanar_hasta, inspeccion_conforme, creada_en, actualizado_en) VALUES ' +
      `('${HABILITACION}', 'HAB-PRBC-0060', 'PROVISORIA', '${HABILITACION}', 'PRUEBA-E2E Panadería', 'Panadería', ` +
      "'Calle PRUEBA 60', current_date - 10, current_date + 80, 0, '', current_date + 15, false, now(), now())",
  );
  sql(
    'INSERT INTO habilitaciones.inspeccion (id, habilitacion_id, fecha, inspector, conforme, observaciones, acta_nombre, ' +
      `acta_tipo, registrada_por, registrada_en) VALUES (gen_random_uuid(), '${HABILITACION}', current_date - 2, ` +
      "'PRUEBA-E2E Inspector', false, 'Falta el matafuegos', '', '', 'PRUEBA-E2E', now())",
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

/** Abre una sección de la ficha por su pestaña y la devuelve. */
async function seccion(pagina, titulo) {
  await pagina
    .getByRole('navigation', { name: 'Secciones de la ficha' })
    .getByRole('link', { name: new RegExp(`^${titulo}`) })
    .click();
  const s = pagina.getByRole('region', { name: titulo, exact: true });
  await s.waitFor();
  return s;
}

/** Entera, sin la barra de Guardar en el medio: en una captura larga queda flotando. */
async function foto(pagina, nombre, fullPage = false) {
  const estilo = fullPage && (await pagina.addStyleTag({ content: 'form .sticky { position: static !important }' }));
  await pagina.screenshot({ path: path.join(CAPTURAS, `comercio-${nombre}.png`), fullPage });
  if (estilo) await estilo.evaluate((e) => e.remove());
}

async function formulario(pagina, nombre) {
  const f = pagina.getByRole('form', { name: nombre });
  await f.waitFor();
  await pagina.waitForLoadState('networkidle');
  return f;
}

const aviso = (pagina, texto) => pagina.getByRole('status').filter({ hasText: texto }).waitFor();

const PESTANAS = [
  'Resumen',
  'Propietarios',
  'Comercios',
  'Habilitaciones',
  'Inspecciones',
  'Padrón',
  'Callejero',
  'DDJJ',
];
const secciones = (pagina) => pagina.getByRole('navigation', { name: 'Secciones de Comercio' });
const pestanas = (pagina, nombre) =>
  pagina.getByRole('navigation', { name: nombre }).getByRole('link').allInnerTexts();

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
    const p = await nueva();
    await ingresar(p, 'usuario.prueba', 'Prueba-Usuario-2026');

    // --- El menú ---
    const menu = p.getByRole('navigation', { name: 'Menú principal' });
    await menu.getByRole('link', { name: 'Rentas', exact: true }).waitFor();
    assert.equal(await menu.getByRole('link', { name: 'Habilitaciones' }).count(), 0);
    const entrada = menu.getByRole('link', { name: 'Comercio', exact: true });
    await entrada.click();
    await p.waitForURL(`${WEB}/comercio/resumen`);
    assert.deepEqual(await pestanas(p, 'Secciones de Comercio'), PESTANAS);
    await secciones(p).getByRole('link', { name: 'Habilitaciones' }).click();
    await p.waitForURL(`${WEB}/habilitaciones`);
    assert.equal(await entrada.getAttribute('aria-current'), 'page');
    assert.deepEqual(await pestanas(p, 'Secciones de Comercio'), PESTANAS);
    await foto(p, 'habilitaciones');
    ok('Comercio está en el menú al lado de Rentas, con sus secciones');

    // --- Un propietario con dos comercios ---
    await secciones(p).getByRole('link', { name: 'Propietarios' }).click();
    await p.getByRole('link', { name: 'Nuevo propietario' }).click();
    let f = await formulario(p, 'Nuevo contribuyente');
    await f.getByLabel(/^DNI o CUIT/).fill('20000060');
    await f.getByLabel(/^Apellido/).fill('PRUEBA-E2E');
    await f.getByLabel(/^Nombres/).fill('Marta');
    await f.getByRole('button', { name: 'Guardar' }).click();
    await p.waitForURL(/\/comercio\/contribuyentes\/personas\/[0-9a-f-]{36}$/);
    const ficha = p.url();
    await seccion(p, 'Comercios');
    await p.getByRole('link', { name: 'Nuevo comercio' }).click();
    f = await formulario(p, /^Nuevo comercio de/);
    await f.getByLabel(/comercios de Habilitaciones/).selectOption({ label: 'PRUEBA-E2E Panadería, Calle PRUEBA 60' });
    await f.getByRole('button', { name: 'Guardar' }).click();
    await aviso(p, 'Se cargó el comercio.');
    await p.waitForURL(/\/comercio\/contribuyentes\/comercios\/[0-9a-f-]{36}$/);
    const comercio = p.url();
    assert.equal(
      await secciones(p).getByRole('link', { name: 'Comercios' }).getAttribute('aria-current'),
      'page',
    );
    await p.goto(`${ficha}/comercio-nuevo`);
    f = await formulario(p, /^Nuevo comercio de/);
    await f.getByLabel(/^Nombre del comercio/).fill('PRUEBA-E2E Librería');
    await f.getByRole('button', { name: 'Guardar' }).click();
    await aviso(p, 'Se cargó el comercio.');
    ok('Comercio carga un propietario y dos comercios, uno desde Habilitaciones');

    // --- Rentas ve a la misma persona y le suma dos inmuebles ---
    const r = await nueva();
    await ingresar(r, 'contador.prueba', 'Prueba-Contador-2026');
    const enRentas = ficha.replace('/comercio/', '/rentas/');
    for (const n of INMUEBLES) {
      await r.goto(`${enRentas}/inmueble-nuevo`);
      f = await formulario(r, /^Nuevo inmueble de/);
      await f.getByLabel(/^Nomenclatura catastral/).fill(n);
      await f.getByLabel('Calle').fill('Calle PRUEBA');
      await f.getByLabel('Número').fill(n.slice(-3));
      await f.getByRole('button', { name: 'Guardar' }).click();
      await aviso(r, 'Se cargó el inmueble.');
    }
    await r.goto(`${enRentas}?ver=comercios`);
    await r.getByRole('link', { name: 'PRUEBA-E2E Librería' }).waitFor();
    assert.ok((await pestanas(r, 'Secciones de la ficha')).some((t) => t.startsWith('Pagos')));
    ok('Rentas abre la misma ficha, con los dos comercios, y le carga dos inmuebles');

    // --- Las listas de Comercio ---
    await p.goto(`${WEB}/comercio/propietarios`);
    const fila = p.getByRole('listitem').filter({ hasText: '20000060' });
    await fila.getByText('2 comercios · 2 inmuebles').waitFor();
    await foto(p, 'propietarios');
    await p.getByLabel('Nombre, DNI o CUIT').fill('nadie con este nombre');
    await p.getByRole('button', { name: 'Buscar' }).click();
    await p.getByText('No hay nada que coincida.').waitFor();
    await p.getByLabel('Nombre, DNI o CUIT').fill('20.000.060');
    await p.getByRole('button', { name: 'Buscar' }).click();
    await fila.getByRole('button', { name: 'PRUEBA-E2E Marta' }).click();
    await p.waitForURL(`${ficha}?ver=comercios`);
    await p.getByRole('link', { name: 'PRUEBA-E2E Librería' }).waitFor();
    await foto(p, 'ficha');
    await p.goto(`${WEB}/comercio/comercios`);
    await p.getByLabel(/^Nombre, número/).fill('PRUEBA-E2E');
    await p.getByRole('button', { name: 'Buscar' }).click();
    await p.getByRole('link', { name: 'PRUEBA-E2E Panadería' }).waitFor();
    assert.equal(await p.getByRole('button', { name: 'PRUEBA-E2E Marta' }).count(), 2);
    await foto(p, 'comercios');
    ok('busca propietarios y comercios, y abre la ficha con todo lo suyo');

    // --- Lo que no ve ni cambia ---
    await p.goto(`${ficha}?ver=inmuebles`);
    await p.getByRole('link', { name: 'Calle PRUEBA 160' }).waitFor();
    assert.equal(await p.getByRole('link', { name: 'Nuevo inmueble' }).count(), 0);
    assert.equal(await p.getByRole('button', { name: 'Dar de baja' }).count(), 0);
    const suyas = await pestanas(p, 'Secciones de la ficha');
    for (const t of ['Trámites', 'Planes', 'Pagos']) assert.ok(!suyas.some((x) => x.startsWith(t)), t);
    await p.getByRole('link', { name: 'Calle PRUEBA 160' }).click();
    await p.waitForURL(`${WEB}/comercio/contribuyentes/${INMUEBLES[0]}`);
    await p.getByRole('region', { name: 'Datos', exact: true }).waitFor();
    assert.equal(await p.getByRole('link', { name: 'Modificar' }).count(), 0);
    assert.ok(!(await pestanas(p, 'Secciones de la ficha')).some((x) => /^(Cuotas|Planes|Trámites)/.test(x)));
    await p.goto(`${ficha}/inmueble-nuevo`);
    await p.getByText('Tu oficina no puede cambiar estos datos.').waitFor();
    ok('ve los inmuebles sin cambiarlos, y no ve la deuda ni los pagos');

    // --- Inspecciones y DDJJ ---
    await secciones(p).getByRole('link', { name: 'Inspecciones' }).click();
    const esperan = p.getByRole('region', { name: /^Esperan inspección/ });
    await esperan.getByRole('listitem').filter({ hasText: 'PRUEBA-E2E Panadería' }).waitFor();
    await p.getByRole('link', { name: /^Hechas/ }).click();
    const hechas = p.getByRole('region', { name: 'Hechas' });
    await hechas.getByRole('listitem').filter({ hasText: 'Falta el matafuegos' }).getByText('No conforme').waitFor();
    await foto(p, 'inspecciones');
    await p.getByRole('link', { name: /^Esperan inspección/ }).click();
    await esperan.getByRole('link', { name: 'PRUEBA-E2E Panadería' }).click();
    await p.getByRole('button', { name: 'Registrar inspección' }).waitFor();
    await secciones(p).getByRole('link', { name: 'DDJJ' }).click();
    await p.getByText('Todavía no está disponible.').waitFor();
    await foto(p, 'ddjj');
    ok('muestra las inspecciones que faltan y las hechas; DDJJ avisa que todavía no está');

    // --- Un administrador cambia lo que puede Comercio ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/rentas/configuracion`);
    await admin.waitForLoadState('networkidle');
    await admin.getByRole('button', { name: 'Modificar configuración' }).click();
    const d = admin.getByRole('dialog');
    await d.getByLabel('Carga y modifica contribuyentes y comercios').uncheck();
    await d.getByLabel('Ve cuotas, planes, liquidaciones y pagos').check();
    await d.getByRole('button', { name: 'Guardar' }).click();
    await admin.getByText('Carga y modifica contribuyentes y comercios: no').waitFor();
    await p.goto(ficha);
    await p.getByRole('heading', { name: 'PRUEBA-E2E Marta' }).waitFor();
    assert.equal(await p.getByRole('link', { name: 'Modificar' }).count(), 0);
    assert.ok((await pestanas(p, 'Secciones de la ficha')).some((t) => t.startsWith('Pagos')));
    await p.goto(`${WEB}/comercio/propietarios`);
    await p.getByLabel('Nombre, DNI o CUIT').waitFor();
    assert.equal(await p.getByRole('link', { name: 'Nuevo propietario' }).count(), 0);
    ok('lo que Comercio carga y ve se cambia en la configuración');
    sql('UPDATE rentas.configuracion SET comercio_carga = true, comercio_ve_deuda = false');

    // --- Celular ---
    const movil = await nueva({ ...devices['iPhone 13'] });
    await ingresar(movil, 'usuario.prueba', 'Prueba-Usuario-2026');
    for (const url of ['resumen', 'propietarios', 'comercios', 'inspecciones', 'ddjj']
      .map((x) => `${WEB}/comercio/${x}`)
      .concat(ficha, comercio, `${WEB}/habilitaciones`)) {
      await movil.goto(url);
      const sobra = await movil.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(sobra <= 0, `en el celular no se desplaza a lo ancho: ${url.replace(WEB, '')}`);
    }
    await movil.goto(`${ficha}?ver=comercios`);
    await foto(movil, 'celular');
    ok('se usa desde el celular');

    // --- Otra oficina ---
    const ajeno = await nueva();
    await ingresar(ajeno, 'compras.prueba', 'Prueba-Compras-2026');
    for (const url of [`${WEB}/comercio`, ficha, comercio, `${WEB}/comercio/inspecciones`]) {
      await ajeno.goto(url);
      await ajeno.getByText('No tenés acceso a Comercio.').waitFor();
      assert.equal(await ajeno.getByText('PRUEBA-E2E').count(), 0);
    }
    ok('quien no es de Comercio ni de Rentas no ve nada');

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
