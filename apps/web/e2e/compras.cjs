/* Prueba de punta a punta de compras (pedido, presupuestos y cuadro comparativo), en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios admin.prueba, mesa.prueba, compras.prueba, contador.prueba y
 * usuario.prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/compras.cjs
 *
 * Todo con datos ficticios marcados PRUEBA-E2E. Prepara por SQL dos oficinas de prueba
 * («PRUEBA-E2E Secretaría» con contador.prueba y «PRUEBA-E2E Compras» con compras.prueba) y tres
 * proveedores inscriptos ficticios (más uno sin inscribir, que no debe poder cotizar). Después,
 * por la pantalla: el administrador pone «PRUEBA-E2E Compras» como oficina de Compras con 3
 * presupuestos; Mesa de Entradas carátula el expediente 99902-ZZZ; la Secretaría arma el pedido,
 * completa sus datos,
 * lo confirma y da el pase; Compras lo encuentra en su bandeja y con el buscador, carga tres presupuestos (uno
 * corregido), adjudica un ítem que no es el menor precio con motivo, reabre y vuelve a adjudicar.
 *
 * Solo corre si la base no tiene ya esas oficinas, expedientes ZZZ, ni
 * proveedores PRUEBA-E2E. Al terminar los borra y deja la configuración de compras y el número
 * de pedido del año como estaban. Para borrar usa psql: dentro del contenedor de la base (por
 * defecto) o con E2E_DB_URL (conexión del rol dueño del esquema). Nunca apuntar a producción.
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
const IDENT = `99902-ZZZ-${ANIO}`;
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
    const [oficina, maximo, numero] = estadoPrevio;
    sql(`UPDATE compras.configuracion SET oficina_compras = '${oficina}', max_presupuestos = ${maximo} WHERE id = 1`);
    if (numero === '') sql(`DELETE FROM compras.numerador WHERE anio = ${ANIO}`);
    else sql(`UPDATE compras.numerador SET ultimo = ${numero} WHERE anio = ${ANIO}`);
  }
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${exp})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%'");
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
  const cfg = sql('SELECT oficina_compras || \'|\' || max_presupuestos FROM compras.configuracion WHERE id = 1');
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
    // --- El administrador configura la oficina de Compras ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Compras' }).click();
    await admin.waitForURL(`${WEB}/compras`);
    await admin.getByRole('navigation', { name: 'Secciones de compras' }).getByRole('link', { name: 'Configuración' }).click();
    await admin.waitForURL(`${WEB}/compras/configuracion`);
    let d = await abrir(admin, 'Editar', 'Configuración de compras');
    await d.getByLabel('Oficina de Compras').selectOption({ label: COMPRAS });
    await d.getByLabel('Presupuestos por cuadro comparativo').fill('3');
    await confirmar(admin, d, 'Guardar', 'Se guardó la configuración de compras.');
    assert.equal(sql('SELECT oficina_compras || max_presupuestos FROM compras.configuracion'), 'PRBB3');
    ok('el administrador elige la oficina de Compras y el máximo de 3 presupuestos');

    // --- Mesa de Entradas carátula; la Secretaría arma el pedido ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    d = await abrir(mesa, 'Registrar carátula', 'Registrar carátula de expediente');
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99902');
    await d.getByLabel('Letra').fill('ZZZ');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: SECRETARIA });
    await d.getByLabel('Asunto').fill('Compra de mercadería de prueba PRUEBA-E2E');
    await d.getByLabel('Fojas que ya tiene en papel').fill('1');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const urlExpediente = mesa.url().split('?')[0];
    assert.equal(await mesa.getByRole('button', { name: 'Armar pedido' }).count(), 0, 'Mesa no arma pedidos ajenos');
    ok(`Mesa de Entradas carátula ${IDENT} en la Secretaría de prueba`);

    const secre = await nueva();
    await ingresar(secre, 'contador.prueba', 'Prueba-Contador-2026');
    await secre.goto(urlExpediente);
    d = await abrir(secre, 'Armar pedido', 'Armar el pedido de compra');
    await d.getByLabel('Para qué se necesita').fill('Insumos ficticios PRUEBA-E2E');
    await d.getByRole('button', { name: 'Crear pedido', exact: true }).click();
    await secre.waitForURL(`${WEB}/compras/pedidos/**`);
    const urlPedido = secre.url().split('?')[0];
    const numeroPedido = Number(estadoPrevio[2] || 0) + 1;
    await secre.getByRole('heading', { name: `Pedido n.º ${numeroPedido}/${ANIO}` }).waitFor();
    ok(`arma el pedido desde el expediente: queda con el n.º ${numeroPedido}/${ANIO}`);

    for (const [desc, cant, unidad] of [
      ['Azúcar PRUEBA-E2E', '50', 'Kilogramo'],
      ['Café PRUEBA-E2E', '2', 'Kilogramo'],
    ]) {
      d = await abrir(secre, 'Agregar artículo', 'Agregar artículo al pedido');
      await d.getByLabel('Qué se pide').fill(desc);
      await d.getByLabel('Cantidad').fill(cant);
      await d.getByLabel('Unidad de medida').fill(unidad);
      await confirmar(secre, d, 'Agregar', 'Se agregó el artículo al pedido.');
    }
    await secre.getByRole('button', { name: 'Editar Café PRUEBA-E2E', exact: true }).click();
    d = secre.getByRole('dialog', { name: 'Editar el artículo 2' });
    await d.getByLabel('Cantidad').fill('2,5');
    await confirmar(secre, d, 'Guardar', 'Se guardó el artículo.');
    await celda(secre, 'Café PRUEBA-E2E', 1).filter({ hasText: '2,5 Kilogramo' }).waitFor();
    ok('agrega dos artículos y corrige una cantidad con coma decimal (2,5)');

    assert.equal(await secre.getByRole('button', { name: 'Confirmar pedido' }).count(), 1, 'con lo obligatorio, confirma');
    d = await abrir(secre, 'Editar datos', `Datos del pedido n.º ${numeroPedido}/${ANIO}`);
    assert.equal(await d.getByLabel('Para qué se necesita').inputValue(), 'Insumos ficticios PRUEBA-E2E');
    await d.getByLabel('Para qué se necesita').fill('');
    await confirmar(secre, d, 'Guardar', 'Se guardaron los datos del pedido.');
    await secre.getByText('Para confirmar el pedido falta: para qué se necesita.').waitFor();
    assert.equal(await secre.getByRole('button', { name: 'Confirmar pedido' }).count(), 0, 'sin justificación no confirma');
    d = await abrir(secre, 'Editar datos', `Datos del pedido n.º ${numeroPedido}/${ANIO}`);
    await d.getByLabel('Para qué se necesita').fill('Merienda del curso ficticio PRUEBA-E2E');
    await d.getByLabel('Valor estimado de toda la compra').fill('250.000,50');
    await d.getByLabel('Para cuándo se necesita').fill(`${Number(ANIO) + 1}-03-01`);
    await d.getByLabel('Lugar de entrega').fill('Depósito PRUEBA-E2E');
    await confirmar(secre, d, 'Guardar', 'Se guardaron los datos del pedido.');
    await secre.getByText('$ 250.000,50').first().waitFor();
    await secre.getByText(`01/03/${Number(ANIO) + 1}`).waitFor();
    ok('sin decir para qué se necesita no se puede confirmar; completa valor, fecha y lugar de entrega');

    d = await abrir(secre, 'Confirmar pedido', `Confirmar el pedido n.º ${numeroPedido}/${ANIO}`);
    await d.getByText('desde la foja 2').waitFor();
    await d.getByLabel('Fojas que ocupa').fill('2');
    await confirmar(secre, d, 'Confirmar', 'Se confirmó el pedido');
    await secre.getByText('En cotización').first().waitFor();
    assert.equal(await secre.getByRole('button', { name: 'Agregar artículo' }).count(), 0, 'confirmado no se edita');
    await secre.getByText(`La cotización la hace Compras cuando el expediente llega a ${COMPRAS}.`).waitFor();
    ok('confirma el pedido (fs. 2 a 3): ya no se puede cambiar y espera a Compras');

    await secre.goto(urlExpediente);
    await secre.getByText(`Pedido n.º ${numeroPedido}/${ANIO}. Se solicita:`).waitFor();
    d = await abrir(secre, /^Dar pase/, 'Dar pase a otra oficina');
    await d.getByLabel('Pasar a').selectOption({ label: COMPRAS });
    await d.getByLabel('Providencia').fill('Pasen a Compras para cotizar (PRUEBA-E2E).');
    await confirmar(secre, d, 'Dar pase', 'Se dio el pase.');
    ok('el pedido quedó como actuación en el expediente y se da el pase a Compras');

    // --- Compras recibe y cotiza ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(urlPedido);
    assert.equal(await compras.getByRole('button', { name: 'Cargar presupuesto' }).count(), 0, 'sin recibir no cotiza');
    await compras.goto(urlExpediente);
    d = await abrir(compras, 'Recibir expediente', `Recibir el expediente ${IDENT}`);
    await confirmar(compras, d, 'Confirmar recepción', 'Recibiste el expediente');
    await compras.goto(`${WEB}/compras`);
    const bandejas = compras.getByRole('navigation', { name: 'Compras por etapa' });
    const filaPedido = compras.getByRole('link', { name: new RegExp(`Pedido n\\.º ${numeroPedido}/${ANIO}`) });
    // Al entrar se ve lo que está en la oficina de Compras.
    await compras.getByRole('heading', { name: 'En tu oficina (1)' }).waitFor();
    await filaPedido.filter({ hasText: 'Para cotizar' }).filter({ hasText: '$ 250.000,50 estimado' }).waitFor();
    await bandejas.getByRole('link', { name: /Para cotizar/ }).click();
    await compras.getByRole('heading', { name: 'Para cotizar (1)' }).waitFor();
    ok('Compras recibe el expediente y lo encuentra en su bandeja, para cotizar');

    await compras.screenshot({ path: path.join(CAPTURAS, 'compras-bandeja.png'), fullPage: true });
    await compras.getByLabel('Buscar', { exact: true }).fill('café 99902-zzz');
    await compras.getByText('Más filtros').click();
    await compras.getByLabel('Importe desde').fill('250.000');
    await compras.getByRole('button', { name: 'Buscar', exact: true }).click();
    await compras.getByRole('heading', { name: 'Todas (1)' }).waitFor();
    await filaPedido.waitFor();
    await compras.getByLabel('Importe hasta').fill('250.000,10');
    await compras.getByRole('button', { name: 'Buscar', exact: true }).click();
    await compras.getByText('Ninguna compra coincide con la búsqueda.').waitFor();
    await compras.getByRole('link', { name: 'Limpiar' }).click();
    await filaPedido.waitFor();
    assert.equal(await compras.getByRole('link', { name: 'Artículos' }).count(), 0, 'Artículos ya no está en Compras');
    ok('lo busca por artículo, expediente e importe');

    await filaPedido.click();
    await compras.waitForURL(urlPedido);
    await compras.getByRole('heading', { name: 'Qué falta' }).waitFor();
    const cargas = [
      [PROV.a, '1772', '38.532,2596'],
      [PROV.b, '1.800,50', ''],
      [PROV.c, '1772,00', '37000'],
    ];
    for (const [prov, azucar, cafe] of cargas) {
      // Que termine de refrescarse la página después del paso anterior antes de abrir la ventana.
      await compras.waitForLoadState('networkidle');
      d = await abrir(compras, 'Cargar presupuesto', 'Cargar presupuesto');
      if (prov === PROV.a) {
        const opciones = await d.getByLabel('Proveedor').locator('option').allTextContents();
        assert.ok(!opciones.some((o) => o.includes(SIN_INSCRIBIR)), 'un proveedor sin inscribir no cotiza');
      }
      await d.getByLabel('Proveedor').selectOption({ label: prov });
      await d.getByLabel(/1\. Azúcar PRUEBA-E2E/).fill(azucar);
      await d.getByLabel(/2\. Café PRUEBA-E2E/).fill(cafe);
      await confirmar(compras, d, 'Cargar', 'Se cargó el presupuesto en el cuadro comparativo.');
    }
    // Columnas: 0 artículo, 1 cantidad, 2-4 Pres. 1-3, 5 menor precio.
    await celda(compras, 'Café PRUEBA-E2E', 2).filter({ hasText: '$ 38.532,2596' }).waitFor();
    await celda(compras, 'Café PRUEBA-E2E', 3).filter({ hasText: '—' }).waitFor();
    await celda(compras, 'Café PRUEBA-E2E', 5).filter({ hasText: '$ 92.500,00' }).waitFor();
    await celda(compras, 'Azúcar PRUEBA-E2E', 5).filter({ hasText: '$ 88.600,00' }).waitFor();
    const pie = compras.locator('tfoot tr');
    await pie.filter({ hasText: '$ 184.930,65' }).filter({ hasText: '$ 90.025,00' }).filter({ hasText: '$ 181.100,00' }).waitFor();
    d = await abrir(compras, 'Cargar presupuesto', 'Cargar presupuesto');
    await d.getByText('El cuadro ya tiene 3 presupuestos, el máximo configurado.').waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('carga 3 presupuestos con formato argentino; el cuadro da el menor precio y los totales');

    await compras.getByRole('button', { name: new RegExp(`Corregir.*${PROV.b}`) }).click();
    d = compras.getByRole('dialog', { name: `Corregir Pres. 2: ${PROV.b}` });
    assert.equal(await d.getByLabel(/1\. Azúcar PRUEBA-E2E/).inputValue(), '1800,50');
    await d.getByLabel(/2\. Café PRUEBA-E2E/).fill('39000');
    await confirmar(compras, d, 'Guardar', 'Se corrigió el presupuesto.');
    await pie.filter({ hasText: '$ 187.525,00' }).waitFor();
    ok('corrige el Pres. 2 (agrega el café que faltaba): el total pasa a $ 187.525,00');

    // --- Adjudicación: el café no va al menor precio, con motivo ---
    d = await abrir(compras, 'Adjudicar', `Adjudicar el pedido n.º ${numeroPedido}/${ANIO}`);
    const eleccionCafe = d.getByRole('group', { name: /2\. Café PRUEBA-E2E/ });
    await eleccionCafe.getByLabel('Adjudicar a').selectOption({ label: `Pres. 1 ${PROV.a} ($ 38.532,2596)` });
    await d.getByRole('button', { name: 'Adjudicar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'por qué no se elige el menor precio' }).waitFor();
    await eleccionCafe.getByLabel(/Motivo/).fill('El Pres. 3 entrega recién en 60 días (PRUEBA-E2E).');
    await confirmar(compras, d, 'Adjudicar', 'Se adjudicó y el cuadro comparativo quedó en el expediente.');
    await compras.getByText('No es el menor precio: El Pres. 3 entrega recién en 60 días').waitFor();
    await compras.getByText('Total adjudicado: $ 184.930,65').waitFor();
    ok('sin motivo no deja elegir otro que el menor precio; con motivo adjudica ($ 184.930,65)');
    await compras.screenshot({ path: path.join(CAPTURAS, 'compras-cuadro.png'), fullPage: true });

    d = await abrir(compras, 'Reabrir cuadro', 'Reabrir el cuadro comparativo');
    await d.getByLabel('Motivo').fill('Se reconsidera la entrega del café (PRUEBA-E2E).');
    await confirmar(compras, d, 'Reabrir', 'Se reabrió el cuadro comparativo.');
    d = await abrir(compras, 'Adjudicar', `Adjudicar el pedido n.º ${numeroPedido}/${ANIO}`);
    await confirmar(compras, d, 'Adjudicar', 'Se adjudicó');
    await compras.getByText('Total adjudicado: $ 181.100,00').waitFor();
    ok('reabre con motivo y vuelve a adjudicar todo al menor precio ($ 181.100,00)');

    const enBase = sql(
      "SELECT p.estado || '/' || e.ultimo_folio || '/' || " +
        '(SELECT count(*) FROM compras.pedido_item i WHERE i.pedido_id = p.id AND i.presupuesto_adjudicado_id IS NOT NULL) ' +
        "FROM compras.pedido p JOIN expedientes.expediente e ON e.id = p.expediente_id WHERE e.letra = 'ZZZ'",
    );
    assert.equal(enBase, 'adjudicado/6/2');
    const actuaciones = sql(
      "SELECT string_agg(left(a.texto, 30), ' | ' ORDER BY a.orden) FROM expedientes.actuacion a " +
        "JOIN expedientes.expediente e ON e.id = a.expediente_id WHERE e.letra = 'ZZZ'",
    );
    assert.match(actuaciones, /Pedido n\.º/);
    assert.match(actuaciones, /Se reabre/i);
    ok('en la base: adjudicado, 2 ítems adjudicados, el expediente llega a la foja 6 con pedido, cuadros y constancia');

    // --- Quién ve qué ---
    await admin.goto(urlPedido);
    await admin.getByText('Total adjudicado: $ 181.100,00').waitFor();
    for (const boton of ['Reabrir cuadro', 'Cargar presupuesto', 'Adjudicar']) {
      assert.equal(await admin.getByRole('button', { name: boton }).count(), 0, `el administrador no ve «${boton}»`);
    }
    await secre.goto(urlPedido);
    await secre.getByText('Total adjudicado: $ 181.100,00').waitFor();
    assert.equal(await secre.getByRole('button', { name: 'Reabrir cuadro' }).count(), 0, 'la Secretaría no reabre');
    const u = await nueva();
    await ingresar(u, 'usuario.prueba', 'Prueba-Usuario-2026');
    const directo = await u.request.get(urlPedido);
    assert.ok(!(await directo.text()).includes('Azúcar PRUEBA-E2E'), 'quien no integra oficinas no ve el pedido');
    ok('el administrador y la Secretaría lo consultan sin poder reabrir; un usuario sin oficina no lo ve');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, 'compras.prueba', 'Prueba-Compras-2026');
    await m.goto(urlPedido);
    await m.getByRole('heading', { name: `Pedido n.º ${numeroPedido}/${ANIO}` }).waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'compras-celular.png'), fullPage: true });
    ok('vista en celular sin desbordes (el cuadro se desplaza dentro de su recuadro)');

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
    console.error('No se pudo limpiar: borrar a mano los datos PRUEBA-E2E y ZZZ y revisar la configuración de compras.');
  }
  process.exit(1);
});
