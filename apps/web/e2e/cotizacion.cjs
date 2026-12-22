/* Prueba de punta a punta del pedido de precios a proveedores, en un navegador real.
 *
 * Mismos requisitos y cuidados que compras.cjs (servicios locales, datos ficticios PRUEBA-E2E y ZZZ,
 * que se borran al terminar; no corre si ya existen).
 *
 *   node apps/web/e2e/cotizacion.cjs
 *
 * Arranca con un pedido confirmado de dos artículos en la oficina de Compras de prueba. Compras
 * invita a dos proveedores del rubro y a otro de afuera, imprime el pedido y copia los enlaces. El
 * proveedor A carga sus precios desde un celular, sin usuario; B avisa que no cotiza; C lo entrega en
 * papel. Los precios de A no se ven hasta que vence el plazo (se adelanta por SQL). Un artículo que
 * nadie cotizó se declara desierto y se adjudica el resto. No manda ningún correo.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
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

const ANIO = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan', year: 'numeric' }).format(
  new Date(),
);
const IDENT = `99903-ZZZ-${ANIO}`;
const SECRETARIA = 'PRUEBA-E2E Secretaría';
const COMPRAS = 'PRUEBA-E2E Compras';
const PROV = { a: 'PRUEBA-E2E Proveedor A', b: 'PRUEBA-E2E Proveedor B', c: 'PRUEBA-E2E Proveedor C' };
const SIN_INSCRIBIR = 'PRUEBA-E2E Proveedor sin inscribir';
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

let estadoPrevio = null; // configuración de compras y número de pedido antes de la prueba

function limpiar() {
  const exp = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  const ped = `SELECT id FROM compras.pedido WHERE expediente_id IN (${exp})`;
  sql(`UPDATE compras.pedido_item SET presupuesto_adjudicado_id = NULL WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.precio WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto_archivo WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.invitacion WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.solicitud WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido_item WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido WHERE id IN (${ped})`);
  if (estadoPrevio) {
    const [oficina, maximo, correo, numero] = estadoPrevio;
    sql(`UPDATE compras.configuracion SET oficina_compras = '${oficina}', max_presupuestos = ${maximo}, invitar_por_correo = ${correo} WHERE id = 1`);
    if (numero === '') sql(`DELETE FROM compras.numerador WHERE anio = ${ANIO}`);
    else sql(`UPDATE compras.numerador SET ultimo = ${numero} WHERE anio = ${ANIO}`);
  }
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${exp})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM proveedores.proveedor_rubro WHERE rubro_id IN (SELECT id FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-E2E%')");
  sql("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-E2E%'");
}

function preparar() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba PRUEBA-E2E / ZZZ: esta prueba no corre para no tocarlos.');
  }
  const cfg = sql('SELECT oficina_compras || \'|\' || max_presupuestos || \'|\' || invitar_por_correo FROM compras.configuracion WHERE id = 1');
  const numero = sql(`SELECT ultimo FROM compras.numerador WHERE anio = ${ANIO}`);
  estadoPrevio = [...cfg.split('|'), numero];
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) VALUES ' +
      `('PRBA', '${SECRETARIA}', true, now(), 'PRUEBA-E2E'), ('PRBB', '${COMPRAS}', true, now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ' +
      "(gen_random_uuid(), 'PRBA', 'contador.prueba@rivadavia.test', 'Contadora De Prueba', true, now(), 'PRUEBA-E2E'), " +
      "(gen_random_uuid(), 'PRBB', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, now(), 'PRUEBA-E2E')",
  );
  // Proveedores ficticios: CUIT inventados (no válidos) y correos de un dominio de prueba.
  const proveedores = [
    [PROV.a, '30999999011', 'inscripto'],
    [PROV.b, '30999999022', 'inscripto'],
    [PROV.c, '30999999033', 'inscripto'],
    [SIN_INSCRIBIR, '30999999044', 'presentada'],
  ];
  for (const [nombre, cuit, estado] of proveedores) {
    sql(
      'INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, domicilio_fiscal, localidad, ' +
        'provincia, codigo_postal, telefono, email, condicion_iva, ingresos_brutos, estado, presentada_en, ' +
        'actualizado_en, enlace_hash, enlace_vence_en) VALUES (gen_random_uuid(), ' +
        `'${cuit}', '${nombre}', '', 'Calle Ficticia 123', 'Rivadavia', 'San Juan', '5400', '0000000000', ` +
        `'proveedor${cuit.slice(-2)}@prueba.test', 'Responsable inscripto', '0000000', '${estado}', now(), now(), ` +
        `md5('${cuit}') || md5('e2e${cuit}'), now())`,
    );
  }
  // El pedido ya confirmado y el expediente en la oficina de Compras de prueba (el recorrido hasta
  // acá lo cubre compras.cjs).
  sql(
    "INSERT INTO proveedores.rubro (id, nombre, activo, actualizado_en, actualizado_por) VALUES (gen_random_uuid(), 'PRUEBA-E2E Almacén', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    "INSERT INTO proveedores.proveedor_rubro SELECT p.id, r.id FROM proveedores.proveedor p, proveedores.rubro r " +
      `WHERE r.nombre = 'PRUEBA-E2E Almacén' AND p.razon_social IN ('${PROV.a}', '${PROV.b}')`,
  );
  sql("UPDATE compras.configuracion SET oficina_compras = 'PRBB', max_presupuestos = 3, invitar_por_correo = false");
  sql(
    'INSERT INTO expedientes.expediente (id, numero, letra, anio, asunto, fecha_caratula, oficina_iniciadora, ' +
      'oficina_actual, estado, fojas_iniciales, ultimo_folio, cantidad_actuaciones, creado_en, creado_por, ' +
      'actualizado_en, llego_en) VALUES (gen_random_uuid(), 99903, ' +
      `'ZZZ', ${ANIO}, 'Compra de mercadería PRUEBA-E2E', current_date, 'PRBA', 'PRBB', 'en_oficina', 1, 1, 0, now(), 'PRUEBA-E2E', now(), now())`,
  );
  sql(
    'INSERT INTO compras.pedido (id, anio, numero, expediente_id, oficina_solicitante, oficina_destino, fecha, ' +
      'observaciones, justificacion, lugar_entrega, valor_estimado, rubro_id, estado, creado_en, creado_por, ' +
      `confirmado_en, confirmado_por, actualizado_en) SELECT gen_random_uuid(), ${ANIO}, 99903, e.id, 'PRBA', 'PRBA', ` +
      "current_date, 'Nota interna PRUEBA-E2E', 'Merienda PRUEBA-E2E', 'Depósito PRUEBA-E2E', 777888.99, r.id, " +
      "'confirmado', now(), 'PRUEBA-E2E', now(), 'PRUEBA-E2E', now() FROM expedientes.expediente e, " +
      "proveedores.rubro r WHERE e.letra = 'ZZZ' AND r.nombre = 'PRUEBA-E2E Almacén'",
  );
  sql(
    'INSERT INTO compras.pedido_item (id, pedido_id, orden, descripcion, cantidad, unidad, motivo_adjudicacion) ' +
      "SELECT gen_random_uuid(), p.id, x.orden, x.d, x.c, 'Kilogramo', '' FROM compras.pedido p, " +
      "(VALUES (1, 'Azúcar PRUEBA-E2E', 50), (2, 'Café PRUEBA-E2E', 2.5)) AS x(orden, d, c) WHERE p.numero = 99903",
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

/** Confirma la ventana y espera el aviso de éxito. */
async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

