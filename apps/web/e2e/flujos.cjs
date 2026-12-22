/* Prueba de punta a punta de los recorridos por tipo de trámite, en un navegador real.
 *
 * Requiere los servicios de desarrollo (API :8000, frontend :3000, Keycloak con los usuarios
 * mesa.prueba, compras.prueba y contador.prueba). Usa Playwright (ver docs/desarrollo.md).
 *
 *   E2E_DB_URL=postgresql://municipal_migrator:...@localhost:5433/municipal node apps/web/e2e/flujos.cjs
 *
 * Con datos ficticios: dos oficinas de prueba («PRUEBA-E2E Compras» y «PRUEBA-E2E Contaduría») y un
 * tipo de trámite de prueba con este recorrido: 1) la oficina que inicia agrega una actuación;
 * 2) Contaduría da su aprobación; 3) vuelve a Compras, que cierra. Mesa de Entradas registra la
 * carátula 99902-ZZZ con ese tipo; el pase solo aparece cuando está lo que pide el paso y va a la
 * oficina que sigue; Contaduría lo devuelve con motivo; después aprueba y el expediente termina el
 * recorrido. También: a un expediente sin tipo se le da tipo, y la pestaña de recorridos muestra el
 * de Compra cargado.
 *
 * Solo corre si la base no tiene ya las oficinas PRBA/PRBB, el tipo PRBFLU ni expedientes ZZZ. Al
 * terminar los borra (con psql y E2E_DB_URL, o dentro del contenedor de la base). Nunca apuntar a
 * producción.
 */
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const WEB = process.env.E2E_WEB_URL ?? 'http://localhost:3000';
const KEYCLOAK = process.env.E2E_KEYCLOAK_URL ?? 'http://localhost:8080';
const DB_URL = process.env.E2E_DB_URL ?? '';
for (const url of [WEB, KEYCLOAK, DB_URL || 'http://localhost']) {
  if (!/^[a-z+]+:\/\/([^@]*@)?(localhost|127\.0\.0\.1)(:\d+)?(\/\w*)?$/.test(url)) {
    throw new Error(`La prueba solo corre contra servicios locales, no contra ${url}`);
  }
}

const IDENT = '99902-ZZZ-2026';
const SIN_TIPO = '99903-ZZZ-2026';
const COMPRAS = 'PRUEBA-E2E Compras';
const CONTADURIA = 'PRUEBA-E2E Contaduría';
const TRAMITE = 'PRUEBA-E2E Trámite';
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

