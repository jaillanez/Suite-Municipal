/* Prueba de punta a punta de la autorización del gasto (etapas 8 y 9), en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios de prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/gasto.cjs
 *
 * Todo con datos ficticios marcados PRUEBA-E2E. Prepara por SQL ocho oficinas de prueba (una por
 * paso del circuito, cada una con un usuario de prueba), un proveedor inscripto ficticio y la
 * partida ficticia 29999999901 con $ 100.000 de crédito vigente. Por la pantalla: el
 * administrador asigna las oficinas de prueba a cada paso; se arma, cotiza y adjudica un pedido
 * de $ 50.000; Contaduría carga lo afectado antes del sistema, fija la numeración y emite la
 * preventiva; Hacienda da la factibilidad; Auditoría observa y después interviene favorable con
 * salvedades; Asesoría Letrada dictamina y la Intendencia registra el decreto. Después Compras
 * hace la orden de compra, Suministro registra una entrega parcial con mercadería rechazada, Compras
 * agrega la factura (primero con cantidad y precio que no coinciden) y Contaduría, con su numeración,
 * emite el compromiso de gastos de lo entregado. La segunda entrega y los pagos, en tesoreria.cjs.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E, expedientes ZZZ ni la partida ficticia. Al
 * terminar los borra y deja la configuración y la numeración como estaban. Para borrar usa psql:
 * dentro del contenedor de la base (por defecto) o con E2E_DB_URL (conexión del rol dueño del
 * esquema). Nunca apuntar a producción.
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

const HOY = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(new Date());
const ANIO = HOY.slice(0, 4);
const IDENT = `99903-ZZZ-${ANIO}`;
const PARTIDA = '29999999901';
const PROVEEDOR = 'PRUEBA-E2E Proveedor Gasto';
// Oficina de prueba, nombre y usuario de Keycloak (con su clave de desarrollo) de cada paso.
const OF = {
  pide: ['PRBA', 'PRUEBA-E2E Secretaría', 'sector.prueba', 'Prueba-Sector-2026'],
  compras: ['PRBB', 'PRUEBA-E2E Compras', 'compras.prueba', 'Prueba-Compras-2026'],
  conta: ['PRBC', 'PRUEBA-E2E Contaduría', 'contador.prueba', 'Prueba-Contador-2026'],
  hacienda: ['PRBD', 'PRUEBA-E2E Hacienda', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
  auditoria: ['PRBE', 'PRUEBA-E2E Auditoría', 'mesa.prueba', 'Prueba-Mesa-2026'],
  legal: ['PRBF', 'PRUEBA-E2E Asesoría Letrada', 'usuario.prueba', 'Prueba-Usuario-2026'],
  intendencia: ['PRBG', 'PRUEBA-E2E Intendencia', 'admin.prueba', 'Prueba-Admin-2026'],
  suministro: ['PRBH', 'PRUEBA-E2E Suministro', 'revisor.prueba', 'Prueba-Revisor-2026'],
};
const CODIGOS = Object.values(OF)
  .map(([c]) => `'${c}'`)
  .join(', ');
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

let previo = null; // configuración y numeración antes de la prueba

function limpiar() {
  const exp = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  const ped = `SELECT id FROM compras.pedido WHERE expediente_id IN (${exp})`;
  const prev = `SELECT id FROM gasto.preventiva WHERE pedido_id IN (${ped})`;
  sql(`DELETE FROM gasto.compromiso_linea WHERE compromiso_id IN (SELECT id FROM gasto.compromiso WHERE preventiva_id IN (${prev}))`);
  const oc = `SELECT id FROM gasto.orden_compra WHERE preventiva_id IN (${prev})`;
  for (const tabla of ['remito_linea', 'factura_linea']) {
    sql(`DELETE FROM gasto.${tabla} WHERE linea_id IN (SELECT id FROM gasto.orden_compra_linea WHERE orden_id IN (${oc}))`);
  }
  sql(`DELETE FROM gasto.remito WHERE preventiva_id IN (${prev})`);
  for (const tabla of ['orden_compra_vencimiento', 'orden_compra_linea']) {
    sql(`DELETE FROM gasto.${tabla} WHERE orden_id IN (${oc})`);
  }
  for (const tabla of ['compromiso', 'factura', 'orden_compra', 'decreto', 'dictamen', 'intervencion', 'preventiva_linea']) {
    sql(`DELETE FROM gasto.${tabla} WHERE preventiva_id IN (${prev})`);
  }
  sql(`DELETE FROM gasto.preventiva WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM gasto.afectado_previo WHERE partida_codigo = '${PARTIDA}'`);
  if (previo) {
    sql(`UPDATE gasto.configuracion SET ${previo.gasto} WHERE id = 1`);
    sql(`UPDATE compras.configuracion SET oficina_compras = '${previo.compras}' WHERE id = 1`);
    sql(`DELETE FROM gasto.numerador WHERE anio = ${ANIO}`);
    for (const fila of previo.numeros) {
      const [tipo, ultimo] = fila.split('|');
      sql(`INSERT INTO gasto.numerador (tipo, anio, ultimo) VALUES ('${tipo}', ${ANIO}, ${ultimo})`);
    }
    if (previo.pedidos === '') sql(`DELETE FROM compras.numerador WHERE anio = ${ANIO}`);
    else sql(`UPDATE compras.numerador SET ultimo = ${previo.pedidos} WHERE anio = ${ANIO}`);
  }
  sql(`UPDATE compras.pedido_item SET presupuesto_adjudicado_id = NULL WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.precio WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto_archivo WHERE presupuesto_id IN (SELECT id FROM compras.presupuesto WHERE pedido_id IN (${ped}))`);
  sql(`DELETE FROM compras.presupuesto WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.invitacion WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.solicitud WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido_item WHERE pedido_id IN (${ped})`);
  sql(`DELETE FROM compras.pedido WHERE id IN (${ped})`);
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${exp})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql(`DELETE FROM expedientes.integrante WHERE oficina_codigo IN (${CODIGOS})`);
  sql(`DELETE FROM expedientes.oficina WHERE codigo IN (${CODIGOS})`);
  sql("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%'");
  sql(`DELETE FROM presupuesto.ejecucion_historica WHERE partida_codigo = '${PARTIDA}'`);
  sql(`DELETE FROM contabilidad.partida WHERE codigo = '${PARTIDA}'`);
}

function preparar() {
  const ya = sql(
    `SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN (${CODIGOS})) + ` +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-E2E%') + " +
      `(SELECT count(*) FROM contabilidad.partida WHERE codigo = '${PARTIDA}')`,
  );
  if (ya !== '0') throw new Error('La base ya tiene datos de prueba PRUEBA-E2E / ZZZ: esta prueba no corre.');
  previo = {
    gasto: sql(
      "SELECT format('oficina_contaduria = %L, oficina_hacienda = %L, oficina_auditoria = %L, " +
        "oficina_legal = %L, oficina_intendencia = %L, oficina_suministro = %L', oficina_contaduria, " +
        'oficina_hacienda, oficina_auditoria, oficina_legal, oficina_intendencia, oficina_suministro) ' +
        'FROM gasto.configuracion WHERE id = 1',
    ),
    compras: sql('SELECT oficina_compras FROM compras.configuracion WHERE id = 1'),
    numeros: sql(`SELECT tipo || '|' || ultimo FROM gasto.numerador WHERE anio = ${ANIO}`)
      .split('\n')
      .filter(Boolean),
    pedidos: sql(`SELECT ultimo FROM compras.numerador WHERE anio = ${ANIO}`),
  };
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
  sql("UPDATE compras.configuracion SET oficina_compras = 'PRBB' WHERE id = 1");
  sql(
    'INSERT INTO contabilidad.partida (codigo, descripcion, tipo, activo, origen, actualizado_en, actualizado_por) ' +
      `VALUES ('${PARTIDA}', 'PRUEBA-E2E Partida de gasto', 'gasto', true, 'PRUEBA-E2E', now(), 'PRUEBA-E2E')`,
  );
  sql(
    'INSERT INTO presupuesto.ejecucion_historica (partida_codigo, anio, credito_inicial, credito_vigente, devengado, ' +
      `pagado, origen) VALUES ('${PARTIDA}', ${ANIO}, 100000, 100000, 0, 0, 'PRUEBA-E2E')`,
  );
  // Proveedor ficticio: CUIT inventado (no válido) y correo de un dominio de prueba.
  sql(
    'INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, domicilio_fiscal, localidad, ' +
      'provincia, codigo_postal, telefono, email, condicion_iva, ingresos_brutos, estado, presentada_en, ' +
      "actualizado_en, enlace_hash, enlace_vence_en) VALUES (gen_random_uuid(), '30999999055', " +
      `'${PROVEEDOR}', '', 'Calle Ficticia 123', 'Rivadavia', 'San Juan', '5400', '0000000000', ` +
      "'proveedor55@prueba.test', 'Responsable inscripto', '0000000', 'inscripto', now(), now(), " +
      "md5('30999999055') || md5('e2e30999999055'), now())",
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
  const b = pagina.getByRole('button', { name: boton, exact: true });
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
  const paginas = {};
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', ...opciones });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  let urlExpediente = '';
  let urlPedido = '';
  /** Da el pase desde la oficina `desde` a `hacia`, y `hacia` lo recibe. */
  const pase = async (desde, hacia) => {
    const p = paginas[desde];
    await p.goto(urlExpediente);
    const d = await abrir(p, /^Dar pase/, 'Dar pase a otra oficina');
    await d.getByLabel('Pasar a').selectOption({ label: OF[hacia][1] });
    await d.getByLabel('Providencia').fill('Pasen a sus efectos (PRUEBA-E2E).');
    await confirmar(p, d, 'Dar pase', 'Se dio el pase.');
    const r = paginas[hacia];
    await r.goto(urlExpediente);
    const d2 = await abrir(r, 'Recibir expediente', `Recibir el expediente ${IDENT}`);
    await confirmar(r, d2, 'Confirmar recepción', 'Recibiste el expediente');
  };
  try {
    for (const [clave, [, , usuario, contrasena]] of Object.entries(OF)) {
      paginas[clave] = await nueva();
      await ingresar(paginas[clave], usuario, contrasena);
    }
    const { pide, compras, conta, hacienda, auditoria, legal, intendencia, suministro } = paginas;
    const admin = intendencia; // admin.prueba integra la Intendencia de prueba

    // --- El administrador asigna las oficinas de prueba a cada paso ---
    await admin.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Gasto' }).click();
    await admin.waitForURL(`${WEB}/gasto`);
    await admin.getByRole('navigation', { name: 'Secciones del gasto' }).getByRole('link', { name: 'Configuración' }).click();
    let d = await abrir(admin, 'Editar', 'Qué oficina hace cada paso');
    for (const [etiqueta, clave] of [
      ['Imputación preventiva (Contaduría)', 'conta'],
      ['Factibilidad financiera (Secretaría de Hacienda)', 'hacienda'],
      ['Intervención preventiva (Auditoría)', 'auditoria'],
      ['Dictamen (Asesoría Letrada)', 'legal'],
      ['Decreto (Intendencia)', 'intendencia'],
      ['Remito conformado (Suministro)', 'suministro'],
    ]) {
      await d.getByLabel(etiqueta).selectOption({ label: OF[clave][1] });
    }
    await confirmar(admin, d, 'Guardar', 'Se guardó qué oficina hace cada paso.');
    ok('el administrador asigna qué oficina hace cada paso');

    // --- Pedido adjudicado por $ 50.000 (el circuito de compras ya tiene su propia prueba) ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    d = await abrir(mesa, 'Registrar carátula', 'Registrar carátula de expediente');
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99903');
    await d.getByLabel('Letra').fill('ZZZ');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: OF.pide[1] });
    await d.getByLabel('Asunto').fill('Compra de insumos de prueba PRUEBA-E2E');
    await d.getByLabel('Fojas que ya tiene en papel').fill('1');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    urlExpediente = mesa.url().split('?')[0];
    await mesa.close();

    await pide.goto(urlExpediente);
    d = await abrir(pide, 'Armar pedido', 'Armar el pedido de compra');
    await d.getByLabel('Para qué se necesita').fill('Insumos ficticios PRUEBA-E2E');
    await d.getByRole('button', { name: 'Crear pedido', exact: true }).click();
    await pide.waitForURL(`${WEB}/compras/pedidos/**`);
    urlPedido = pide.url().split('?')[0];
    d = await abrir(pide, 'Agregar artículo', 'Agregar artículo al pedido');
    await d.getByLabel('Qué se pide').fill('Harina PRUEBA-E2E');
    await d.getByLabel('Cantidad').fill('50');
    await d.getByLabel('Unidad de medida').fill('Kilogramo');
    await confirmar(pide, d, 'Agregar', 'Se agregó el artículo al pedido.');
    d = await abrir(pide, 'Confirmar pedido', /Confirmar el pedido/);
    await confirmar(pide, d, 'Confirmar', 'Se confirmó el pedido');
    await pase('pide', 'compras');
    await compras.goto(urlPedido);
    d = await abrir(compras, 'Cargar presupuesto', 'Cargar presupuesto');
    await d.getByLabel('Proveedor').selectOption({ label: PROVEEDOR });
    await d.getByLabel(/1\. Harina PRUEBA-E2E/).fill('1.000');
    await confirmar(compras, d, 'Cargar', 'Se cargó el presupuesto');
    d = await abrir(compras, 'Adjudicar', /Adjudicar el pedido/);
    await confirmar(compras, d, 'Adjudicar', 'Se adjudicó');
    await compras.getByText('Falta la imputación preventiva (Contaduría)').waitFor();
    assert.equal(await compras.getByRole('button', { name: 'Emitir preventiva' }).count(), 0, 'Compras no la emite');
    ok('pedido adjudicado por $ 50.000: el pedido muestra que falta la preventiva de Contaduría');
    await pase('compras', 'conta');

    // --- Contaduría: saldo, numeración y preventiva ---
    await conta.goto(`${WEB}/gasto/saldos?q=PRUEBA-E2E`);
    const fila = conta.getByRole('row').filter({ hasText: 'PRUEBA-E2E Partida de gasto' });
    await fila.getByRole('cell').nth(4).filter({ hasText: '$ 100.000,00' }).waitFor();
    await fila.getByRole('button', { name: /Editar/ }).click();
    d = conta.getByRole('dialog', { name: /Afectado antes del sistema/ });
    await d.getByLabel('Importe afectado').fill('30.000,00');
    await confirmar(conta, d, 'Guardar', 'Se guardó lo afectado antes del sistema.');
    await fila.getByRole('cell').nth(4).filter({ hasText: '$ 70.000,00' }).waitFor();
    ok('Contaduría carga lo afectado antes del sistema: el saldo baja de $ 100.000 a $ 70.000');

    const usado = Number(sql(`SELECT COALESCE(max(numero), 0) FROM gasto.preventiva WHERE anio = ${ANIO}`));
    const numero = Math.max(3007, usado + 1);
    await conta.goto(`${WEB}/gasto/configuracion`);
    await conta.getByRole('button', { name: /Cambiar.*preventiva/ }).click();
    d = conta.getByRole('dialog', { name: new RegExp(`Próximo número de preventiva`) });
    await d.getByLabel('Próximo número').fill(String(numero));
    await confirmar(conta, d, 'Guardar', 'Se guardó el próximo número.');
    assert.equal(await conta.getByRole('button', { name: 'Editar', exact: true }).count(), 0, 'no cambia las oficinas');
    ok(`Contaduría sigue su numeración: la próxima preventiva es la ${numero}`);

    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir preventiva', 'Imputación preventiva');
    await d.getByText(`Se emite con el n.º ${numero}`).waitFor();
    await d.getByLabel('Partida', { exact: true }).selectOption('29999999901');
    assert.equal(await d.getByLabel('Importe').inputValue(), '50000,00');
    await d.getByLabel('Importe').fill('49.000');
    await d.getByRole('button', { name: 'Emitir', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'tienen que coincidir' }).waitFor();
    assert.equal(await d.getByLabel('Forma de contratación').inputValue() !== '', true, 'no se borra lo elegido');
    await d.getByLabel('Importe').fill('50.000,00');
    await confirmar(conta, d, 'Emitir', 'Se emitió la preventiva');
    await conta.getByRole('heading', { name: `Preventiva n.º ${numero}/${ANIO} del ${HOY.split('-').reverse().join('/')}` }).waitFor();
    await conta.getByRole('table', { name: /Partidas de la preventiva/ }).getByText('$ 70.000,00').waitFor();
    ok(`emite la preventiva n.º ${numero} (si no suma lo adjudicado, avisa y no borra lo cargado)`);
    await pase('conta', 'hacienda');

    // --- Hacienda, Auditoría, Asesoría Letrada e Intendencia ---
    await hacienda.goto(urlPedido);
    d = await abrir(hacienda, 'Dar factibilidad financiera', 'Factibilidad financiera');
    await confirmar(hacienda, d, 'Dar factibilidad', 'Se dio la factibilidad financiera.');
    ok('Hacienda da la factibilidad financiera (sobre la hoja de la preventiva, 0 fojas)');
    await pase('hacienda', 'auditoria');

    await auditoria.goto(urlPedido);
    d = await abrir(auditoria, 'Registrar intervención', 'Intervención preventiva de Auditoría');
    await d.getByLabel('Dictamen', { exact: true }).selectOption('observada');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'observaciones' }).waitFor();
    await d.getByLabel(/Observaciones previas/).fill('Falta la constancia de ARCA del proveedor (PRUEBA-E2E).');
    await confirmar(auditoria, d, 'Registrar', 'Se registró la intervención observada.');
    await auditoria.getByText('Auditoría observó el trámite').waitFor();
    d = await abrir(auditoria, 'Registrar intervención', 'Intervención preventiva de Auditoría');
    await d.getByLabel('Dictamen', { exact: true }).selectOption('favorable_salvedades');
    await d.getByLabel(/Observaciones previas/).fill('Hacienda debe emitir la factibilidad conforme a la ley (PRUEBA-E2E).');
    await confirmar(auditoria, d, 'Registrar', 'Se registró la intervención.');
    await auditoria.getByText('Favorable, con salvedades').waitFor();
    ok('Auditoría observa (sin observaciones no deja) y después interviene favorable con salvedades');
    await pase('auditoria', 'legal');

    await legal.goto(urlPedido);
    d = await abrir(legal, 'Registrar dictamen', 'Dictamen de Asesoría Letrada');
    await d.getByLabel('Sí, corresponde').check();
    await d.getByLabel('Texto del dictamen').fill('Conforme la normativa vigente de compra directa (PRUEBA-E2E).');
    await confirmar(legal, d, 'Registrar', 'Se registró el dictamen.');
    ok('Asesoría Letrada dictamina que corresponde continuar');
    await pase('legal', 'intendencia');

    await intendencia.goto(urlPedido);
    d = await abrir(intendencia, 'Registrar decreto', 'Decreto que autoriza el gasto');
    await d.getByText(`a favor de ${PROVEEDOR} por $ 50.000,00`).waitFor();
    await d.getByLabel('Número de decreto').fill('999462');
    await confirmar(intendencia, d, 'Registrar', 'Se registró el decreto: el gasto quedó autorizado.');
    await intendencia.getByRole('status').filter({ hasText: 'Gasto autorizado por decreto' }).waitFor();
    await intendencia.getByRole('heading', { name: /Decreto n\.º 999462/ }).waitFor();
    ok('la Intendencia registra el decreto: el gasto queda autorizado');
    await intendencia.screenshot({ path: path.join(CAPTURAS, 'gasto-tramite.png'), fullPage: true });

    await intendencia.getByRole('status').filter({ hasText: 'Falta la orden de compra (Compras)' }).waitFor();
    await pase('intendencia', 'compras');

    // --- Orden de compra, entrega en partes, factura y compromiso ---
    const usadoO = Number(sql(`SELECT COALESCE(max(numero), 0) FROM gasto.orden_compra WHERE anio = ${ANIO}`));
    let numeroO = Math.max(120, usadoO + 1);
    await compras.goto(`${WEB}/gasto/configuracion`);
    assert.equal(await compras.getByRole('button', { name: /Cambiar/ }).count(), 1, 'Compras solo cambia su número');
    await compras.getByRole('button', { name: /Cambiar.*orden de compra/ }).click();
    d = compras.getByRole('dialog', { name: /Próximo número de orden de compra/ });
    await d.getByLabel('Próximo número').fill(String(numeroO));
    await confirmar(compras, d, 'Guardar', 'Se guardó el próximo número.');
    await compras.goto(urlPedido);
    d = await abrir(compras, `Hacer la orden de compra de ${PROVEEDOR}`, `Orden de compra n.º ${numeroO}`);
    await d.getByLabel('Servicio mensual, con un vencimiento por mes').check();
    await d.getByLabel('Cuántos meses').fill('3');
    await d.getByLabel('Primer vencimiento').fill(HOY);
    await d.getByRole('button', { name: 'Hacer la orden', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'se pide en meses' }).waitFor();
    await d.getByLabel('Cuántos meses').fill('5');
    await confirmar(compras, d, 'Hacer la orden', 'Se hizo la orden de compra');
    await compras.getByText('Meses conformados: 0 de 5').waitFor();
    await pase('compras', 'suministro');
    await suministro.goto(urlPedido);
    d = await abrir(suministro, `Conformar un mes de ${PROVEEDOR}`, `Conformar un mes de ${PROVEEDOR}`);
    await confirmar(suministro, d, 'Conformar', 'Se registró la entrega');
    await suministro.getByText('Meses conformados: 1 de 5').waitFor();
    d = await abrir(suministro, 'Anular el remito n.º Mes 1 de 5', 'Anular el remito n.º Mes 1 de 5');
    await d.getByLabel('Motivo').fill('PRUEBA-E2E no era un servicio');
    await confirmar(suministro, d, 'Anular', 'Se anuló el remito');
    await pase('suministro', 'compras');
    await compras.goto(urlPedido);
    d = await abrir(compras, /^Anular orden/, /Anular la orden de compra/);
    await d.getByLabel('Motivo').fill('PRUEBA-E2E no era un servicio');
    await confirmar(compras, d, 'Anular', 'Se anuló la orden de compra');
    ok('un servicio mensual: orden de 5 meses, se conforma el primero, se anula y se rehace (50 en 3 meses avisa)');
    numeroO += 1;
    d = await abrir(compras, `Hacer la orden de compra de ${PROVEEDOR}`, `Orden de compra n.º ${numeroO}`);
    await d.getByLabel(/Plazo de entrega/).fill('10 días');
    await d.getByLabel(/Lugar de entrega/).fill('Depósito PRUEBA-E2E');
    await confirmar(compras, d, 'Hacer la orden', 'Se hizo la orden de compra');
    await compras.getByText(`Orden de compra n.º ${numeroO}/${ANIO}`).first().waitFor();
    const enlace = await compras.getByRole('link', { name: /Ver la orden en PDF/ }).getAttribute('href');
    const pdf = await compras.request.get(`${WEB}${enlace}`);
    assert.equal(pdf.status(), 200);
    const contenido = await pdf.body();
    assert.equal(contenido.subarray(0, 4).toString(), '%PDF');
    fs.writeFileSync(path.join(CAPTURAS, 'orden-de-compra.pdf'), contenido);
    ok(`Compras hace la orden de compra n.º ${numeroO} y la baja en PDF`);
    await pase('compras', 'suministro');

    await suministro.goto(urlPedido);
    d = await abrir(suministro, `Registrar entrega de ${PROVEEDOR}`, `Entrega de ${PROVEEDOR}`);
    await d.getByLabel('Número de remito').fill('0001-00010287');
    await d.getByLabel(/^Recibido bien/).fill('48');
    await d.getByLabel(/^Rechazado, si hay/).fill('5');
    await d.getByLabel(/^Por qué se rechaza/).fill('Bolsas rotas');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'faltan 50' }).waitFor();
    assert.equal(await d.getByLabel('Número de remito').inputValue(), '0001-00010287', 'no se borra lo cargado');
    await d.getByLabel(/^Recibido bien/).fill('20');
    await suministro.screenshot({ path: path.join(CAPTURAS, 'orden-entrega.png') });
    await confirmar(suministro, d, 'Registrar', 'Se registró la entrega');
    await suministro.getByText('(se rechazaron 5: Bolsas rotas)').waitFor();
    await suministro.getByRole('status').filter({ hasText: 'Faltan las facturas (Compras)' }).waitFor();
    ok('Suministro registra una entrega parcial: 20 bien, 5 rechazadas con motivo; de más no deja');
    await pase('suministro', 'compras');

    await compras.goto(urlPedido);
    d = await abrir(compras, `Agregar factura de ${PROVEEDOR}`, `Factura de ${PROVEEDOR}`);
    await d.getByLabel('Tipo').selectOption('B');
    await d.getByLabel('Punto de venta').fill('3');
    await d.getByLabel('Número', { exact: true }).fill('1509');
    await d.getByLabel(/CAE/).fill('86485234153348');
    assert.equal(await d.getByLabel(/^Cantidad/).inputValue(), '20', 'propone lo recibido');
    await d.getByLabel(/^Cantidad/).fill('25');
    await d.getByLabel(/^Precio unitario/).fill('1.100');
    await d.getByLabel('Importe total').fill('27.500');
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    const alerta = d.getByRole('alert').filter({ hasText: 'La factura no coincide' });
    await alerta.filter({ hasText: 'se factura 25 Kilogramo y se recibió 20' }).waitFor();
    await alerta.filter({ hasText: 'la orden dice $ 1.000' }).waitFor();
    assert.equal(await d.getByLabel('Número', { exact: true }).inputValue(), '1509', 'no se borra lo cargado');
    await compras.screenshot({ path: path.join(CAPTURAS, 'orden-factura.png') });
    await d.getByLabel(/^Cantidad/).fill('20');
    await d.getByLabel(/^Precio unitario/).fill('1.000');
    await d.getByLabel('Importe total').fill('20.000,00');
    await confirmar(compras, d, 'Agregar', 'La factura coincide');
    await compras.getByText(/Factura B 00003-00001509 del .* por \$ 20\.000,00/).waitFor();
    ok('Compras agrega la factura B 00003-00001509 (si no coincide, dice qué renglón está mal)');
    await compras.screenshot({ path: path.join(CAPTURAS, 'orden-compra.png'), fullPage: true });
    await pase('compras', 'conta');

    const usadoC = Number(sql(`SELECT COALESCE(max(numero), 0) FROM gasto.compromiso WHERE anio = ${ANIO}`));
    const numeroC = Math.max(3300, usadoC + 1);
    await conta.goto(`${WEB}/gasto/configuracion`);
    await conta.getByRole('button', { name: /Cambiar.*compromiso/ }).click();
    d = conta.getByRole('dialog', { name: /Próximo número de compromiso de gastos/ });
    await d.getByLabel('Próximo número').fill(String(numeroC));
    await confirmar(conta, d, 'Guardar', 'Se guardó el próximo número.');
    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir compromiso de gastos', 'Afectación presupuestaria: compromiso de gastos');
    await d.getByText(`Se emite con el n.º ${numeroC}`).waitFor();
    await confirmar(conta, d, 'Emitir', 'Se emitió el compromiso de gastos');
    await conta.getByRole('listitem').filter({ hasText: `Compromiso de gastos n.º ${numeroC}/${ANIO}` }).filter({ hasText: '$ 20.000,00' }).waitFor();
    await conta.getByRole('status').filter({ hasText: 'Falta la orden de pago (Contaduría)' }).waitFor();
    ok(`Contaduría emite el compromiso de gastos n.º ${numeroC}: lo entregado queda listo para la orden de pago sin esperar el resto`);
    await conta.screenshot({ path: path.join(CAPTURAS, 'gasto-compromiso.png'), fullPage: true });

    // --- Listado, base y celular ---
    await conta.goto(`${WEB}/gasto`);
    await conta
      .getByRole('link', { name: new RegExp(`Preventiva n\\.º ${numero}/${ANIO}`) })
      .filter({ hasText: 'Faltan entregas (Suministro)' })
      .waitFor();
    const enBase = sql(
      "SELECT e.ultimo_folio || '/' || (SELECT count(*) FROM gasto.intervencion i WHERE i.preventiva_id = p.id) " +
        "|| '/' || (SELECT c.importe FROM gasto.compromiso c WHERE c.preventiva_id = p.id) " +
        "FROM gasto.preventiva p JOIN expedientes.expediente e ON e.id = p.expediente_id WHERE e.letra = 'ZZZ'",
    );
    // Fojas: carátula 1, pedido 1, 12 pases, cuadro 1, preventiva 1, factibilidad 0, 2 intervenciones,
    // dictamen 1, decreto 1, 2 órdenes de compra, 2 remitos, factura 1, compromiso 1 = 26.
    assert.equal(enBase, '26/2/20000.00');
    ok('en la base: el expediente llega a la foja 26; 2 intervenciones; compromiso por $ 20.000');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, 'contador.prueba', 'Prueba-Contador-2026');
    await m.goto(urlPedido);
    await m.getByRole('heading', { name: 'Autorización del gasto' }).waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'gasto-celular.png'), fullPage: true });
    ok('vista en celular sin desbordes');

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
    console.error('No se pudo limpiar: borrar a mano los datos PRUEBA-E2E y ZZZ y revisar la configuración.');
  }
  process.exit(1);
});