/** Abre una ventana por el botón y la devuelve. */
async function abrir(pagina, boton, titulo) {
  // Si el botón se toca antes de que la página termine de cargar (hidratación), no abre nada:
  // se vuelve a tocar una vez.
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await b.click();
  }
  return dialogo;
}

/** Celda del cuadro: fila del artículo y número de columna (0 = artículo). */
function celda(pagina, articulo, columnaN) {
  return pagina
    .getByRole('table')
    .getByRole('row')
    .filter({ hasText: articulo })
    .getByRole('cell')
    .nth(columnaN);
}

/** Genera el enlace de un invitado y lo devuelve. */
async function enlaceDe(pagina, proveedor) {
  const d = await abrir(pagina, `Enlace para ${proveedor}`, `Enlace para ${proveedor}`);
  await d.getByRole('button', { name: 'Generar enlace' }).click();
  const enlace = await d.getByLabel('Enlace personal').inputValue();
  await d.getByRole('button', { name: 'Cerrar' }).click();
  await pagina.locator('dialog[open]').waitFor({ state: 'detached' }).catch(() => {});
  assert.match(enlace, /\/cotizar\/[\w-]{40,}$/);
  return `${WEB}${new URL(enlace).pathname}`;
}

function plazo(dias) {
  const f = new Date(Date.now() + dias * 86400000);
  const dia = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(f);
  return { dia, texto: `${dia.split('-').reverse().join('/')} 12:30` };
}