function limpiar() {
  const sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql(
    "DELETE FROM expedientes.flujo_flecha WHERE flujo_id IN (SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU')",
  );
  sql(
    "DELETE FROM expedientes.flujo_paso WHERE flujo_id IN (SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU')",
  );
  sql("DELETE FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU'");
  sql("DELETE FROM expedientes.tipo_tramite WHERE codigo = 'PRBFLU'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
}

function preparar() {
  const ahora = "now(), 'prueba e2e'";
  sql(
    `INSERT INTO expedientes.oficina (codigo, nombre, letra, activa, actualizado_en, actualizado_por) VALUES ` +
      `('PRBA', '${COMPRAS}', 'PRBA', true, ${ahora}), ('PRBB', '${CONTADURIA}', 'PRBB', true, ${ahora})`,
  );
  sql(
    `INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ` +
      `('${crypto.randomUUID()}', 'PRBA', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, ${ahora}), ` +
      `('${crypto.randomUUID()}', 'PRBB', 'contador.prueba@rivadavia.test', 'Contadora De Prueba', true, ${ahora})`,
  );
  sql(`INSERT INTO expedientes.tipo_tramite VALUES ('PRBFLU', '${TRAMITE}', true, ${ahora})`);
  const flujo = crypto.randomUUID();
  sql(`INSERT INTO expedientes.flujo VALUES ('${flujo}', 'PRBFLU', 1, ${ahora})`);
  const pasosFlujo = [
    [null, 'Nota de pedido', [{ requisito: 'actuacion' }]],
    ['PRBB', 'Da el OK', [{ requisito: 'aprobacion', oficina: 'PRBB' }]],
    ['PRBA', 'Cierre', [{ requisito: 'actuacion' }]],
  ];
  pasosFlujo.forEach(([oficina, tarea, req], i) => {
    sql(
      `INSERT INTO expedientes.flujo_paso VALUES ('${flujo}', ${i + 1}, ${oficina ? `'${oficina}'` : 'NULL'}, ` +
        `'${tarea}', '${JSON.stringify(req)}'::jsonb, NULL, 'paso', ${(i + 1) * 240}, 0)`,
    );
  });
  // Inicio (4) y Fin (5) con flechas en fila, como quedan los recorridos al migrar.
  sql(
    `INSERT INTO expedientes.flujo_paso VALUES ('${flujo}', 4, NULL, 'Inicio', '[]'::jsonb, NULL, 'inicio', 0, 0), ` +
      `('${flujo}', 5, NULL, 'Fin', '[]'::jsonb, NULL, 'fin', 960, 0)`,
  );
  sql(
    `INSERT INTO expedientes.flujo_flecha (flujo_id, desde, hacia) VALUES ` +
      [[4, 1], [1, 2], [2, 3], [3, 5]].map(([a, b]) => `('${flujo}', ${a}, ${b})`).join(', '),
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

async function recibir(pagina, url) {
  await pagina.goto(url);
  await pagina.getByRole('button', { name: 'Recibir expediente' }).click();
  await confirmar(
    pagina,
    pagina.getByRole('dialog', { name: /Recibir el expediente/ }),
    'Confirmar recepción',
    'Recibiste el expediente',
  );
}

async function actuar(pagina, boton, texto) {
  await pagina.getByRole('button', { name: boton, exact: true }).click();
  const d = pagina.getByRole('dialog', { name: boton });
  await d.getByLabel('Texto', { exact: true }).fill(texto);
  await confirmar(pagina, d, 'Agregar', 'Se agregó la actuación al expediente.');
}

async function darPase(pagina, oficina) {
  await pagina.getByRole('button', { name: `Dar pase a ${oficina}` }).click();
  const d = pagina.getByRole('dialog', { name: 'Dar pase a otra oficina' });
  const opciones = await d.getByLabel('Pasar a').locator('option:not([disabled])').allTextContents();
  assert.deepEqual(opciones, [oficina], 'el pase solo ofrece la oficina que sigue en el recorrido');
  await d.getByLabel('Providencia').fill(`Pasen las presentes actuaciones a ${oficina}.`);
  await confirmar(pagina, d, 'Dar pase', 'Se dio el pase.');
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM expedientes.tipo_tramite WHERE codigo = 'PRBFLU')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba PRBA/PRBB/PRBFLU/ZZZ: esta prueba no corre para no tocarlos.');
  }
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async () => {
    const ctx = await navegador.newContext({ locale: 'es-AR' });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    // --- Mesa de Entradas registra la carátula con tipo de trámite ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    for (const [numero, tipo] of [
      ['99902', TRAMITE],
      ['99903', 'Sin tipo (el pase es libre)'],
    ]) {
      await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
      const d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
      await d.getByLabel('Es un expediente anterior que ya tiene número').check();
      await d.getByLabel('Número', { exact: true }).fill(numero);
      await d.getByLabel('Letra').fill('zzz');
      await d.getByLabel('Año').fill('2026');
      await d.getByLabel('Fecha de la carátula').fill('2026-12-01');
      await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
      await d.getByLabel('Tipo de trámite').selectOption({ label: tipo });
      await d.getByLabel('Asunto').fill('Trámite de prueba PRUEBA-E2E');
      await d.getByRole('button', { name: 'Registrar', exact: true }).click();
      await mesa.getByRole('heading', { name: `Expediente ${numero}-ZZZ-2026` }).waitFor();
      if (numero === '99902') {
        await mesa.getByRole('region', { name: `Recorrido del trámite: ${TRAMITE}` }).waitFor();
      }
      await mesa.goto(`${WEB}/expedientes`);
    }
    ok(`registra ${IDENT} con tipo «${TRAMITE}» y ${SIN_TIPO} sin tipo`);

    // --- Mesa de Entradas le pone plazo al primer paso ---
    // En el lienzo: toca la caja del paso 1, carga el plazo y guarda (no crea versión nueva).
    await mesa.goto(`${WEB}/expedientes/flujos?tipo=PRBFLU`);
    await mesa.locator('.react-flow__node[data-id="1"]').click();
    await mesa.getByLabel(/Plazo en días hábiles/).fill('2');
    await mesa.getByRole('button', { name: 'Guardar recorrido' }).click();
    await mesa.getByRole('status').filter({ hasText: 'Se guardó la ubicación de las cajas y los plazos.' }).waitFor();
    await mesa.locator('.react-flow__node[data-id="1"]').getByText('2 d. háb.').waitFor();
    ok('Mesa de Entradas pone 2 días hábiles de plazo al primer paso desde el lienzo');

    // --- Compras: sin la nota no hay pase; con la nota, el pase va solo a Contaduría ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(`${WEB}/expedientes`);
    await compras.getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) }).click();
    await compras.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const url = compras.url().split('?')[0];
    const recorrido = compras.getByRole('region', { name: `Recorrido del trámite: ${TRAMITE}` });
    await recorrido.getByText('0 de 3 pasos').waitFor();
    const requisitos = compras.getByRole('list', { name: 'Requisitos del pase' });
    await compras.getByText(`Para pasar a ${CONTADURIA}:`).waitFor();
    await requisitos.getByText(`Falta que ${COMPRAS} agregue una actuación`).waitFor();
    await recorrido.getByText('Plazo del paso: 2 días hábiles desde que llegó a la oficina.').waitFor();
    await recorrido.getByText(/^(Vence el|El plazo vence hoy)/).waitFor();
    assert.equal(await compras.getByRole('button', { name: /^Dar pase/ }).count(), 0, 'sin la nota no se ofrece el pase');
    await compras.screenshot({ path: path.join(CAPTURAS, 'flujos-falta-requisito.png'), fullPage: true });
    ok('Compras ve el recorrido y lo que falta; el pase no aparece');

    // Llegó hace un mes: aparece vencido en la bandeja y en el inicio.
    sql(`UPDATE expedientes.expediente SET llego_en = now() - interval '30 days' WHERE numero = 99902 AND letra = 'ZZZ'`);
    await compras.goto(`${WEB}/expedientes`);
    await compras
      .getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) })
      .getByText(/^Plazo vencido el \d{2}\/\d{2}\/\d{4}/)
      .waitFor();
    await compras.goto(`${WEB}/inicio`);
    const tablero = compras.getByRole('region', { name: 'Expedientes' });
    assert.equal(await tablero.getByRole('definition').nth(2).textContent(), '1', 'uno con plazo vencido');
    ok('con el plazo pasado se marca «Plazo vencido» en la bandeja y cuenta en el inicio');
    await compras.goto(url);

    await actuar(compras, 'Agregar la nota inicial', 'Nota de pedido de prueba (PRUEBA-E2E).');
    await compras.getByRole('list', { name: 'Requisitos del pase' }).getByLabel('Cumplido').waitFor();
    await darPase(compras, CONTADURIA);
    ok('con la nota aparece «Dar pase a PRUEBA-E2E Contaduría» y solo ofrece esa oficina');

    // --- Contaduría: le falta su aprobación; devuelve con motivo ---
    const conta = await nueva();
    await ingresar(conta, 'contador.prueba', 'Prueba-Contador-2026');
    await recibir(conta, url);
    await conta.getByRole('list', { name: 'Requisitos del pase' }).getByText(`Falta la aprobación de ${CONTADURIA}`).waitFor();
    assert.equal(await conta.getByRole('button', { name: /^Dar pase/ }).count(), 0);
    await conta.getByRole('button', { name: 'Devolver' }).click();
    let d = conta.getByRole('dialog', { name: 'Devolver a una oficina anterior' });
    assert.deepEqual(await d.getByLabel('Devolver a').locator('option').allTextContents(), [COMPRAS]);
    await d.getByLabel('Motivo').fill('Falta la firma en la nota de pedido.');
    await confirmar(conta, d, 'Devolver', 'Se devolvió el expediente.');
    await conta.getByText(`Devolución a ${COMPRAS}`).waitFor();
    ok('Contaduría ve que falta su aprobación y lo devuelve a Compras con motivo');

    await recibir(compras, url);
    await compras.getByText('Falta la firma en la nota de pedido.').waitFor();
    await compras.getByRole('list', { name: 'Requisitos del pase' }).getByText(`Falta que ${COMPRAS} agregue una actuación`).waitFor();
    await actuar(compras, 'Agregar una actuación', 'Se agrega la nota firmada (PRUEBA-E2E).');
    await darPase(compras, CONTADURIA);
    ok('Compras lo recibe, corrige y vuelve a darle pase');

    // --- Contaduría aprueba y pasa al último paso ---
    await recibir(conta, url);
    await conta.getByRole('button', { name: 'Registrar la aprobación' }).click();
    d = conta.getByRole('dialog', { name: `Registrar la aprobación de ${CONTADURIA}` });
    await d.getByLabel('Texto de la aprobación').fill('Apruébase lo solicitado (PRUEBA-E2E).');
    await confirmar(conta, d, 'Registrar la aprobación', 'Se agregó la actuación al expediente.');
    await conta.getByText(/\d+\. Aprobación · PRUEBA-E2E Contaduría/).waitFor();
    await darPase(conta, COMPRAS);
    ok('Contaduría registra la aprobación y el pase vuelve a Compras');

    await recibir(compras, url);
    await compras.getByText('Para terminar el trámite:').waitFor();
    await actuar(compras, 'Agregar una actuación', 'Se cierra el trámite de prueba (PRUEBA-E2E).');
    await compras.getByText('Se completó el recorrido: el expediente está listo para archivar').waitFor();
    assert.equal(await compras.getByRole('button', { name: /^Dar pase/ }).count(), 0, 'último paso: no hay pase');
    await compras.screenshot({ path: path.join(CAPTURAS, 'flujos-completo.png'), fullPage: true });
    ok('en el último paso no hay pase: el recorrido queda completo para archivar');

    // --- Conservación: Mesa de Entradas define 10 años; Compras archiva y se ve hasta cuándo ---
    await mesa.goto(`${WEB}/expedientes/flujos?tipo=PRBFLU`);
    await mesa.getByRole('button', { name: `Definir conservación de ${TRAMITE}` }).click();
    const dCons = mesa.getByRole('dialog', { name: `Plazo de conservación: ${TRAMITE}` });
    await dCons.getByLabel(/Años/).fill('10');
    await confirmar(mesa, dCons, 'Guardar', 'Se conservan 10 años después de archivados.');
    await compras.goto(url);
    await compras.getByRole('button', { name: 'Archivar' }).click();
    const dArch = compras.getByRole('dialog', { name: `Archivar el expediente ${IDENT}` });
    await dArch.getByLabel('Motivo').fill('Trámite de prueba terminado (PRUEBA-E2E).');
    await confirmar(compras, dArch, 'Archivar', 'El expediente quedó archivado.');
    await compras.getByText(/^Conservar hasta el \d{2}\/\d{2}\/20\d{2} \(10 años\)$/).waitFor();
    // Archivado hace 11 años: aparece entre los que cumplieron el plazo (no se borra).
    sql(`UPDATE expedientes.expediente SET archivado_en = now() - interval '11 years' WHERE numero = 99902 AND letra = 'ZZZ'`);
    await mesa.goto(`${WEB}/expedientes/archivo`);
    await mesa.getByRole('link', { name: 'Cumplieron el plazo de conservación' }).click();
    await mesa.waitForURL(/cumplidos=si/);
    await mesa
      .getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) })
      .getByText(/^Cumplió el plazo de conservación \(10 años\)/)
      .waitFor();
    ok('Mesa de Entradas define 10 años de conservación; el archivado muestra hasta cuándo y aparece al cumplirse');

    // --- Expediente sin tipo: se le da tipo ---
    await mesa.goto(`${WEB}/expedientes/buscar`);
    await mesa.getByLabel('Número o asunto').fill(SIN_TIPO);
    await mesa.getByRole('button', { name: 'Buscar' }).click();
    await mesa.getByRole('link', { name: new RegExp(`Expediente ${SIN_TIPO}`) }).click();
    await mesa.getByRole('heading', { name: `Expediente ${SIN_TIPO}` }).waitFor();
    await mesa.getByRole('button', { name: 'Elegir tipo de trámite' }).click();
    d = mesa.getByRole('dialog', { name: `Tipo de trámite del expediente ${SIN_TIPO}` });
    await d.getByLabel('Tipo de trámite').selectOption({ label: TRAMITE });
    await confirmar(mesa, d, 'Guardar', 'Listo: el expediente sigue ahora el recorrido');
    await mesa.getByRole('region', { name: `Recorrido del trámite: ${TRAMITE}` }).waitFor();
    ok('Mesa de Entradas le da tipo a un expediente que no tenía');

    // --- Pestaña de recorridos ---
    await compras.goto(`${WEB}/expedientes`);
    await compras.getByRole('navigation', { name: 'Secciones de expedientes' }).getByRole('link', { name: 'Recorridos de trámites' }).click();
    await compras.waitForURL(`${WEB}/expedientes/flujos`);
    await compras.getByRole('link', { name: 'Compra', exact: true }).click();
    await compras.getByRole('heading', { name: /^Recorrido: Compra/ }).waitFor();
    await compras.locator('.react-flow__node-paso').first().waitFor();
    assert.equal(await compras.locator('.react-flow__node-paso').count(), 15);
    await compras.locator('.react-flow__node-paso').filter({ hasText: 'Intendencia' }).first().click();
    await compras.getByText('Para pasar: Tiene la aprobación de Intendencia.').waitFor();
    assert.equal(await compras.getByRole('button', { name: 'Guardar recorrido' }).count(), 0, 'Compras solo consulta');
    ok('la pestaña «Recorridos de trámites» dibuja el de Compra (15 pasos) y Compras solo lo consulta');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('sin errores en la consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos verificados. Se borraron las oficinas, el tipo y los expedientes de prueba.`);
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano PRBA/PRBB, el tipo PRBFLU y los expedientes ZZZ.');
  }
  process.exit(1);
});
