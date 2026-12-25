/* Prueba de punta a punta del alta y la edición de contribuyentes, inmuebles y comercios, en un navegador real.
 *
 * Mismos requisitos y cuidados que rentas.cjs (servicios locales, datos ficticios PRUEBA-E2E, que se
 * borran al terminar; no corre si ya existen). Necesita E2E_DB_URL.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/rentas-registro.cjs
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

const PNG =
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const DOCUMENTOS = "'20000050', '20000051'";
const NOMENCLATURA = '990000000150';
let previa = null;

function limpiar() {
  if (previa === null) return;
  const fichas = `SELECT id FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})`;
  const comercios = `SELECT id FROM rentas.comercio WHERE contribuyente_id IN (${fichas})`;
  for (const tabla of ['cambio', 'documento']) {
    sql(
      `DELETE FROM rentas.${tabla} WHERE contribuyente_id IN (${fichas}) OR comercio_id IN (${comercios}) ` +
        `OR nomenclatura = '${NOMENCLATURA}'`,
    );
  }
  sql(`DELETE FROM rentas.comercio WHERE contribuyente_id IN (${fichas})`);
  sql(`DELETE FROM rentas.contribuyente_inmueble WHERE contribuyente_id IN (${fichas})`);
  sql(`DELETE FROM rentas.inmueble WHERE nomenclatura = '${NOMENCLATURA}'`);
  sql(`DELETE FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})`);
  sql("DELETE FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-E2E%'");
  sql(`UPDATE rentas.configuracion SET oficina_rentas = '${previa}'`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBR'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBR'");
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM rentas.contribuyente WHERE documento IN (${DOCUMENTOS})) + ` +
      "(SELECT count(*) FROM expedientes.oficina WHERE codigo = 'PRBR')",
  );
  if (ya !== '0') throw new Error('La base ya tiene datos PRUEBA-E2E: esta prueba no corre.');
  previa = sql('SELECT oficina_rentas FROM rentas.configuracion');
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES ('PRBR', 'PRUEBA-E2E Rentas', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRBR', 'contador.prueba@rivadavia.test', 'PRUEBA-E2E Rentas', true, now(), 'PRUEBA-E2E')",
  );
  sql("UPDATE rentas.configuracion SET oficina_rentas = 'PRBR'");
  sql(
    'INSERT INTO habilitaciones.solicitud (id, anio, numero, estado, origen, titular_nombre, titular_apellido, dni, ' +
      'razon_social, nombre_fantasia, calle, numero_puerta, nomenclatura_catastral, rubro, telefono, email, motivo, ' +
      "tomada_por, enlace_hash, enlace_vence_en, presentada_en, actualizado_en) VALUES (gen_random_uuid(), 1999, 50, " +
      "'RECIBIDA', 'WEB', 'LAURA', 'PRUEBA-E2E', '20000050', 'PRUEBA-E2E Kiosco', 'PRUEBA-E2E Kiosco', 'Calle PRUEBA', " +
      `'50', '${NOMENCLATURA}', 'Kiosco', '2640000000', 'prueba@ejemplo.test', '', '', 'PRUEBA-E2E-R', now(), now(), now())`,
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

const foto = (pagina, nombre) =>
  pagina.screenshot({ path: path.join(CAPTURAS, `registro-${nombre}.png`) });

/** Abre una ventana con su botón. Recién cargada, la página puede no responder al primer clic. */
async function abrir(pagina, boton, titulo = boton) {
  const d = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await d.waitFor({ timeout: 4000 });
  } catch {
    await b.click();
    await d.waitFor();
  }
  return d;
}

