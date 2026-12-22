/* Prueba de punta a punta del editor de recorridos (lienzo), en un navegador real.
 *
 * Requiere los servicios de desarrollo (API :8000, frontend :3000, Keycloak con los usuarios
 * mesa.prueba, compras.prueba y contador.prueba). Usa Playwright (ver docs/desarrollo.md).
 *
 *   E2E_DB_URL=postgresql://municipal_migrator:...@localhost:5433/municipal node apps/web/e2e/recorridos.cjs
 *
 * Con datos ficticios: dos oficinas de prueba («PRUEBA-E2E Compras» y «PRUEBA-E2E Contaduría»).
 * Mesa de Entradas crea el tipo «PRUEBA-E2E Dibujado» y dibuja en el lienzo: Inicio → la oficina
 * que inicia agrega la nota → ¿Necesita dictamen? Sí → Contaduría (Dictamen) / No → Contaduría
 * (Cierre directo) → Fin. Registra la carátula 99905-ZZZ con ese tipo; Compras agrega la nota y,
 * al dar el pase, elige la respuesta «No»; Contaduría lo recibe en «Cierre directo» y ve el
 * recorrido dibujado con su paso resaltado. Compras ve los recorridos sin poder editarlos.
 *
 * Solo corre si la base no tiene ya las oficinas PRBA/PRBB, el tipo PRBDIB ni expedientes ZZZ. Al
 * terminar los borra. Nunca apuntar a producción.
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

const IDENT = '99905-ZZZ-2026';
const COMPRAS = 'PRUEBA-E2E Compras';
const CONTADURIA = 'PRUEBA-E2E Contaduría';
const TRAMITE = 'PRUEBA-E2E Dibujado';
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

function limpiar() {
  const sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  const flujos = "SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBDIB'";
  sql(`DELETE FROM expedientes.flujo_flecha WHERE flujo_id IN (${flujos})`);
  sql(`DELETE FROM expedientes.flujo_paso WHERE flujo_id IN (${flujos})`);
  sql("DELETE FROM expedientes.flujo WHERE tipo_codigo = 'PRBDIB'");
  sql("DELETE FROM expedientes.tipo_tramite WHERE codigo = 'PRBDIB'");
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
}

const caja = (p, id) => p.locator(`.react-flow__node[data-id="${id}"]`);

/** Arrastra una caja del lienzo a otra posición (en píxeles de pantalla). */
async function mover(p, id, dx, dy) {
  const b = await caja(p, id).boundingBox();
  await p.mouse.move(b.x + b.width / 2, b.y + 8);
  await p.mouse.down();
  await p.mouse.move(b.x + b.width / 2 + dx, b.y + 8 + dy, { steps: 12 });
  await p.mouse.up();
}

