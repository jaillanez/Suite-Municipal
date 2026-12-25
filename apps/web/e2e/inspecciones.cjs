/* Prueba de punta a punta de las inspecciones de Comercio en un navegador real: padrón, ruta, el
 * inspector trabajando SIN SEÑAL, la firma, el envío al volver la conexión y la credencial.
 *
 * Necesita la web COMPILADA (`next build` y `next start`): el modo sin señal no se instala en
 * desarrollo. Datos ficticios PRUEBA-E2E que se borran al terminar; no corre si ya existen, ni si la
 * base tiene un padrón cargado. Lo que no prueba: la cámara, el GPS y el dedo de un celular real.
 *
 *   E2E_DB_URL=postgresql://… node apps/web/e2e/inspecciones.cjs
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
let pasos = 0;
function ok(descripcion) {
  pasos += 1;
  console.log(`  ✓ ${descripcion}`);
}
function sql(sentencia) {
  return execFileSync('psql', [DB_URL, '-tAc', sentencia], { stdio: 'pipe' }).toString().trim();
}

const HAB = '00000000-0000-4000-8000-000000000170';
const PADRON = ['00000000-0000-4000-8000-000000000171', '00000000-0000-4000-8000-000000000172'];
const RECLAMO = '00000000-0000-4000-8000-000000000173';
const H = 'habilitaciones';
let previa = null;

function limpiar() {
  if (previa === null) return;
  sql(`DELETE FROM ${H}.parada WHERE ruta_id IN (SELECT id FROM ${H}.ruta WHERE nombre LIKE 'PRUEBA-E2E%')`);
  sql(`DELETE FROM ${H}.ruta WHERE nombre LIKE 'PRUEBA-E2E%'`);
  const visitas = `SELECT r.id FROM ${H}.relevamiento r JOIN ${H}.inspector i ON i.id = r.inspector_id WHERE i.nombre LIKE 'PRUEBA-E2E%'`;
  sql(`DELETE FROM ${H}.relevamiento_foto WHERE relevamiento_id IN (${visitas})`);
  sql(`DELETE FROM ${H}.relevamiento WHERE id IN (${visitas})`);
  sql(`DELETE FROM ${H}.inspector WHERE nombre LIKE 'PRUEBA-E2E%'`);
  for (const t of ['inspeccion', 'habilitacion_historial']) sql(`DELETE FROM ${H}.${t} WHERE habilitacion_id = '${HAB}'`);
  sql(`DELETE FROM ${H}.habilitacion WHERE id = '${HAB}'`);
  sql(`DELETE FROM ${H}.solicitud_historial WHERE solicitud_id = '${HAB}'`);
  sql(`DELETE FROM ${H}.solicitud WHERE id = '${HAB}'`);
  sql(`DELETE FROM ${H}.derivacion WHERE id = '${RECLAMO}'`);
  const ids = PADRON.map((x) => `'${x}'`).join(', ');
  for (const t of ['padron_cambio', 'padron_foto', 'padron_nota']) sql(`DELETE FROM ${H}.${t} WHERE padron_id IN (${ids})`);
  sql(`DELETE FROM ${H}.padron WHERE id IN (${ids})`);
  sql(`DELETE FROM ${H}.item_control WHERE texto LIKE 'PRUEBA-E2E%'`);
  sql(`DELETE FROM ${H}.calle_variante WHERE calle_id IN (SELECT id FROM ${H}.calle WHERE nombre LIKE 'PRUEBA-E2E%')`);
  sql(`DELETE FROM ${H}.calle WHERE nombre LIKE 'PRUEBA-E2E%'`);
  sql(`UPDATE ${H}.configuracion SET ${previa} WHERE id = 1`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBI'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBI'");
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM ${H}.padron) + (SELECT count(*) FROM ${H}.inspector) + ` +
      `(SELECT count(*) FROM expedientes.oficina WHERE codigo = 'PRBI')`,
  );
  if (ya !== '0') throw new Error('La base ya tiene un padrón, inspectores o datos PRUEBA-E2E: esta prueba no corre.');
  previa = sql(
    "SELECT format('oficina_comercio = %L, descargo_oficina = %L, descargo_horario = %L, descargo_contacto = %L, " +
      "inspector_sin_senal_horas = %L, actualizado_en = %L, actualizado_por = %L', oficina_comercio, descargo_oficina, " +
      `descargo_horario, descargo_contacto, inspector_sin_senal_horas, actualizado_en, actualizado_por) FROM ${H}.configuracion WHERE id = 1`,
  );
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) ' +
      "VALUES ('PRBI', 'PRUEBA-E2E Comercio', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) ' +
      "VALUES (gen_random_uuid(), 'PRBI', 'usuario.prueba@rivadavia.test', 'PRUEBA-E2E Comercio', true, now(), 'PRUEBA-E2E')",
  );
  sql(`UPDATE ${H}.configuracion SET oficina_comercio = 'PRBI', descargo_oficina = '', descargo_contacto = '' WHERE id = 1`);
  for (const [i, nombre] of ['PRUEBA-E2E Almacén Muñoz', 'PRUEBA-E2E Kiosco Sur'].entries()) {
    sql(
      `INSERT INTO ${H}.padron (id, inscripcion, razon_social, nombre_titular, rubro, domicilio_declarado, lat, lon, busqueda, creado_en, actualizado_en) ` +
        `VALUES ('${PADRON[i]}', '9917${i}', '${nombre}', 'Titular PRUEBA', 'Almacén', 'PRUEBA-E2E Calle ${i + 1}', -31.53, -68.5${i}, ` +
        `'${nombre.toLowerCase().replace('é', 'e').replace('ñ', 'n').replace('-', ' ')} titular prueba 9917${i}', now(), now())`,
    );
  }
  sql(
    `INSERT INTO ${H}.solicitud (id, anio, numero, estado, origen, titular_nombre, titular_apellido, dni, razon_social, nombre_fantasia, ` +
      'calle, numero_puerta, nomenclatura_catastral, rubro, telefono, email, motivo, tomada_por, enlace_hash, enlace_vence_en, presentada_en, actualizado_en) ' +
      `VALUES ('${HAB}', 1999, 70, 'APROBADA', 'WEB', 'MARTA', 'PRUEBA-E2E', '20000070', 'PRUEBA-E2E Panadería', 'PRUEBA-E2E Panadería', ` +
      "'Calle PRUEBA', '70', '', 'Panadería', '2640000000', 'prueba@ejemplo.test', '', '', 'PRUEBA-E2E-I', now(), now(), now())",
  );
  sql(
    `INSERT INTO ${H}.habilitacion (id, codigo, estado, solicitud_id, nombre, rubro, domicilio, provisoria_en, vence_el, prorrogas_usadas, ` +
      `observaciones, inspeccion_conforme, creada_en, actualizado_en) VALUES ('${HAB}', 'HAB-PRBI-0070', 'PROVISORIA', '${HAB}', ` +
      "'PRUEBA-E2E Panadería', 'Panadería', 'Calle PRUEBA 70', current_date - 10, current_date + 80, 0, '', false, now(), now())",
  );
  sql(
    `INSERT INTO ${H}.derivacion (id, externo_id, codigo, detalle, domicilio, recibida_en) VALUES ('${RECLAMO}', '${RECLAMO}', ` +
      "'REC-PRUEBA-E2E', 'PRUEBA-E2E ruidos de noche', 'Calle PRUEBA 71', now())",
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
const foto = (pagina, nombre, fullPage = true) =>
  pagina.screenshot({ path: path.join(CAPTURAS, `inspecciones-${nombre}.png`), fullPage });
const aviso = (pagina, texto) => pagina.getByRole('status').filter({ hasText: texto }).waitFor();

async function abrir(pagina, boton, titulo) {
  await pagina.waitForLoadState('networkidle');
  await pagina.getByRole('button', { name: boton, exact: true }).first().click();
  const d = pagina.getByRole('dialog', { name: titulo });
  await d.waitFor();
  return d;
}

async function firmar(pagina) {
  const lienzo = pagina.getByRole('img', { name: 'Lugar para firmar con el dedo' });
  await lienzo.scrollIntoViewIfNeeded();
  const c = await lienzo.boundingBox();
  await pagina.mouse.move(c.x + 30, c.y + 40);
  await pagina.mouse.down();
  for (let i = 1; i <= 10; i += 1) await pagina.mouse.move(c.x + 30 + i * 15, c.y + 40 + (i % 2) * 30);
  await pagina.mouse.up();
}

/** Una foto de verdad, más grande que lo que se guarda, para ver que se achica. */
async function fotoDePrueba(pagina) {
  const base64 = await pagina.evaluate(() => {
    const c = document.createElement('canvas');
    [c.width, c.height] = [3000, 2000];
    const x = c.getContext('2d');
    for (let i = 0; i < 300; i += 1) {
      x.fillStyle = `hsl(${i * 7} 70% 50%)`;
      x.fillRect((i % 20) * 150, Math.floor(i / 20) * 134, 150, 134);
    }
    return c.toDataURL('image/jpeg', 0.95).split(',')[1];
  });
  const archivo = path.join(os.tmpdir(), 'prueba-e2e-foto.jpg');
  fs.writeFileSync(archivo, Buffer.from(base64, 'base64'));
  return archivo;
}

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const errores = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
    const p = await ctx.newPage();
    p.setDefaultTimeout(12_000);
    p.on('console', (m) => {
      if (m.type() === 'error') errores.push(`${m.text().slice(0, 300)} ${m.location().url}`);
    });
    p.on('pageerror', (e) => errores.push(`pageerror ${e.message}`.slice(0, 300)));
    return p;
  };
  try {
    // --- Quien no es inspector ---
    const movil = await nueva({
      ...devices['iPhone 13'],
      geolocation: { latitude: -31.5, longitude: -68.5 },
      permissions: ['geolocation'],
    });
    await ingresar(movil, 'compras.prueba', 'Prueba-Compras-2026');
    await movil.goto(`${WEB}/inspector`);
    await movil.getByText('Tu usuario no está cargado como inspector.').waitFor();
    ok('un usuario que no es inspector no baja nada');

    // --- Comercio: inspector, lista de control y descargo ---
    const p = await nueva();
    await ingresar(p, 'usuario.prueba', 'Prueba-Usuario-2026');
    await p.goto(`${WEB}/comercio`);
    await p.waitForURL(`${WEB}/comercio/resumen`);
    await foto(p, 'resumen');
    await p.goto(`${WEB}/comercio/inspecciones/inspectores`);
    let d = await abrir(p, 'Agregar inspector', 'Agregar un inspector');
    await d.getByLabel('Nombre y apellido').fill('PRUEBA-E2E Inspector');
    await d.getByLabel('Correo con el que ingresa a 1908').fill('compras.prueba@rivadavia.test');
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await p.getByText('compras.prueba@rivadavia.test').waitFor();
    await p.getByRole('link', { name: /^Qué se controla/ }).click();
    d = await abrir(p, 'Agregar a la lista de control', 'Agregar a la lista de control');
    await d.getByLabel('Qué se controla').fill('PRUEBA-E2E Matafuegos al día');
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await p.getByText('PRUEBA-E2E Matafuegos al día').first().waitFor();
    await foto(p, 'inspectores');
    ok('Comercio carga un inspector y lo que se controla');

    // --- Padrón: buscar y corregir ---
    await p.goto(`${WEB}/comercio/padron`);
    await p.getByLabel('Buscar').fill('munos');
    await p.getByRole('button', { name: 'Buscar' }).click();
    await p.getByRole('link', { name: 'PRUEBA-E2E Almacén Muñoz' }).waitFor();
    assert.ok(!p.url().includes('munos'), 'lo buscado no va en la dirección');
    await foto(p, 'padron');
    await p.getByRole('link', { name: 'PRUEBA-E2E Almacén Muñoz' }).click();
    await p.getByRole('heading', { name: 'PRUEBA-E2E Almacén Muñoz' }).waitFor();
    await foto(p, 'padron-ficha');
    ok('busca en el padrón con un error de tipeo y abre la ficha');

    // --- Unir la solicitud con el padrón y pedir la inspección ---
    await p.goto(`${WEB}/habilitaciones/solicitudes`);
    await p.getByLabel('Buscar').fill('20000070');
    await p.getByRole('button', { name: 'Filtrar' }).click();
    await p.getByRole('link', { name: 'SOL-1999-00070' }).click().catch(async () => p.goto(`${WEB}/habilitaciones/solicitudes/${HAB}`));
    d = await abrir(p, 'Unir el comercio del padrón', 'Unir con un comercio del padrón');
    await d.getByLabel('Nombre, inscripción, CUIT o domicilio').fill('kiosco sur');
    await d.getByRole('button', { name: 'Buscar' }).click();
    await d.getByRole('radio', { name: /Kiosco Sur/ }).check();
    await d.getByRole('button', { name: 'Guardar' }).click();
    await p.getByRole('link', { name: 'PRUEBA-E2E Kiosco Sur' }).waitFor();
    await p.goto(`${WEB}/habilitaciones/${HAB}`);
    d = await abrir(p, 'Mandar a inspeccionar', 'Mandar a inspeccionar');
    await d.getByRole('button', { name: 'Mandar', exact: true }).click();
    await p.getByText(/^Inspección pedida el/).waitFor();
    await foto(p, 'habilitacion');
    ok('une la solicitud con su comercio y manda a inspeccionar');

    // --- Armar la ruta ---
    await p.getByRole('link', { name: 'Armar una ruta' }).click();
    await p.getByRole('checkbox', { name: /PRUEBA-E2E Panadería/ }).check();
    await p.getByRole('checkbox', { name: /REC-PRUEBA-E2E/ }).check();
    await p.getByRole('button', { name: 'Buscar un comercio' }).click();
    await p.getByLabel('Nombre, inscripción, CUIT o domicilio').fill('99170');
    await p.getByRole('button', { name: 'Buscar', exact: true }).click();
    await p.getByRole('checkbox', { name: /Almacén Muñoz/ }).check();
    await p.getByLabel('Inspector').selectOption({ label: 'PRUEBA-E2E Inspector' });
    await p.getByLabel(/^Nombre \(opcional\)/).fill('PRUEBA-E2E Centro');
    await foto(p, 'armar-ruta');
    await p.getByRole('button', { name: 'Crear la ruta' }).click();
    await p.waitForURL(/\/inspecciones\/rutas\/[0-9a-f-]{36}$/);
    const urlRuta = p.url();
    await p.getByText('0 de 3 hechas').waitFor();
    await foto(p, 'ruta');
    ok('arma una ruta con la habilitación, un reclamo y un comercio del padrón');

    // --- El inspector baja todo y empieza ---
    await movil.reload();
    await movil.getByText('PRUEBA-E2E Panadería').waitFor();
    assert.equal(await movil.getByRole('button', { name: 'Relevar' }).count(), 0);
    await movil.getByRole('button', { name: 'Iniciar jornada' }).click();
    await movil.getByText('Funciona sin señal.', { exact: false }).waitFor();
    await movil.getByRole('button', { name: 'Iniciar jornada' }).waitFor({ state: 'detached' });
    await foto(movil, 'celular-ruta');
    const sobra = () => movil.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok((await sobra()) <= 0, 'la ruta no se desborda en el celular');
    ok('el inspector ve su ruta y empieza la jornada');

    // --- Sin descargo cargado no se firma ---
    const abrirParada = async (nombre) => movil.getByRole('button', { name: new RegExp(nombre) }).first().click();
    await abrirParada('Almacén Muñoz');
    await movil.getByRole('button', { name: 'Relevar' }).click();
    assert.ok(await movil.getByRole('button', { name: 'Firmó' }).isDisabled());
    await movil.goBack();
    await movil.getByRole('button', { name: 'Buscar comercio' }).waitFor();
    sql(`UPDATE ${H}.configuracion SET descargo_oficina = 'PRUEBA-E2E Oficina', descargo_contacto = '264 0000000' WHERE id = 1`);
    await movil.getByRole('button', { name: 'Actualizar' }).click();
    await movil.waitForTimeout(1500);
    ok('sin la oficina de descargos cargada no se puede firmar');

    // --- SIN SEÑAL: se cierra y se abre de nuevo, y se trabaja ---
    const jpg = await fotoDePrueba(movil);
    await movil.context().setOffline(true);
    errores.length = 0;
    await movil.goto(`${WEB}/inspector`);
    await movil.getByText('Sin señal. Podés seguir trabajando.').waitFor();
    await movil.getByText('PRUEBA-E2E Panadería').waitFor();
    ok('sin señal la página abre igual, con la ruta');

    await abrirParada('Almacén Muñoz');
    await movil.getByRole('button', { name: 'Relevar' }).click();
    await movil.getByLabel('DNI del propietario').fill('20000071');
    await movil.getByRole('button', { name: 'No cumple' }).click();
    await movil.getByLabel(/^Qué pasa/).fill('vencido');
    await movil.getByLabel('Foto de la fachada').setInputFiles(jpg);
    await movil.getByRole('img', { name: 'Foto de la fachada' }).waitFor();
    await movil.getByRole('button', { name: 'Tomar la ubicación' }).click();
    await movil.getByRole('button', { name: /^Ubicación tomada/ }).waitFor();
    await movil.waitForTimeout(800);
    await movil.reload();
    assert.equal(await movil.getByLabel('DNI del propietario').inputValue(), '20000071');
    await movil.getByRole('img', { name: 'Foto de la fachada' }).waitFor();
    ok('si se cierra el navegador, lo escrito en la visita sigue ahí');

    await movil.getByRole('button', { name: 'Guardar la visita' }).click();
    await movil.getByText('Elegí si firmó, se negó a firmar o no había nadie autorizado.').waitFor();
    await movil.getByRole('button', { name: 'Firmó' }).click();
    await firmar(movil);
    await movil.getByLabel('Calle', { exact: true }).fill('PRUEBA-E2E Calle Nueva');
    await movil.getByLabel('Número').fill('5');
    await movil.getByText('Cambió el acta después de la firma: tiene que firmar de nuevo.').waitFor();
    await movil.getByRole('button', { name: 'Guardar la visita' }).click();
    await movil.getByText('Falta la firma.').waitFor();
    await firmar(movil);
    await movil.getByLabel(/^Aclaración/).fill('Juan PRUEBA');
    await foto(movil, 'celular-visita');
    assert.ok((await sobra()) <= 0, 'la ficha no se desborda en el celular');
    await movil.getByRole('button', { name: 'Guardar la visita' }).click();
    await movil.getByText('La visita quedó guardada.').waitFor();
    ok('la firma vale solo para el acta que se leyó, y la visita se guarda sin señal');

    await abrirParada('PRUEBA-E2E Panadería');
    await movil.getByRole('button', { name: 'Con observaciones' }).click();
    await movil.getByLabel('Qué tiene que corregir').fill('Falta el cartel de salida');
    await movil.getByRole('button', { name: 'Guardar', exact: true }).click();
    await movil.getByText('Visitada, con observaciones').waitFor();
    await abrirParada('ruidos de noche|REC-PRUEBA-E2E');
    await movil.getByRole('button', { name: 'No estaba' }).click();
    await movil.getByRole('heading', { name: 'Faltan mandar 4' }).waitFor();
    await foto(movil, 'celular-sin-senal');
    assert.equal(sql(`SELECT count(*) FROM ${H}.relevamiento`), '0');

    // --- Visita de un comercio que no está en la ruta ---
    await movil.getByRole('button', { name: 'Buscar comercio' }).click();
    await movil.getByLabel(/^Nombre, titular/).fill('quiosco sur');
    await movil.getByRole('button', { name: /Kiosco Sur/ }).click();
    await movil.getByRole('button', { name: 'Se negó a firmar' }).click();
    await movil.getByLabel('Motivo').fill('PRUEBA no quiso');
    await movil.getByRole('button', { name: 'Guardar la visita' }).click();
    await movil.getByRole('heading', { name: 'Faltan mandar 5' }).waitFor();
    ok('marca resultados y visita un comercio fuera de la ruta, todo sin señal');

    // --- Vuelve la señal ---
    errores.length = 0;
    await movil.context().setOffline(false);
    await movil.getByRole('heading', { name: /Falta/ }).waitFor({ state: 'detached', timeout: 30000 });
    assert.equal(sql(`SELECT count(*) FROM ${H}.relevamiento`), '2');
    assert.equal(
      sql(`SELECT string_agg(tipo_foto, ',' ORDER BY tipo_foto) FROM ${H}.relevamiento_foto`),
      'fachada,firma',
    );
    assert.ok(Number(sql(`SELECT max(octet_length(contenido)) FROM ${H}.relevamiento_foto WHERE tipo_foto = 'fachada'`)) < 1_000_000);
    assert.equal(
      sql(`SELECT string_agg(coalesce(resultado, '-'), ',' ORDER BY orden) FROM ${H}.parada`),
      'visitada,no_estaba,visitada',
    );
    assert.equal(sql(`SELECT estado || '|' || observaciones FROM ${H}.habilitacion WHERE id = '${HAB}'`).split('|')[1], 'Falta el cartel de salida');
    assert.match(sql(`SELECT firma_texto FROM ${H}.relevamiento WHERE firma_estado = 'firmada'`), /No cumple \(vencido\)/);
    ok('al volver la señal se manda todo solo, una sola vez, con las fotos y la firma');

    await movil.reload();
    await movil.getByText('3 de 3 marcadas').waitFor();
    assert.equal(sql(`SELECT count(*) FROM ${H}.relevamiento`), '2');
    ok('volver a abrir no duplica nada');

    // --- Credencial ---
    await movil.getByRole('button', { name: 'Mi credencial' }).click();
    await movil.getByRole('img', { name: /^Código QR/ }).waitFor();
    await movil.getByLabel(/mi foto$/).setInputFiles(jpg);
    await movil.getByText('La foto quedó guardada.').waitFor();
    await foto(movil, 'celular-credencial');
    const codigo = sql(`SELECT credencial_codigo FROM ${H}.inspector WHERE nombre LIKE 'PRUEBA-E2E%'`);
    const publica = await nueva();
    await publica.goto(`${WEB}/verificar-inspector/${codigo}`);
    await publica.getByRole('heading', { name: 'Credencial vigente' }).waitFor();
    await publica.getByText('PRUEBA-E2E Inspector').waitFor();
    assert.equal(await publica.getByText('compras.prueba').count(), 0);
    await foto(publica, 'verificar');
    await publica.goto(`${WEB}/verificar-inspector/no-existe-este-codigo`);
    await publica.getByText('Esta credencial no está vigente.').waitFor();
    ok('la credencial tiene QR y foto, y cualquiera la verifica sin ingresar');

    // --- Comercio ve el resultado y cierra ---
    await p.goto(urlRuta);
    await p.getByText('3 de 3 hechas').waitFor();
    await foto(p, 'ruta-hecha');
    await p.getByRole('link', { name: /visita/i }).first().click();
    await p.getByText('Juan PRUEBA').waitFor();
    await foto(p, 'visita');
    await p.goto(`${WEB}/habilitaciones/${HAB}`);
    await p.getByText('Falta el cartel de salida').first().waitFor();
    await p.goto(urlRuta);
    d = await abrir(p, 'Cerrar ruta', /Cerrar/);
    await d.getByRole('button', { name: /^Cerrar/ }).last().click();
    await p.getByText('Cerrada').first().waitFor();
    await p.goto(`${WEB}/comercio/inspecciones/resultados`);
    await p.getByText('PRUEBA-E2E Inspector').first().waitFor();
    await foto(p, 'resultados');
    ok('Comercio ve la visita, la habilitación quedó observada y cierra la ruta');

    // --- Callejero ---
    await p.goto(`${WEB}/comercio/callejero`);
    await foto(p, 'callejero');

    // --- Celular de la oficina ---
    const m = await nueva({ ...devices['iPhone 13'] });
    await ingresar(m, 'usuario.prueba', 'Prueba-Usuario-2026');
    for (const url of [
      '/comercio/resumen',
      '/comercio/padron',
      `/comercio/padron/${PADRON[0]}`,
      '/comercio/callejero',
      '/comercio/inspecciones/rutas',
      '/comercio/inspecciones/rutas/nueva',
      urlRuta.replace(WEB, ''),
      '/comercio/inspecciones/resultados',
      '/comercio/inspecciones/inspectores',
      '/habilitaciones/solicitudes',
    ]) {
      await m.goto(`${WEB}${url}`);
      const demas = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(demas <= 0, `en el celular no se desplaza a lo ancho: ${url} (sobra ${demas})`);
    }
    await m.goto(`${WEB}/comercio/resumen`);
    await foto(m, 'celular-resumen');
    ok('las pantallas de Comercio entran en el celular');

    // --- Al salir se borra el padrón del celular ---
    await movil.goto(`${WEB}/inspector`);
    await movil.getByRole('button', { name: 'Salir' }).click();
    await movil.waitForURL(`${WEB}/`);
    const quedo = await movil.evaluate(
      () =>
        new Promise((r) => {
          const o = indexedDB.open('inspector-1908');
          o.onsuccess = () => {
            const k = o.result.transaction('datos').objectStore('datos').getAllKeys();
            k.onsuccess = () => r(k.result);
          };
        }),
    );
    assert.deepEqual(quedo, ['inspector']);
    ok('al salir, el padrón y la ruta se borran del celular');

    assert.deepEqual(errores, []);
    ok('sin errores en la consola del navegador');
    console.log(`\n${pasos} pasos OK`);
  } catch (e) {
    // Cómo quedó cada pantalla al fallar.
    for (const [i, c] of navegador.contexts().entries()) for (const x of c.pages()) await foto(x, `falla-${i}`).catch(() => {});
    console.error(errores);
    throw e;
  } finally {
    await navegador.close();
    limpiar();
  }
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