const aviso = (pagina, texto) => pagina.getByRole('status').filter({ hasText: texto }).waitFor();

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  let imagenes = 0;
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({
      locale: 'es-AR',
      deviceScaleFactor: 2,
      geolocation: { latitude: -31.5375, longitude: -68.598, accuracy: 12 },
      permissions: ['geolocation'],
      ...opciones,
    });
    // Las imágenes del mapa se contestan acá: la prueba no sale a Internet.
    await ctx.route(/\/\d+\/\d+\/\d+\.png$/, (r) => {
      imagenes += 1;
      return r.fulfill({ contentType: 'image/png', body: Buffer.from(PNG, 'base64') });
    });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const p = await nueva();
    await ingresar(p, 'contador.prueba', 'Prueba-Contador-2026');

    // --- Contribuyente ---
    await p.goto(`${WEB}/rentas/contribuyentes`);
    let d = await abrir(p, 'Nuevo contribuyente');
    await d.getByLabel('DNI o CUIT').fill('20.000.050');
    await d.getByLabel('Apellido y nombre, o razón social').fill('PRUEBA-E2E Laura');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await d.getByText('Cargá el celular o el correo, para poder avisarle.').waitFor();
    await d.getByLabel(/^Celular/).fill('264 4000000');
    await d.getByLabel(/^Correo/).fill('laura@prueba.test');
    await d.getByLabel(/^Domicilio/).fill('Calle PRUEBA 50');
    await foto(p, 'contribuyente');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await p.waitForURL(/contribuyentes\/personas\/[0-9a-f-]{36}/);
    const ficha = p.url();
    await p.getByRole('heading', { name: 'PRUEBA-E2E Laura' }).waitFor();
    ok('da de alta un contribuyente y abre su ficha');

    await p.goto(`${WEB}/rentas/contribuyentes`);
    d = await abrir(p, 'Nuevo contribuyente');
    await d.getByLabel('DNI o CUIT').fill('20000050');
    await d.getByLabel('Apellido y nombre, o razón social').fill('PRUEBA-E2E Otra');
    await d.getByLabel(/^Celular/).fill('264 4000000');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await d.getByText('Ya hay un contribuyente con ese DNI o CUIT.').waitFor();
    await d.getByRole('button', { name: 'Ver su ficha' }).click();
    await p.waitForURL(ficha);
    ok('avisa si el DNI ya está y lleva a su ficha');

    // --- Inmueble, con la ubicación del equipo ---
    await seccion(p, 'Inmuebles');
    d = await abrir(p, 'Nuevo inmueble');
    await d.getByLabel('Nomenclatura catastral').fill(NOMENCLATURA);
    await d.getByLabel('Calle y número').fill('Calle PRUEBA 50');
    await d.getByLabel('Edificado o baldío').selectOption('edificado');
    await d.getByLabel(/^Categoría/).selectOption('C');
    await d.getByLabel(/^Superficie/).fill('250,50');
    await d.getByRole('button', { name: 'Usar mi ubicación' }).click();
    await d.getByText('con un margen de 12 metros').waitFor();
    assert.equal(await d.getByLabel('Latitud').inputValue(), '-31.537500');
    // El mapa no pide nada afuera hasta que se abre. Sin MAPA_IMAGENES_URL no está el botón.
    const abrirMapa = d.getByRole('button', { name: 'Marcar en el mapa' });
    if (await abrirMapa.count()) {
      assert.equal(imagenes, 0);
      await abrirMapa.click();
      const mapa = d.getByRole('region', { name: 'Mapa para marcar la ubicación' });
      await mapa.getByTitle('Ubicación').waitFor();
      const c = await mapa.boundingBox();
      await mapa.click({ position: { x: c.width / 2 + 40, y: c.height / 2 + 20 } });
      assert.notEqual(await d.getByLabel('Longitud').inputValue(), '-68.598000');
      assert.ok(imagenes > 0);
      await mapa.scrollIntoViewIfNeeded();
      await foto(p, 'mapa');
      await d.getByRole('button', { name: 'Usar mi ubicación' }).click();
      await d.getByText('con un margen de 12 metros').waitFor();
      assert.equal(await d.getByLabel('Longitud').inputValue(), '-68.598000');
      await d.getByRole('button', { name: 'Cerrar el mapa' }).click();
    }
    await foto(p, 'inmueble');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await aviso(p, 'Se cargó el inmueble.');
    await p.getByRole('link', { name: 'Calle PRUEBA 50' }).click();
    await p.getByText('250,5 m²').waitFor();
    await p.getByText('-31,537500 · -68,598000').waitFor();
    d = await abrir(p, 'Modificar', `Inmueble ${NOMENCLATURA}`);
    assert.equal(await d.getByLabel(/^Superficie/).inputValue(), '250,50');
    await d.getByLabel(/^Barrio/).fill('PRUEBA-E2E Barrio');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await aviso(p, 'Se guardaron los datos.');
    await p.getByText('PRUEBA-E2E Barrio').waitFor();
    ok('carga un inmueble con su ubicación y lo modifica');

    // --- Comercio: el de Habilitaciones se une, no se repite ---
    await p.goto(`${ficha}?ver=comercios`);
    d = await abrir(p, 'Nuevo comercio');
    await d.getByLabel(/comercios de Habilitaciones/).selectOption({ label: 'PRUEBA-E2E Kiosco, Calle PRUEBA 50' });
    assert.equal(await d.getByLabel('Nombre del comercio').count(), 0);
    await d.getByLabel('Condición ante ARCA').selectOption('monotributo');
    await d.getByLabel('Inicio de actividades').fill('01/05/2026');
    await d.getByLabel('Inicio de actividades').press('Tab');
    await d.getByLabel(/^Número de comercio/).fill('PRUEBA-E2E-1');
    await foto(p, 'comercio');
    await d.getByRole('button', { name: 'Guardar' }).click();
    await aviso(p, 'Se cargó el comercio.');
    await p.getByRole('link', { name: 'PRUEBA-E2E Kiosco' }).click();
    await p.getByText('Monotributo').waitFor();
    const comercio = p.url();
    d = await abrir(p, 'Dar de baja', /^Dar de baja/);
    await d.getByLabel('Motivo').fill('PRUEBA cerró');
    await d.getByRole('button', { name: 'Dar de baja' }).click();
    await p.getByText(/^De baja desde el .*PRUEBA cerró$/).waitFor();
    d = await abrir(p, 'Volver a dar de alta');
    await d.getByRole('button', { name: 'Dar de alta', exact: true }).click();
    await aviso(p, 'Está activo de nuevo.');
    ok('une el comercio de Habilitaciones, lo da de baja y lo reactiva');

    // --- Documentación ---
    await p.goto(`${ficha}?ver=documentos`);
    const subir = async (nombre, mimeType, contenido, que) => {
      const s = await abrir(p, 'Subir documentos');
      await s.getByLabel('Qué es').fill(que);
      await s.locator('input[type=file][multiple]').first().setInputFiles([{ name: nombre, mimeType, buffer: contenido }]);
      await s.getByRole('button', { name: 'Subir', exact: true }).click();
      return s;
    };
    d = await subir('malo.pdf', 'application/pdf', Buffer.from('no es un pdf'), 'Falso');
    await d.getByText(/se aceptan PDF, fotos/).waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    const pdf = await nueva().then(async (x) => {
      await x.setContent('<h1>PRUEBA-E2E Escritura</h1>');
      return x.pdf();
    });
    await subir('escritura.pdf', 'application/pdf', pdf, 'Escritura');
    await aviso(p, 'Se subió 1 archivo.');
    await subir('frente.png', 'image/png', Buffer.from(PNG, 'base64'), 'Foto del frente');
    await p.getByRole('button', { name: 'Foto del frente', exact: true }).waitFor();
    await foto(p, 'documentos');
    await p.getByRole('button', { name: 'Foto del frente', exact: true }).click();
    const img = p.getByRole('img', { name: 'frente.png' });
    await img.waitFor();
    assert.equal(await img.evaluate((i) => i.naturalWidth), 1);
    await p.keyboard.press('Escape');
    const respuesta = p.waitForResponse((r) => r.url().includes('/documento/') && r.url().endsWith('ver=1'));
    await p.getByRole('button', { name: 'Escritura', exact: true }).click();
    const r = await respuesta;
    assert.deepEqual([r.status(), r.headers()['x-frame-options']], [200, 'SAMEORIGIN']);
    await p.getByRole('dialog', { name: 'Escritura' }).getByRole('button', { name: 'Cerrar' }).click();
    ok('sube documentos, los muestra en la pantalla y rechaza un archivo que no es lo que dice');

    const cambios = await seccion(p, 'Cambios');
    await cambios.getByText('Subió el documento «Escritura»').waitFor();
    await cambios.getByText('Celular: 264 4000000').waitFor();
    await foto(p, 'cambios');
    ok('queda quién cambió qué');

    // --- Celular ---
    const movil = await nueva({ ...devices['iPhone 13'] });
    await ingresar(movil, 'contador.prueba', 'Prueba-Contador-2026');
    for (const url of [`${WEB}/rentas/contribuyentes`, ficha, comercio, `${WEB}/rentas/contribuyentes/${NOMENCLATURA}`]) {
      await movil.goto(url);
      const sobra = await movil.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(sobra <= 0, `en el celular no se desplaza a lo ancho: ${url.replace(WEB, '')}`);
    }
    await abrir(movil, 'Modificar', `Inmueble ${NOMENCLATURA}`);
    await foto(movil, 'celular');
    ok('se usa desde el celular');

    // --- Quien no es de Rentas ---
    const documento = r.url();
    const ajeno = await nueva();
    await ingresar(ajeno, 'compras.prueba', 'Prueba-Compras-2026');
    assert.equal((await ajeno.request.get(documento)).status(), 403);
    await ajeno.goto(comercio);
    await ajeno.waitForLoadState('networkidle');
    assert.equal(await ajeno.getByText('PRUEBA-E2E Kiosco').count(), 0);
    ok('una oficina que no es de Rentas no ve ni baja nada');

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