/** Une dos cajas arrastrando desde el punto derecho de una hasta el izquierdo de la otra. */
async function unir(p, desde, hacia, ladoDesde = 'r', ladoHacia = 'l') {
  const a = await caja(p, desde).locator(`.react-flow__handle[data-handleid="${ladoDesde}"]`).boundingBox();
  const b = await caja(p, hacia).locator(`.react-flow__handle[data-handleid="${ladoHacia}"]`).boundingBox();
  await p.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
  await p.mouse.down();
  await p.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 15 });
  await p.mouse.up();
  await p.locator(`.react-flow__edge[data-id="${desde}-${hacia}"]`).waitFor();
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM expedientes.tipo_tramite WHERE codigo = 'PRBDIB')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba PRBA/PRBB/PRBDIB/ZZZ: esta prueba no corre para no tocarlos.');
  }
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async () => {
    const ctx = await navegador.newContext({ locale: 'es-AR', viewport: { width: 1440, height: 1000 } });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    // --- Mesa de Entradas crea el tipo ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes/flujos`);
    await mesa.getByRole('button', { name: '+ Nuevo tipo de trámite' }).click();
    let d = mesa.getByRole('dialog', { name: 'Nuevo tipo de trámite' });
    await d.getByLabel('Nombre').fill(TRAMITE);
    await d.getByLabel(/Código corto/).fill('prbdib');
    await d.getByRole('button', { name: 'Crear y dibujar' }).click();
    await mesa.waitForURL(/tipo=PRBDIB/);
    await mesa.getByRole('heading', { name: new RegExp(`^Recorrido: ${TRAMITE}`) }).waitFor();
    assert.equal(await mesa.locator('.react-flow__node').count(), 3, 'arranca con inicio, nota y fin');
    ok('Mesa de Entradas crea el tipo y arranca con Inicio → nota → Fin');

    // --- Dibuja: saca la flecha nota → fin, agrega la decisión y dos pasos de Contaduría ---
    // La flecha es una línea recta (alto 0): se toca en su punto medio.
    const recta = await mesa.locator('.react-flow__edge[data-id="2-3"] .react-flow__edge-interaction').boundingBox();
    await mesa.mouse.click(recta.x + recta.width / 2, recta.y + recta.height / 2);
    await mesa.getByRole('button', { name: 'Borrar la flecha' }).click();
    await mover(mesa, '3', 700, 0);

    await mesa.getByRole('button', { name: '+ Decisión' }).click();
    await mesa.getByLabel('Pregunta').fill('¿Necesita dictamen?');
    await mover(mesa, '4', 220, 0);

    await mesa.getByRole('button', { name: '+ Paso' }).click();
    await mesa.getByLabel('Oficina', { exact: true }).selectOption({ label: CONTADURIA });
    await mesa.getByLabel('Qué hace').fill('Dictamen');
    await mesa.getByLabel('La oficina agregó una actuación', { exact: true }).check();
    await mover(mesa, '5', 420, -160);

    await mesa.getByRole('button', { name: '+ Paso' }).click();
    await mesa.getByLabel('Oficina', { exact: true }).selectOption({ label: CONTADURIA });
    await mesa.getByLabel('Qué hace').fill('Cierre directo');
    await mover(mesa, '6', 420, 160);

    await mesa.locator('.react-flow__controls-fitview').click();
    await mesa.waitForTimeout(500); // el zoom es animado: las cajas todavía se mueven
    await unir(mesa, '2', '4');
    await unir(mesa, '4', '5', 't', 'l');
    await unir(mesa, '4', '6', 'b', 'l');
    await mesa.locator('.react-flow__controls-fitview').click();
    await mesa.waitForTimeout(500); // el zoom es animado: las cajas todavía se mueven
    await unir(mesa, '5', '3', 'r', 't');
    await unir(mesa, '6', '3', 'r', 'b');
    await mesa.locator('.react-flow__edge[data-id="4-5"]').getByText('Sí').waitFor();
    await mesa.locator('.react-flow__edge[data-id="4-6"]').getByText('No').waitFor();
    ok('dibuja en el lienzo la decisión «¿Necesita dictamen?» con ramas Sí y No hacia Contaduría');

    // Un paso suelto no deja guardar: el mensaje dice qué corregir.
    await mesa.getByRole('button', { name: '+ Paso' }).click();
    await mesa.getByLabel('Qué hace').fill('Suelto');
    await mesa.getByRole('button', { name: 'Guardar recorrido' }).click();
    await mesa.getByRole('alert').filter({ hasText: 'Del paso «Suelto» tiene que salir una sola flecha' }).waitFor();
    await mesa.getByRole('button', { name: 'Borrar el paso' }).click();
    await mesa.getByRole('button', { name: 'Guardar recorrido' }).click();
    await mesa.getByRole('status').filter({ hasText: 'Se guardó el recorrido (versión 2)' }).waitFor();
    await mesa.screenshot({ path: path.join(CAPTURAS, 'recorridos-editor.png'), fullPage: true });
    ok('con un paso sin flecha avisa qué corregir; corregido, guarda la versión 2');

    await mesa.reload();
    await caja(mesa, '6').waitFor();
    await mesa.locator('.react-flow__edge').first().waitFor({ state: 'attached' }); // una flecha recta mide 0 de alto
    assert.equal(await mesa.locator('.react-flow__node').count(), 6, 'quedó guardado al recargar');
    assert.equal(await mesa.locator('.react-flow__edge').count(), 6);
    ok('al recargar, el recorrido dibujado sigue igual (6 cajas y 6 flechas)');

    // «Acomodar en filas»: de a cuatro por fila siguiendo las flechas; la segunda fila empieza en el quinto.
    await mesa.getByRole('button', { name: 'Acomodar en filas' }).click();
    await mesa.waitForTimeout(500);
    const cajaEn = async (id) => (await caja(mesa, id).boundingBox());
    const [c2, c4, c6, c3] = [await cajaEn('2'), await cajaEn('4'), await cajaEn('6'), await cajaEn('3')];
    assert.ok(c2.x < c4.x, 'la primera fila va de izquierda a derecha');
    assert.ok(c6.y > c4.y + c4.height, 'el quinto pasa a la fila de abajo');
    assert.ok(c3.x > c6.x && Math.abs(c3.y + c3.height / 2 - (c6.y + c6.height / 2)) < 5, 'el Fin sigue en esa fila');
    await mesa.getByRole('button', { name: 'Guardar recorrido' }).click();
    await mesa.getByRole('status').filter({ hasText: 'Se guardó la ubicación de las cajas y los plazos.' }).waitFor();
    await mesa.reload();
    await caja(mesa, '6').waitFor();
    await mesa.getByRole('heading', { name: new RegExp(`^Recorrido: ${TRAMITE}.*versión 2`) }).waitFor();
    const [d4, d6] = [await cajaEn('4'), await cajaEn('6')];
    assert.ok(d6.y > d4.y + d4.height, 'el acomodo quedó guardado');
    ok('«Acomodar en filas» ordena las cajas de a cuatro por fila y se guarda sin versión nueva');

    // --- Carátula con el tipo nuevo ---
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99905');
    await d.getByLabel('Letra').fill('zzz');
    await d.getByLabel('Año').fill('2026');
    await d.getByLabel('Fecha de la carátula').fill('2026-12-01');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Tipo de trámite').selectOption({ label: TRAMITE });
    await d.getByLabel('Asunto').fill('Trámite dibujado de prueba PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const url = mesa.url().split('?')[0];
    ok(`registra ${IDENT} con el tipo nuevo`);

    // --- Compras agrega la nota y, al dar el pase, contesta «No» ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(url);
    await actuar(compras, 'Agregar la nota inicial', 'Nota de pedido de prueba (PRUEBA-E2E).');
    await compras.getByText('Para dar el pase (depende de la respuesta de la decisión):').waitFor();
    await compras.getByRole('button', { name: 'Dar pase', exact: true }).click();
    d = compras.getByRole('dialog', { name: 'Dar pase a otra oficina' });
    const campo = d.getByLabel('Respuesta de la decisión y oficina');
    assert.deepEqual(await campo.locator('option:not([disabled])').allTextContents(), [
      `¿Necesita dictamen? Sí → ${CONTADURIA}`,
      `¿Necesita dictamen? No → ${CONTADURIA}`,
    ]);
    await campo.selectOption({ label: `¿Necesita dictamen? No → ${CONTADURIA}` });
    await d.getByLabel('Providencia').fill('No requiere dictamen. Pase a Contaduría para el cierre.');
    await confirmar(compras, d, 'Dar pase', 'Se dio el pase.');
    ok('al dar el pase, Compras elige la respuesta «No» de la decisión');

    // --- Contaduría lo recibe en «Cierre directo» y ve el dibujo con su paso resaltado ---
    const conta = await nueva();
    await ingresar(conta, 'contador.prueba', 'Prueba-Contador-2026');
    await recibir(conta, url);
    const recorrido = conta.getByRole('region', { name: `Recorrido del trámite: ${TRAMITE}` });
    await recorrido.getByRole('button', { name: 'Ver el recorrido dibujado' }).click();
    await caja(conta, '6').getByText('está acá').waitFor();
    assert.equal(await caja(conta, '5').getByText('está acá').count(), 0);
    await conta.screenshot({ path: path.join(CAPTURAS, 'recorridos-expediente.png'), fullPage: true });
    ok('Contaduría lo recibe en «Cierre directo» (rama No) y lo ve resaltado en el dibujo');

    // --- Compras consulta los recorridos sin poder editarlos ---
    await compras.goto(`${WEB}/expedientes/flujos?tipo=PRBDIB`);
    await compras.getByRole('heading', { name: new RegExp(`^Recorrido: ${TRAMITE}`) }).waitFor();
    assert.equal(await compras.getByRole('button', { name: 'Guardar recorrido' }).count(), 0);
    assert.equal(await compras.getByRole('button', { name: '+ Nuevo tipo de trámite' }).count(), 0);
    await caja(compras, '4').click();
    await compras.getByText(`No: ${CONTADURIA}`).waitFor();
    ok('Compras ve el recorrido y lo que pide cada caja, sin botones para editar');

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
  process.exitCode = 1;
});