async function main() {
  preparar();
  const pdfFicticio = { name: 'PRUEBA-E2E.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 PRUEBA-E2E') };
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
    const urlPedido = `${WEB}/compras/pedidos/${sql('SELECT id FROM compras.pedido WHERE numero = 99903')}`;
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(urlPedido);
    const { dia, texto } = plazo(3);
    let d = await abrir(compras, 'Pedir precios', `Pedir precios para el pedido n.º 99903/${ANIO}`);
    await d.getByText('Proveedores inscriptos en PRUEBA-E2E Almacén').waitFor();
    await d.getByLabel('Se reciben presupuestos hasta').fill(dia);
    await d.getByLabel('Hora', { exact: true }).fill('12:30');
    await d.getByLabel(/^Condiciones/).fill('Precio con flete PRUEBA-E2E');
    await d.getByLabel(PROV.a).check();
    await d.getByLabel(PROV.b).check();
    await d.getByText(/^Proveedores de otros rubros/).click();
    await d.getByLabel(PROV.c).check();
    assert.equal(await d.getByLabel(SIN_INSCRIBIR).count(), 0, 'solo se invita a inscriptos');
    await compras.screenshot({ path: path.join(CAPTURAS, 'cotizacion-invitar.png') });
    await confirmar(compras, d, 'Guardar', 'Se guardó el pedido de precios.');
    await compras.getByText('Contestaron 0 de 3.').waitFor();
    await compras.getByText(texto).first().waitFor();
    assert.equal(await compras.getByText('Esperando respuesta').count(), 3);
    assert.equal(await compras.getByRole('button', { name: /^Mandar por correo/ }).count(), 0, 'el correo está apagado');
    ok('Compras invita a dos proveedores del rubro y a uno de afuera, con plazo y condiciones');

    for (const nombre of ['Pedido en PDF', `PDF para ${PROV.a}`]) {
      const href = await compras.getByRole('link', { name: nombre }).getAttribute('href');
      const r = await compras.request.get(`${WEB}${href}`);
      assert.equal(r.status(), 200);
      assert.equal((await r.body()).subarray(0, 5).toString(), '%PDF-');
    }
    ok('baja el pedido de cotización en PDF, en general y a nombre de un proveedor');

    const enlaceA = await enlaceDe(compras, PROV.a);
    const enlaceB = await enlaceDe(compras, PROV.b);
    ok('genera el enlace personal de cada uno');

    // --- El proveedor A, desde el celular y sin usuario ---
    const provA = await nueva({ ...devices['Pixel 7'] });
    await provA.goto(enlaceA);
    await provA.getByRole('heading', { name: `Pedido de cotización n.º 99903/${ANIO}` }).waitFor();
    await provA.getByText('Precio con flete PRUEBA-E2E').waitFor();
    const cuerpo = await provA.locator('body').innerText();
    assert.ok(!/777\.?888|Nota interna|Merienda/.test(cuerpo), 'no se le muestran datos internos');
    await provA.getByRole('button', { name: 'Cargar mis precios' }).click();
    await provA.getByRole('button', { name: 'Enviar presupuesto' }).click();
    await provA.getByText('Cargá el precio de al menos un artículo.').waitFor();
    await provA.getByLabel(/^1\. Azúcar/).fill('1.111,50');
    await provA.getByLabel(/^Plazo de entrega/).fill('10 días');
    await provA.getByLabel(/^Tu presupuesto firmado/).setInputFiles(pdfFicticio);
    const ancho = await provA.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 0, 'en el celular no hay desplazamiento horizontal');
    await provA.screenshot({ path: path.join(CAPTURAS, 'cotizacion-proveedor.png'), fullPage: true });
    await provA.getByRole('button', { name: 'Enviar presupuesto' }).click();
    await provA.getByText('Recibimos tu presupuesto. Se abre cuando venza el plazo.').waitFor();
    await provA.reload();
    await provA.getByText('Los precios están cerrados hasta que venza el plazo').waitFor();
    assert.ok(!(await provA.locator('body').innerText()).includes('1.111'), 'el enlace no muestra los precios');
    ok('el proveedor A carga precios, condiciones y archivo desde el celular, sin usuario');

    const provB = await nueva();
    await provB.goto(enlaceB);
    await provB.getByRole('button', { name: 'No voy a cotizar' }).click();
    await provB.getByLabel(/^Motivo/).fill('Sin stock PRUEBA-E2E');
    await provB.getByRole('button', { name: 'Avisar que no cotizo' }).click();
    await provB.getByText('Gracias por avisar.').waitFor();
    ok('el proveedor B avisa que no cotiza');

    // --- Compras: sabe quién contestó, no los precios ---
    await compras.goto(urlPedido);
    await compras.getByText('Contestaron 2 de 3.').waitFor();
    await compras.getByText('Sin stock PRUEBA-E2E').waitFor();
    await compras.getByText(/quedan cerrados/).waitFor();
    assert.ok(!(await compras.content()).includes('1111.5'), 'los precios cerrados no llegan a la página');
    assert.equal(await compras.getByRole('button', { name: 'Adjudicar' }).count(), 0, 'no se adjudica con el plazo abierto');
    ok('Compras ve quién contestó, pero no los precios, y todavía no puede adjudicar');

    d = await abrir(compras, 'Cargar presupuesto', 'Cargar presupuesto');
    await d.getByLabel('Proveedor').selectOption({ label: PROV.c });
    await d.getByLabel(/^1\. Azúcar/).fill('1.200');
    await d.getByLabel('Válido hasta').fill('2020-01-01');
    await d.getByRole('button', { name: 'Cargar', exact: true }).click();
    await d.getByText('La validez del presupuesto no puede ser anterior').waitFor();
    await d.getByLabel('Fecha del presupuesto').fill('2020-01-01');
    await d.getByLabel('Válido hasta').fill('2020-01-31');
    await d.getByLabel('Forma de pago').fill('Contado');
    await d.getByLabel(/^Presupuesto original/).setInputFiles(pdfFicticio);
    await confirmar(compras, d, 'Cargar', 'Se cargó el presupuesto');
    await compras.getByText('El presupuesto venció el 31/01/2020.').waitFor();
    const original = await compras.getByRole('link', { name: `Ver el original de ${PROV.c}` }).getAttribute('href');
    const r = await compras.request.get(`${WEB}${original}`);
    assert.equal((await r.body()).toString(), '%PDF-1.4 PRUEBA-E2E');
    ok('carga el presupuesto en papel de C con el original adjunto y avisa que está vencido');
    await compras.screenshot({ path: path.join(CAPTURAS, 'cotizacion-abierta.png'), fullPage: true });

    // --- Vence el plazo ---
    sql(
      "UPDATE compras.solicitud SET cierre_en = now() - interval '1 minute' WHERE pedido_id = " +
        '(SELECT id FROM compras.pedido WHERE numero = 99903)',
    );
    await compras.reload();
    await compras.getByText('El plazo venció el').waitFor();
    await celda(compras, 'Azúcar PRUEBA-E2E', 3).filter({ hasText: '$ 1.111,50' }).or(
      celda(compras, 'Azúcar PRUEBA-E2E', 2).filter({ hasText: '$ 1.111,50' }),
    ).waitFor();
    assert.equal(await compras.getByRole('button', { name: `Corregir ${PROV.a}` }).count(), 0, 'lo de A no se corrige');
    await provA.reload();
    await provA.getByText('El plazo venció el').waitFor();
    assert.equal(await provA.getByRole('button').count(), 0, 'vencido el plazo no se puede cambiar');
    ok('al vencer el plazo el cuadro se arma solo con los precios de A, y el enlace ya no recibe');

    d = await abrir(compras, 'Adjudicar', `Adjudicar el pedido n.º 99903/${ANIO}`);
    await d.getByText('Revisá antes de adjudicar:').waitFor();
    await d.getByRole('button', { name: 'Adjudicar', exact: true }).click();
    await d.getByText('o declaralos desiertos.').waitFor();
    await d.getByLabel(/^Declararlo desierto/).check();
    await confirmar(compras, d, 'Adjudicar', 'Se adjudicó');
    await compras.getByText('Total adjudicado: $ 55.575,00').waitFor();
    await celda(compras, 'Café PRUEBA-E2E', 4).filter({ hasText: 'Desierto' }).waitFor();
    await compras.screenshot({ path: path.join(CAPTURAS, 'cotizacion-adjudicada.png'), fullPage: true });
    ok('declara desierto el café, que nadie cotizó, y adjudica el resto a A');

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
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano los datos PRUEBA-E2E y ZZZ y revisar la configuración de compras.');
  }
  process.exit(1);
});
