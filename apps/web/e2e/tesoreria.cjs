/* Prueba de punta a punta de la orden de pago y el pago (etapa 10), en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios de prueba. Usa Playwright (ver docs/desarrollo.md).
 *
 *   node apps/web/e2e/tesoreria.cjs
 *
 * Todo con datos ficticios marcados PRUEBA-E2E (mismas oficinas, proveedor y partida ficticios que
 * la prueba del gasto, más una oficina de Tesorería de prueba). Por la pantalla, sin repetir los
 * controles que ya hace gasto.cjs: se lleva un pedido de $ 60.000 hasta el compromiso de gastos de
 * su primera entrega ($ 50.000). Al final llega la segunda ($ 10.000), que se paga aparte.
 * Después: el administrador asigna la oficina de Tesorería; Tesorería carga dos retenciones con
 * alícuotas FICTICIAS (no son las del municipio), una cuenta y el CUIT de agente; Contaduría fija
 * su numeración y emite la orden de pago (y se ve para imprimir); Auditoría hace la intervención
 * concomitante; Tesorería paga con la retención calculada, abre el certificado y agrega el
 * recibo. Se revisan los listados, permisos, la base y la vista en celular.
 *
 * Solo corre si la base no tiene ya datos PRUEBA-E2E, expedientes ZZZ ni la partida ficticia. Al
 * terminar los borra y deja configuración y numeración como estaban. Para borrar usa psql: dentro
 * del contenedor de la base (por defecto) o con E2E_DB_URL (rol dueño del esquema). Nunca apuntar
 * a producción.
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
const IDENT = `99904-ZZZ-${ANIO}`;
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
  // No hay más usuarios de prueba: Hacienda integra también la Tesorería de prueba.
  tesoreria: ['PRBI', 'PRUEBA-E2E Tesorería', 'hacienda.prueba', 'Prueba-Hacienda-2026'],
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
  const ordenes = `SELECT id FROM tesoreria.orden_pago WHERE preventiva_id IN (${prev})`;
  sql(`DELETE FROM tesoreria.retencion WHERE pago_id IN (SELECT id FROM tesoreria.pago WHERE orden_pago_id IN (${ordenes}))`);
  // El neto pagado entra al libro banco de la cuenta de prueba (antes de borrar el pago).
  const cuentas = "SELECT id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'";
  sql(`DELETE FROM bancos.movimiento WHERE cuenta_id IN (${cuentas}) OR pago_id IN (SELECT id FROM tesoreria.pago WHERE orden_pago_id IN (${ordenes}))`);
  sql(`DELETE FROM bancos.libro WHERE cuenta_id IN (${cuentas})`);
  sql(`DELETE FROM tesoreria.pago WHERE orden_pago_id IN (${ordenes})`);
  sql(`DELETE FROM gasto.intervencion WHERE orden_pago_id IN (${ordenes})`);
  sql(`DELETE FROM tesoreria.orden_pago_linea WHERE orden_pago_id IN (${ordenes})`);
  sql(`DELETE FROM tesoreria.orden_pago WHERE preventiva_id IN (${prev})`);
  const tiposE2e = "(SELECT id FROM tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-E2E%')";
  sql(`DELETE FROM tesoreria.retencion_regla WHERE version_id IN (SELECT id FROM tesoreria.retencion_version WHERE tipo_id IN ${tiposE2e})`);
  for (const tabla of ['proveedor_retencion', 'retencion_exclusion', 'retencion_version', 'retencion_concepto', 'retencion_condicion']) {
    sql(`DELETE FROM tesoreria.${tabla} WHERE tipo_id IN ${tiposE2e}`);
  }
  sql("DELETE FROM tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-E2E%'");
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
    for (const id of previo.retenciones) sql(`UPDATE tesoreria.tipo_retencion SET activa = true WHERE id = '${id}'`);
    sql(`UPDATE gasto.configuracion SET ${previo.gasto} WHERE id = 1`);
    sql(`UPDATE compras.configuracion SET oficina_compras = '${previo.compras}' WHERE id = 1`);
    sql(`UPDATE tesoreria.configuracion SET ${previo.tesoreria} WHERE id = 1`);
    sql(`DELETE FROM tesoreria.numerador WHERE anio = ${ANIO}`);
    for (const fila of previo.numerosTesoreria) {
      const [tipo, ultimo] = fila.split('|');
      sql(`INSERT INTO tesoreria.numerador (tipo, anio, ultimo) VALUES ('${tipo}', ${ANIO}, ${ultimo})`);
    }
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
    tesoreria: sql(
      "SELECT format('oficina_tesoreria = %L, cuit_agente = %L, inscripcion_agente = %L', oficina_tesoreria, " +
        'cuit_agente, inscripcion_agente) FROM tesoreria.configuracion WHERE id = 1',
    ),
    numerosTesoreria: sql(`SELECT tipo || '|' || ultimo FROM tesoreria.numerador WHERE anio = ${ANIO}`)
      .split('\n')
      .filter(Boolean),
    numeros: sql(`SELECT tipo || '|' || ultimo FROM gasto.numerador WHERE anio = ${ANIO}`)
      .split('\n')
      .filter(Boolean),
    pedidos: sql(`SELECT ultimo FROM compras.numerador WHERE anio = ${ANIO}`),
    // Retenciones reales activas (Ingresos Brutos, Ganancias, SUSS): se apagan durante la prueba
    // para que las cuentas dependan solo de las PRUEBA-E2E, y se vuelven a prender al limpiar.
    retenciones: sql("SELECT id FROM tesoreria.tipo_retencion WHERE activa AND nombre NOT LIKE 'PRUEBA-E2E%'")
      .split('\n')
      .filter(Boolean),
  };
  for (const id of previo.retenciones) sql(`UPDATE tesoreria.tipo_retencion SET activa = false WHERE id = '${id}'`);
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
    const { pide, compras, conta, hacienda, auditoria, legal, intendencia, suministro, tesoreria } = paginas;
    const admin = intendencia; // admin.prueba integra la Intendencia de prueba

    // --- Configuración: oficinas de cada paso (gasto y Tesorería) ---
    await admin.goto(`${WEB}/gasto/configuracion`);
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
    await admin.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Tesorería' }).click();
    await admin.waitForURL(`${WEB}/tesoreria`);
    await admin.getByRole('navigation', { name: 'Secciones de Tesorería' }).getByRole('link', { name: 'Configuración' }).click();
    d = await abrir(admin, 'Editar', 'Datos de Tesorería');
    await d.getByLabel('Oficina de Tesorería').selectOption({ label: OF.tesoreria[1] });
    await confirmar(admin, d, 'Guardar', 'Se guardó la configuración de Tesorería.');
    ok('el administrador asigna las oficinas de prueba, con Tesorería desde el menú Tesorería');

    // --- Tesorería carga retenciones (alícuotas ficticias), una cuenta y su CUIT de agente ---
    await tesoreria.goto(`${WEB}/tesoreria/configuracion`);
    await tesoreria.getByText('Todavía no hay cuentas').waitFor();
    const ddmm = (iso) => iso.split('-').reverse().join('/');
    for (const [nombre, organismo, norma] of [
      ['PRUEBA-E2E Ingresos Brutos', 'DGR San Juan (prueba)', 'PRUEBA-E2E RG 1/2026'],
      ['PRUEBA-E2E Ganancias', 'ARCA (prueba)', 'PRUEBA-E2E RG 830'],
    ]) {
      d = await abrir(tesoreria, 'Agregar retención', 'Nueva retención');
      await d.getByLabel('Nombre').fill(nombre);
      await d.getByLabel('Organismo que la recauda').fill(organismo);
      assert.equal(await d.getByLabel('Vale desde').inputValue(), HOY.split('-').reverse().join('/'), 'la primera versión vale desde hoy');
      await d.getByLabel('Norma que la respalda').fill(norma);
      await confirmar(tesoreria, d, 'Guardar', 'Se agregó la retención con su primera versión.');
    }
    await tesoreria.getByText('La versión vigente no tiene reglas: no se retiene.').first().waitFor();

    // Conceptos y condiciones de cada retención, y las reglas de su versión (valores ficticios).
    async function item(tipo, clase, nombre, codigo = '') {
      const que = clase === 'concepto' ? 'concepto' : 'condición';
      d = await abrir(
        tesoreria,
        `Agregar ${que} de ${tipo}`,
        `${tipo}: ${que} ${clase === 'concepto' ? 'nuevo' : 'nueva'}`,
      );
      if (codigo) await d.getByLabel('Código').fill(codigo);
      await d.getByLabel('Nombre').fill(nombre);
      await confirmar(tesoreria, d, 'Guardar', `Se guardó ${clase === 'concepto' ? 'el concepto' : 'la condición'}.`);
    }
    async function regla(tipo, desde, { concepto, condicion, alicuota, noSujeto, tramos, base }) {
      d = await abrir(
        tesoreria,
        `Agregar regla a la versión desde el ${ddmm(desde)}`,
        `${tipo}: regla de la versión desde el ${ddmm(desde)}`,
      );
      await d.getByLabel('Concepto').selectOption({ label: concepto });
      await d.getByLabel('Condición del proveedor').selectOption({ label: condicion });
      if (tramos) {
        await d.getByLabel('Escala por tramos').check();
        for (let n = 0; n < tramos.length; n++) {
          if (n > 0) await d.getByRole('button', { name: 'Agregar tramo' }).click();
          const [desdeT, hastaT, fijo, pct] = tramos[n];
          await d.getByLabel(`Tramo ${n + 1}: desde`).fill(desdeT);
          await d.getByLabel(`Tramo ${n + 1}: hasta`).fill(hastaT);
          await d.getByLabel(`Tramo ${n + 1}: fijo`).fill(fijo);
          await d.getByLabel(`Tramo ${n + 1}: porcentaje`).fill(pct);
        }
      } else {
        await d.getByLabel('Alícuota (%)').fill(alicuota);
      }
      if (noSujeto) await d.getByLabel('Monto no sujeto mensual').fill(noSujeto);
      if (base) await d.getByLabel('Se calcula sobre').selectOption(base);
      await confirmar(tesoreria, d, 'Guardar', 'Se guardó la regla.');
    }
    const IIBB = 'PRUEBA-E2E Ingresos Brutos';
    const GAN = 'PRUEBA-E2E Ganancias';
    await tesoreria.getByRole('link', { name: `Conceptos, versiones y reglas de ${IIBB}` }).click();
    await tesoreria.waitForURL(`${WEB}/tesoreria/retenciones/parametros/**`);
    const urlIibb = tesoreria.url();
    await item(IIBB, 'concepto', 'General');
    await item(IIBB, 'condicion', 'General');
    await tesoreria.getByRole('link', { name: `Sin reglas de la versión desde el ${ddmm(HOY)}` }).click();
    await regla(IIBB, HOY, { concepto: 'General', condicion: 'General', alicuota: '2,5' });
    await tesoreria.getByRole('row').filter({ hasText: 'Alícuota 2,5 %' }).waitFor();

    await tesoreria.goto(`${WEB}/tesoreria/retenciones/parametros`);
    await tesoreria.getByRole('link', { name: `Conceptos, versiones y reglas de ${GAN}` }).click();
    await tesoreria.waitForURL(`${WEB}/tesoreria/retenciones/parametros/**`);
    await item(GAN, 'concepto', 'Enajenación de bienes muebles', '78');
    await item(GAN, 'condicion', 'Inscripto');
    await item(GAN, 'condicion', 'No inscripto');
    await tesoreria.getByRole('link', { name: `Sin reglas de la versión desde el ${ddmm(HOY)}` }).click();
    const c78 = '78 · Enajenación de bienes muebles';
    await regla(GAN, HOY, { concepto: c78, condicion: 'Inscripto', alicuota: '2', noSujeto: '224.000' });
    await regla(GAN, HOY, {
      concepto: c78,
      condicion: 'No inscripto',
      tramos: [
        ['0', '10.000', '0', '10'],
        ['10.000', '', '1.000', '20'],
      ],
    });
    await tesoreria.getByText('Más de $ 10.000,00: $ 1.000,00 + 20 % del excedente').waitFor();
    ok('Tesorería carga IIBB y Ganancias con conceptos, condiciones y reglas (alícuota, monto no sujeto y escala)');

    // Cambia la legislación: IIBB pasa al 3 % sin IVA desde mañana. Hoy sigue el 2,5 %.
    const MANANA = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(
      new Date(Date.now() + 24 * 3600 * 1000),
    );
    await tesoreria.goto(urlIibb);
    d = await abrir(tesoreria, `Agregar versión de ${IIBB}`, `${IIBB}: versión nueva`);
    await d.getByLabel('Vale desde').fill(MANANA);
    await d.getByLabel('Norma que la respalda').fill('PRUEBA-E2E RG 2/2026');
    await confirmar(tesoreria, d, 'Guardar', 'Se agregó la versión.');
    const filaVieja = tesoreria.getByRole('row').filter({ hasText: `del ${ddmm(HOY)} al ${ddmm(HOY)}` });
    await filaVieja.filter({ hasText: 'Vigente hoy' }).filter({ hasText: '1 regla(s)' }).waitFor();
    await tesoreria.getByText('Versión cerrada por una nueva').waitFor();
    // La nueva copió la regla: se cambia solo lo que cambió.
    await tesoreria.getByRole('link', { name: `1 regla(s) de la versión desde el ${ddmm(MANANA)}` }).click();
    d = await abrir(tesoreria, 'Editar la regla', `${IIBB}: regla de la versión desde el ${ddmm(MANANA)}`);
    await d.getByLabel('Alícuota (%)').fill('3');
    await d.getByLabel('Se calcula sobre').selectOption('sin_iva');
    await confirmar(tesoreria, d, 'Guardar', 'Se guardó la regla.');
    await tesoreria.getByRole('row').filter({ hasText: 'Alícuota 3 %' }).filter({ hasText: 'Importe sin IVA' }).waitFor();
    await tesoreria.goto(urlIibb);
    await tesoreria.screenshot({ path: path.join(CAPTURAS, 'tesoreria-versiones-retencion.png'), fullPage: true });
    ok('IIBB cambia al 3 % (sin IVA) desde mañana: la versión de hoy se cierra sola, sus reglas se copian y queda en el historial');

    // Ficha del proveedor: inscripto en Ganancias, concepto 78 (no se elige en cada pago).
    await tesoreria.goto(`${WEB}/tesoreria/retenciones/proveedores?buscar=${encodeURIComponent(PROVEEDOR)}`);
    d = await abrir(tesoreria, `Cargar ${GAN} de ${PROVEEDOR}`, `${PROVEEDOR}: ${GAN}`);
    await d.getByLabel('Condición del proveedor').selectOption({ label: 'Inscripto' });
    await d.getByLabel('Concepto habitual').selectOption({ label: c78 });
    await confirmar(tesoreria, d, 'Guardar', 'Se guardó la ficha del proveedor.');
    await tesoreria.getByText(`${GAN}: Inscripto · ${c78}`).first().waitFor();
    await tesoreria.screenshot({ path: path.join(CAPTURAS, 'tesoreria-retenciones-proveedores.png'), fullPage: true });
    ok('Tesorería carga la ficha del proveedor: Ganancias, inscripto, concepto 78');
    await tesoreria.goto(`${WEB}/tesoreria/configuracion`);
    d = await abrir(tesoreria, 'Agregar cuenta', 'Nueva cuenta del municipio');
    await d.getByLabel('Banco').fill('PRUEBA-E2E Banco San Juan');
    await d.getByLabel('Número de cuenta').fill('617301/2');
    await confirmar(tesoreria, d, 'Guardar', 'Se agregó la cuenta.');
    d = await abrir(tesoreria, 'Editar', 'Datos de Tesorería');
    assert.equal(await d.getByLabel('Oficina de Tesorería').count(), 0, 'Tesorería no cambia su oficina');
    await d.getByLabel(/CUIT del municipio/).fill('30-99999999-7');
    await confirmar(tesoreria, d, 'Guardar', 'Se guardó la configuración de Tesorería.');
    await tesoreria.getByText('30999999997').waitFor();
    ok('Tesorería carga dos retenciones, una cuenta del municipio y el CUIT de agente (no cambia su oficina)');

    // --- Pedido de $ 60.000, con una entrega de $ 50.000, hasta el compromiso (los controles de esta parte están en gasto.cjs) ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    d = await abrir(mesa, 'Registrar carátula', 'Registrar carátula de expediente');
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99904');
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
    await d.getByLabel('Cantidad').fill('60');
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
    await pase('compras', 'conta');
    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir preventiva', 'Imputación preventiva');
    await d.getByLabel('Partida', { exact: true }).selectOption(PARTIDA);
    await confirmar(conta, d, 'Emitir', 'Se emitió la preventiva');
    await pase('conta', 'hacienda');
    await hacienda.goto(urlPedido);
    d = await abrir(hacienda, 'Dar factibilidad financiera', 'Factibilidad financiera');
    await confirmar(hacienda, d, 'Dar factibilidad', 'Se dio la factibilidad financiera.');
    await pase('hacienda', 'auditoria');
    await auditoria.goto(urlPedido);
    d = await abrir(auditoria, 'Registrar intervención', 'Intervención preventiva de Auditoría');
    await d.getByLabel('Dictamen', { exact: true }).selectOption('favorable');
    await confirmar(auditoria, d, 'Registrar', 'Se registró la intervención.');
    await pase('auditoria', 'legal');
    await legal.goto(urlPedido);
    d = await abrir(legal, 'Registrar dictamen', 'Dictamen de Asesoría Letrada');
    await d.getByLabel('Sí, corresponde').check();
    await d.getByLabel('Texto del dictamen').fill('Conforme la normativa vigente de compra directa (PRUEBA-E2E).');
    await confirmar(legal, d, 'Registrar', 'Se registró el dictamen.');
    await pase('legal', 'intendencia');
    await intendencia.goto(urlPedido);
    d = await abrir(intendencia, 'Registrar decreto', 'Decreto que autoriza el gasto');
    await d.getByLabel('Número de decreto').fill('999463');
    await confirmar(intendencia, d, 'Registrar', 'Se registró el decreto: el gasto quedó autorizado.');
    await pase('intendencia', 'compras');
    await compras.goto(urlPedido);
    d = await abrir(compras, `Hacer la orden de compra de ${PROVEEDOR}`, /Orden de compra n\.º/);
    await d.getByLabel(/^Entregar antes del/).fill(HOY);
    await confirmar(compras, d, 'Hacer la orden', 'Se hizo la orden de compra');
    await pase('compras', 'suministro');
    /** Suministro recibe, Compras agrega la factura y el expediente llega a Contaduría. */
    const entregarYFacturar = async (cantidad, remito, factura, importe) => {
      await suministro.goto(urlPedido);
      d = await abrir(suministro, `Registrar entrega de ${PROVEEDOR}`, `Entrega de ${PROVEEDOR}`);
      await d.getByLabel('Número de remito').fill(remito);
      await d.getByLabel(/^Recibido bien/).fill(cantidad);
      await confirmar(suministro, d, 'Registrar', 'Se registró la entrega');
      await pase('suministro', 'compras');
      await compras.goto(urlPedido);
      d = await abrir(compras, `Agregar factura de ${PROVEEDOR}`, `Factura de ${PROVEEDOR}`);
      await d.getByLabel('Tipo').selectOption('A');
      await d.getByLabel('Punto de venta').fill('13');
      await d.getByLabel('Número', { exact: true }).fill(factura);
      await d.getByLabel('Importe total').fill(importe);
      await confirmar(compras, d, 'Agregar', 'La factura coincide');
      await pase('compras', 'conta');
    };
    await entregarYFacturar('50', '0001-00010288', '37005', '50.000');
    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir compromiso de gastos', 'Afectación presupuestaria: compromiso de gastos');
    await confirmar(conta, d, 'Emitir', 'Se emitió el compromiso de gastos');
    await conta.getByRole('status').filter({ hasText: 'Falta la orden de pago (Contaduría)' }).waitFor();
    ok('pedido de $ 60.000 con una primera entrega de $ 50.000 llevada hasta el compromiso: el pedido muestra que falta la orden de pago');

    // --- Contaduría: numeración y orden de pago ---
    const usado = Number(sql(`SELECT COALESCE(max(numero), 0) FROM tesoreria.orden_pago WHERE anio = ${ANIO}`));
    const numero = Math.max(4487, usado + 1);
    await conta.goto(`${WEB}/tesoreria/configuracion`);
    // Contaduría ve las retenciones vigentes, pero no las carga ni las cambia.
    await conta.getByRole('heading', { name: 'Retenciones (IIBB, ARCA y otras)' }).waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Agregar retención' }).count(), 0, 'Contaduría no agrega retenciones');
    assert.equal(await conta.getByRole('button', { name: /^Editar la retención/ }).count(), 0, 'Contaduría no edita retenciones');
    await conta.getByRole('button', { name: /Cambiar.*orden de pago/ }).click();
    d = conta.getByRole('dialog', { name: /Próximo número de orden de pago/ });
    await d.getByLabel('Próximo número').fill(String(numero));
    await confirmar(conta, d, 'Guardar', 'Se guardó el próximo número.');
    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir orden de pago', 'Afectación presupuestaria: orden de pago');
    await d.getByText(`Se emite con el n.º ${numero} por $ 50.000,00`).waitFor();
    await d.getByLabel(new RegExp(PROVEEDOR)).selectOption('cheque');
    await confirmar(conta, d, 'Emitir', 'Se emitió la orden de pago');
    await conta.getByRole('heading', { name: `Orden de pago n.º ${numero}/${ANIO} del ${HOY.split('-').reverse().join('/')} por $ 50.000,00` }).waitFor();
    await conta.getByRole('status').filter({ hasText: 'Falta la intervención concomitante (Auditoría)' }).waitFor();
    ok(`Contaduría fija su numeración y emite la orden de pago n.º ${numero}`);

    await conta.getByRole('link', { name: 'Ver para imprimir y firmar' }).click();
    await conta.waitForURL(`${WEB}/tesoreria/ordenes/**`);
    await conta.getByText('CINCUENTA MIL CON 00/100').waitFor();
    await conta.getByRole('cell', { name: '30-99999905-5' }).waitFor();
    await conta.getByRole('cell', { name: 'Factura A 00013-00037005' }).waitFor();
    await conta.getByText('Intendente / Secretario de Hacienda').waitFor();
    await conta.emulateMedia({ media: 'print' });
    assert.equal(await conta.getByRole('navigation', { name: 'Menú principal' }).isVisible(), false, 'al imprimir no sale el menú');
    await conta.screenshot({ path: path.join(CAPTURAS, 'tesoreria-orden-impresion.png'), fullPage: true });
    await conta.emulateMedia({ media: 'screen' });
    ok('la orden se ve como el papel (importe en letras, CUIT, factura, firmas) y se imprime sin el menú');
    await pase('conta', 'auditoria');

    // --- Auditoría: intervención concomitante ---
    await auditoria.goto(urlPedido);
    d = await abrir(auditoria, 'Registrar intervención concomitante', `Intervención concomitante sobre la orden n.º ${numero}/${ANIO}`);
    await d.getByLabel('Favorable, con salvedades').check();
    await d.getByLabel(/Observaciones/).fill('Tesorería rinde dentro de las 48 h y retiene IIBB y Ganancias (PRUEBA-E2E).');
    await confirmar(auditoria, d, 'Registrar', 'Se registró la intervención concomitante.');
    await auditoria.getByText(/Intervención concomitante n\.º \d+ del/).waitFor();
    await auditoria.getByRole('status').filter({ hasText: 'Falta pagar (Tesorería)' }).waitFor();
    ok('Auditoría registra la intervención concomitante favorable con salvedades');
    await pase('auditoria', 'tesoreria');

    // --- Tesorería: pago con retenciones, certificado y recibo ---
    await tesoreria.goto(urlPedido);
    d = await abrir(tesoreria, `Registrar pago a ${PROVEEDOR}`, `Pago a ${PROVEEDOR}`);
    const iibb = d.getByLabel(/PRUEBA-E2E Ingresos Brutos/);
    assert.equal(await iibb.inputValue(), '1250,00');
    const gan = d.getByLabel(/PRUEBA-E2E Ganancias/);
    assert.equal(await gan.inputValue(), '0,00');
    // Si fuera no inscripto: escala sobre $ 50.000 → $ 1.000 + 20 % de $ 40.000 = $ 9.000.
    await d.getByLabel('Condición del proveedor').selectOption({ label: 'No inscripto' });
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 39.750,00' }).waitFor();
    assert.equal(await gan.inputValue(), '9000,00');
    await d.getByLabel('Condición del proveedor').selectOption({ label: 'Inscripto' });
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 48.750,00' }).waitFor();
    assert.equal(await gan.inputValue(), '0,00');
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 48.750,00' }).waitFor();
    await d.getByText(`Versión del ${HOY.split('-').reverse().join('/')} al ${HOY.split('-').reverse().join('/')} · PRUEBA-E2E RG 1/2026`).waitFor();
    // Con la fecha de ayer no hay versiones vigentes (empiezan hoy): no se retiene nada.
    const AYER = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(
      new Date(Date.now() - 24 * 3600 * 1000),
    );
    const fechaPago = d.getByLabel('Fecha del pago');
    await fechaPago.fill(AYER);
    await d.getByText(/Sin parámetros vigentes a esa fecha \(no se retienen\): PRUEBA-E2E Ganancias, PRUEBA-E2E Ingresos Brutos/).waitFor();
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 50.000,00' }).waitFor();
    await fechaPago.fill(HOY);
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 48.750,00' }).waitFor();
    assert.equal(await iibb.inputValue(), '1250,00');
    await iibb.fill('1000');
    await d.getByLabel('Motivo del cambio').waitFor();
    await d.getByRole('status').filter({ hasText: 'Neto a pagar: $ 49.000,00' }).waitFor();
    await iibb.fill('1250,00');
    assert.equal(await d.getByLabel('Motivo del cambio').count(), 0, 'sin cambios no pide motivo');
    assert.equal(await d.getByLabel('Medio').inputValue(), 'cheque', 'trae el medio de la orden');
    await d.getByLabel('N.º de cheque o de transferencia').fill('00012345');
    await confirmar(tesoreria, d, 'Registrar pago', 'Se registró el pago');
    await tesoreria.getByText('Retenciones $ 1.250,00 · neto $ 48.750,00').waitFor();
    await tesoreria.getByRole('status').filter({ hasText: 'Faltan los recibos de los proveedores (Tesorería)' }).waitFor();
    ok('Tesorería paga con cheque: con fecha de ayer no hay versiones vigentes; hoy retiene $ 1.250 de IIBB (2,5 %), Ganancias $ 0 (inscripto, debajo del monto no sujeto; no inscripto daría $ 9.000 por escala); neto $ 48.750');

    await tesoreria.getByRole('link', { name: /Certificado \d{6}\/\d{4}/ }).click();
    await tesoreria.waitForURL(`${WEB}/tesoreria/certificados/**`);
    await tesoreria.getByRole('heading', { name: 'Certificado de retención: PRUEBA-E2E Ingresos Brutos' }).waitFor();
    await tesoreria.getByText('CUIT 30-99999999-7').waitFor();
    await tesoreria.getByText('PRUEBA-E2E RG 1/2026').waitFor();
    await tesoreria.getByText('$ 1.250,00').first().waitFor();
    await tesoreria.screenshot({ path: path.join(CAPTURAS, 'tesoreria-certificado.png'), fullPage: true });
    ok('el certificado de retención muestra agente, sujeto retenido, base, alícuota e importe');

    await tesoreria.goto(urlPedido);
    d = await abrir(tesoreria, `Agregar recibo de ${PROVEEDOR}`, `Recibo de ${PROVEEDOR}`);
    await d.getByLabel('Número del recibo').fill('0001-00000123');
    await confirmar(tesoreria, d, 'Agregar', 'Se agregó el recibo al expediente.');
    await tesoreria.getByRole('status').filter({ hasText: 'Pagado: listo para archivar' }).waitFor();
    await tesoreria.screenshot({ path: path.join(CAPTURAS, 'tesoreria-pagado.png'), fullPage: true });
    ok('Tesorería agrega el recibo: la orden queda pagada y el expediente listo para archivar');

    // --- Listados y permisos ---
    await tesoreria.goto(`${WEB}/tesoreria?estado=pagada`);
    await tesoreria.getByText(`Orden de pago n.º ${numero}/${ANIO} · Expediente ${IDENT}`).waitFor();
    await tesoreria.getByText('Pagado: listo para archivar').first().waitFor();
    await tesoreria.goto(`${WEB}/tesoreria/retenciones`);
    await tesoreria.getByRole('row').filter({ hasText: PROVEEDOR }).filter({ hasText: '$ 1.250,00' }).waitFor();
    await conta.goto(`${WEB}/tesoreria/retenciones`);
    await conta.getByRole('row').filter({ hasText: PROVEEDOR }).filter({ hasText: '$ 1.250,00' }).waitFor();
    await conta.getByRole('link', { name: 'Parámetros y versiones' }).click();
    await conta.getByRole('link', { name: 'Conceptos, versiones y reglas de PRUEBA-E2E Ingresos Brutos' }).click();
    await conta.getByRole('heading', { name: 'Historial de cambios' }).waitFor();
    await conta.getByRole('row').filter({ hasText: '1 retención(es)' }).filter({ hasText: '1 regla(s)' }).waitFor();
    assert.equal(
      await conta.getByRole('button', { name: /Agregar|Corregir|Borrar|Editar/ }).count(),
      0,
      'Contaduría solo mira',
    );
    await conta.goto(`${WEB}/tesoreria/retenciones/proveedores`);
    await conta.getByText('PRUEBA-E2E Ganancias: Inscripto').first().waitFor();
    assert.equal(await conta.getByRole('button', { name: /Cargar|Cambiar|Agregar/ }).count(), 0, 'Contaduría no cambia fichas');
    const extrano = await nueva();
    await ingresar(extrano, 'usuario.prueba', 'Prueba-Usuario-2026');
    await extrano.goto(`${WEB}/tesoreria/retenciones/parametros`);
    await extrano.getByText('Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores.').waitFor();
    ok('listado de órdenes y de retenciones del mes; Contaduría ve retenciones, versiones e historial sin poder cambiarlos; otra oficina no');

    const enBase = sql(
      "SELECT o.numero || '/' || p.retenciones || '/' || p.neto || '/' || p.recibo_numero || '/' || " +
        "(SELECT count(*) FROM gasto.intervencion i WHERE i.orden_pago_id = o.id) " +
        'FROM tesoreria.orden_pago o JOIN tesoreria.pago p ON p.orden_pago_id = o.id ' +
        "JOIN expedientes.expediente e ON e.id = o.expediente_id WHERE e.letra = 'ZZZ' AND NOT p.anulado",
    );
    assert.equal(enBase, `${numero}/1250.00/48750.00/0001-00000123/1`);
    ok('en la base: orden, pago con $ 1.250 retenidos, neto $ 48.750, recibo e intervención concomitante');

    // --- Segunda entrega: lo que faltaba, con su compromiso, su orden de pago y su pago ---
    await pase('tesoreria', 'suministro');
    await suministro.goto(urlPedido);
    await suministro.getByRole('status').filter({ hasText: 'Faltan entregas (Suministro)' }).waitFor();
    await entregarYFacturar('10', '0001-00010299', '37006', '10.000');
    await conta.goto(urlPedido);
    d = await abrir(conta, 'Emitir compromiso de gastos', 'Afectación presupuestaria: compromiso de gastos');
    await d.getByText('$ 10.000,00').waitFor();
    await confirmar(conta, d, 'Emitir', 'Se emitió el compromiso de gastos');
    const segunda = (p) => p.getByRole('region', { name: /Orden de pago y pago 2 de 2/ });
    await segunda(conta).getByRole('status').filter({ hasText: 'Falta la orden de pago (Contaduría)' }).waitFor();
    d = await abrir(conta, 'Emitir orden de pago', 'Afectación presupuestaria: orden de pago');
    await d.getByText(`Se emite con el n.º ${numero + 1} por $ 10.000,00`).waitFor();
    await d.getByLabel(new RegExp(PROVEEDOR)).selectOption('transferencia');
    await confirmar(conta, d, 'Emitir', 'Se emitió la orden de pago');
    await pase('conta', 'auditoria');
    await auditoria.goto(urlPedido);
    d = await abrir(auditoria, 'Registrar intervención concomitante', `Intervención concomitante sobre la orden n.º ${numero + 1}/${ANIO}`);
    await d.getByLabel('Favorable', { exact: true }).check();
    await confirmar(auditoria, d, 'Registrar', 'Se registró la intervención concomitante.');
    await pase('auditoria', 'tesoreria');
    await tesoreria.goto(urlPedido);
    d = await abrir(tesoreria, `Registrar pago a ${PROVEEDOR}`, `Pago a ${PROVEEDOR}`);
    await d.getByLabel('N.º de cheque o de transferencia').fill('TRF-0002');
    await confirmar(tesoreria, d, 'Registrar pago', 'Se registró el pago');
    d = await abrir(tesoreria, `Agregar recibo de ${PROVEEDOR}`, `Recibo de ${PROVEEDOR}`);
    await d.getByLabel('Número del recibo').fill('0001-00000124');
    await confirmar(tesoreria, d, 'Agregar', 'Se agregó el recibo al expediente.');
    await segunda(tesoreria).getByRole('status').filter({ hasText: 'Pagado: listo para archivar' }).waitFor();
    await tesoreria.screenshot({ path: path.join(CAPTURAS, 'orden-dos-pagos.png'), fullPage: true });
    const pagado = sql(
      "SELECT count(*) || '/' || sum(p.importe) FROM tesoreria.pago p JOIN tesoreria.orden_pago o ON o.id = p.orden_pago_id " +
        "JOIN expedientes.expediente e ON e.id = o.expediente_id WHERE e.letra = 'ZZZ' AND NOT p.anulado",
    );
    assert.equal(pagado, '2/60000.00');
    ok('la segunda entrega se factura y se paga aparte: dos pagos por $ 60.000, lo que autorizó el decreto');

    // --- Informes de Compras, con la compra ya pagada ---
    sql(
      "UPDATE gasto.remito_linea SET rechazada = 2, motivo_rechazo = 'PRUEBA-E2E Llegó roto' WHERE remito_id = " +
        "(SELECT id FROM gasto.remito WHERE numero = '0001-00010299' AND NOT anulado)",
    );
    const informes = await nueva({ deviceScaleFactor: 2 });
    await ingresar(informes, 'compras.prueba', 'Prueba-Compras-2026');
    await informes.goto(`${WEB}/compras`);
    await informes.getByRole('navigation', { name: 'Secciones de compras' }).getByRole('link', { name: 'Informes' }).click();
    await informes.getByLabel('Oficina que pide').selectOption({ label: OF.pide[1] });
    await informes.getByRole('button', { name: 'Ver', exact: true }).click();
    await informes.waitForURL(/oficina=PRBA/);
    const total = informes.getByRole('row', { name: /^Total/ });
    await total.waitFor();
    assert.deepEqual(await total.getByRole('cell').allInnerTexts(), ['1', '$ 60.000,00', '$ 60.000,00', '$ 60.000,00']);
    await informes.screenshot({ path: path.join(CAPTURAS, 'informes-gasto.png'), fullPage: true });
    const excel = await informes.request.get(
      `${WEB}${await informes.getByRole('link', { name: 'Descargar en Excel' }).getAttribute('href')}`,
    );
    assert.equal(excel.status(), 200);
    assert.match(excel.headers()['content-disposition'], /gasto-en-compras-\d{8}-\d{8}\.xlsx/);
    assert.equal((await excel.body()).subarray(0, 2).toString(), 'PK');
    await informes.getByRole('link', { name: 'Por mes' }).click();
    await informes.getByRole('rowheader', { name: `${HOY.slice(5, 7)}/${ANIO}` }).waitFor();
    ok('informe de gasto: $ 60.000 ordenados, facturados y pagados, por proveedor y por mes, y en Excel');

    await informes.getByRole('link', { name: 'Por proveedor' }).click();
    await informes.getByRole('link', { name: PROVEEDOR }).click();
    await informes.getByRole('heading', { name: PROVEEDOR }).waitFor();
    await informes.getByText('Entregó a tiempo: 1').waitFor();
    await informes.getByText('PRUEBA-E2E Llegó roto').waitFor();
    await informes.screenshot({ path: path.join(CAPTURAS, 'informes-proveedor.png'), fullPage: true });
    await informes.goto(`${WEB}/compras/informes/demoras?oficina=PRBA`);
    await informes.getByText('Del pedido al primer pago, 0 días en promedio (1 compra pagada).').waitFor();
    assert.equal(await informes.getByText('Ninguna').count(), 12, 'la compra pagada no espera ningún paso');
    await informes.screenshot({ path: path.join(CAPTURAS, 'informes-demoras.png'), fullPage: true });
    ok('ficha del proveedor con la entrega a tiempo y lo rechazado, y demora de cada paso');

    // Otra compra del mismo artículo, ya confirmada y en Compras.
    sql(
      'INSERT INTO expedientes.expediente (id, numero, letra, anio, asunto, fecha_caratula, oficina_iniciadora, ' +
        'oficina_actual, estado, fojas_iniciales, ultimo_folio, cantidad_actuaciones, creado_en, creado_por, ' +
        `actualizado_en, llego_en) VALUES (gen_random_uuid(), 99945, 'ZZZ', ${ANIO}, 'Otra compra PRUEBA-E2E', ` +
        "current_date, 'PRBA', 'PRBB', 'en_oficina', 1, 1, 0, now(), 'PRUEBA-E2E', now(), now())",
    );
    sql(
      'INSERT INTO compras.pedido (id, anio, numero, expediente_id, oficina_solicitante, oficina_destino, fecha, ' +
        'observaciones, justificacion, estado, creado_en, creado_por, confirmado_en, confirmado_por, actualizado_en) ' +
        `SELECT gen_random_uuid(), ${ANIO}, 99945, id, 'PRBA', 'PRBA', current_date, '', 'PRUEBA-E2E', 'confirmado', ` +
        "now(), 'PRUEBA-E2E', now(), 'PRUEBA-E2E', now() FROM expedientes.expediente WHERE numero = 99945 AND letra = 'ZZZ'",
    );
    sql(
      'INSERT INTO compras.pedido_item (id, pedido_id, orden, descripcion, cantidad, unidad, motivo_adjudicacion) ' +
        "SELECT gen_random_uuid(), n.id, 1, upper(i.descripcion), 10, i.unidad, '' FROM compras.pedido n, " +
        'compras.pedido_item i JOIN compras.pedido p ON p.id = i.pedido_id JOIN expedientes.expediente e ' +
        "ON e.id = p.expediente_id WHERE n.numero = 99945 AND e.letra = 'ZZZ' AND e.numero = 99904",
    );
    await informes.goto(`${WEB}/compras/pedidos/${sql('SELECT id FROM compras.pedido WHERE numero = 99945')}`);
    d = await abrir(informes, 'Cargar presupuesto', 'Cargar presupuesto');
    await d.getByText(`Último pagado: $ 1.000,00 el ${ddmm(HOY)}, a ${PROVEEDOR}`).waitFor();
    await informes.screenshot({ path: path.join(CAPTURAS, 'informes-ultimo-precio.png') });
    await d.getByLabel('Proveedor', { exact: true }).selectOption({ label: PROVEEDOR });
    await d.getByLabel(/^1\. /).fill('1.300');
    await confirmar(informes, d, 'Cargar', 'Se cargó el presupuesto');
    await informes.getByText('⚠ 30 % más').waitFor();
    await informes.getByText('⚠ marca las subas de más de 20 %.').waitFor();
    await informes.locator('section[aria-labelledby="t-cuadro"]').screenshot({ path: path.join(CAPTURAS, 'informes-suba.png') });
    ok('al cargar un presupuesto muestra el último precio pagado y avisa que subió 30 %');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, 'hacienda.prueba', 'Prueba-Hacienda-2026');
    await m.goto(urlPedido);
    await m.getByRole('heading', { name: 'Orden de pago y pago' }).first().waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    for (const ruta of ['informes', 'informes/demoras']) {
      await m.goto(`${WEB}/compras/${ruta}`);
      await m.getByRole('button', { name: 'Ver', exact: true }).waitFor();
      const sobra = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(sobra <= 1, `${ruta} no se desborda en celular (sobra ${sobra}px)`);
    }
    await m.screenshot({ path: path.join(CAPTURAS, 'tesoreria-celular.png'), fullPage: true });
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
