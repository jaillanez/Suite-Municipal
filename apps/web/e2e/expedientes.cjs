/* Prueba de punta a punta de expedientes y pases, en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios mesa.prueba, compras.prueba y contador.prueba. Usa Playwright (ver
 * docs/desarrollo.md).
 *
 *   node apps/web/e2e/expedientes.cjs
 *
 * Recorre el circuito con datos ficticios: Mesa de Entradas crea dos oficinas de prueba
 * («PRUEBA-E2E Compras» y «PRUEBA-E2E Contaduría»), suma a una persona en cada una y registra la
 * carátula 99901-ZZZ-2026; otra oficina todavía no lo ve y el administrador lo consulta sin
 * actuar; Compras agrega el pedido con un PDF, da un pase equivocado, lo anula y
 * da el pase correcto; Contaduría lo recibe y lo archiva; Mesa de Entradas lo busca y lo
 * desarchiva. También prueba que un usuario sin oficina no participa, la vista en celular y que
 * una carátula nueva recibe el número automático del año (al terminar se devuelve el contador).
 * Además: Mesa de Entradas carga la letra de una oficina y registra desde el celular una carátula
 * con esa letra y el asunto dictado (reconocimiento de voz simulado), y en un navegador sin
 * reconocimiento de voz no aparece el botón de dictar.
 *
 * Solo corre si la base no tiene ya las oficinas PRBA/PRBB ni expedientes con letra ZZZ (no toca
 * datos de nadie). Al terminar los borra. Para borrar usa psql: dentro del contenedor de la base
 * (por defecto) o con E2E_DB_URL (conexión del rol dueño del esquema). Nunca apuntar a producción.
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
const IDENT = `99901-ZZZ-${ANIO}`;
const COMPRAS = 'PRUEBA-E2E Compras';
const CONTADURIA = 'PRUEBA-E2E Contaduría';
const PDF = Buffer.from('%PDF-1.4\n% pedido de prueba PRUEBA-E2E\n%%EOF\n');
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

// Contador del año antes de la prueba, para devolverlo al terminar (la prueba registra una carátula
// con número automático).
let contadorPrevio = null;

function limpiar() {
  if (contadorPrevio !== null) {
    if (contadorPrevio === '') sql(`DELETE FROM expedientes.numerador WHERE anio = ${Number(ANIO)}`);
    else sql(`UPDATE expedientes.numerador SET ultimo = ${Number(contadorPrevio)} WHERE anio = ${Number(ANIO)}`);
  }
  const cual = "letra = 'ZZZ' OR oficina_iniciadora IN ('PRBA', 'PRBB')";
  const sub = `SELECT id FROM expedientes.expediente WHERE ${cual}`;
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql(`DELETE FROM expedientes.expediente WHERE ${cual}`);
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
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

async function abrirDesdeBandeja(pagina, seccion) {
  await pagina.goto(`${WEB}/expedientes`);
  await pagina
    .getByRole('region', { name: seccion })
    .getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) })
    .click();
  await pagina.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene oficinas PRBA/PRBB o expedientes ZZZ: esta prueba no corre para no tocarlos.');
  }
  contadorPrevio = sql(`SELECT ultimo FROM expedientes.numerador WHERE anio = ${Number(ANIO)}`);
  // Cámara falsa de Chromium para probar «Sacar foto» en la computadora (sin pedir permiso).
  const navegador = await chromium.launch({
    args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
  });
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
    // --- Mesa de Entradas arma las oficinas de prueba ---
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Expedientes' }).click();
    await mesa.waitForURL(`${WEB}/expedientes`);
    await mesa.getByRole('navigation', { name: 'Secciones de expedientes' }).getByRole('link', { name: 'Oficinas e integrantes' }).click();
    await mesa.waitForURL(`${WEB}/expedientes/oficinas`);
    await mesa.getByRole('cell', { name: 'Contaduría', exact: true }).waitFor();
    ok('Mesa de Entradas ve las oficinas cargadas de entrada');

    for (const [codigo, nombre] of [
      ['prba', COMPRAS],
      ['PRBB', CONTADURIA],
    ]) {
      await mesa.getByRole('button', { name: 'Agregar oficina' }).click();
      const d = mesa.getByRole('dialog', { name: 'Agregar oficina' });
      await d.getByLabel('Código').fill(codigo);
      await d.getByLabel('Nombre').fill(nombre);
      await confirmar(mesa, d, 'Agregar', 'Se agregó la oficina.');
      await mesa.getByRole('cell', { name: nombre, exact: true }).waitFor();
    }
    // Código y letra: la letra de una oficina nueva es su código.
    assert.equal(await mesa.getByRole('row', { name: new RegExp(COMPRAS) }).getByRole('cell', { name: 'PRBA', exact: true }).count(), 2);
    ok('crea dos oficinas de prueba (el código se guarda en mayúsculas y es también su letra)');

    for (const [oficina, nombre, email] of [
      [COMPRAS, 'Compras De Prueba', 'Compras.Prueba@rivadavia.test'],
      [CONTADURIA, 'Contadora De Prueba', 'contador.prueba@rivadavia.test'],
    ]) {
      await mesa.getByRole('button', { name: 'Agregar persona' }).click();
      const d = mesa.getByRole('dialog', { name: 'Agregar persona a una oficina' });
      await d.getByLabel('Oficina').selectOption({ label: oficina });
      await d.getByLabel('Nombre y apellido').fill(nombre);
      await d.getByLabel('Correo con el que ingresa').fill(email);
      await confirmar(mesa, d, 'Agregar', 'Se agregó a la persona a la oficina.');
    }
    await mesa.getByText('compras.prueba@rivadavia.test').waitFor();
    ok('suma una persona a cada oficina, por su correo');
    await mesa.screenshot({ path: path.join(CAPTURAS, 'expedientes-oficinas.png'), fullPage: true });

    // --- Mesa de Entradas registra la carátula ---
    await mesa.getByRole('link', { name: 'Mi bandeja' }).click();
    await mesa.waitForURL(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    let d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99901');
    await d.getByLabel('Letra').fill('zzz');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Asunto').fill('Compra de insumos de prueba PRUEBA-E2E');
    await d.getByLabel('Fojas que ya tiene en papel').fill('2');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('status').filter({ hasText: `Se registró la carátula ${IDENT}. El expediente está en ${COMPRAS}.` }).waitFor();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const urlExpediente = mesa.url().split('?')[0];
    ok(`registra la carátula ${IDENT} con 2 fojas en papel; queda en Compras`);
    assert.equal(await mesa.getByRole('button', { name: 'Agregar actuación' }).count(), 0, 'Mesa no actúa por Compras');
    // En vez de quedar sin salida, la pantalla explica por qué no hay botones y dónde sumar integrantes.
    await mesa.getByRole('note').filter({ hasText: `Solo los integrantes de ${COMPRAS} pueden agregar actuaciones` }).waitFor();
    await mesa.getByRole('link', { name: `Sumar integrantes a ${COMPRAS} en Oficinas e integrantes` }).waitFor();

    // --- Visibilidad: otra oficina no lo ve; el administrador sí, sin actuar ---
    const conta = await nueva();
    await ingresar(conta, 'contador.prueba', 'Prueba-Contador-2026');
    await conta.goto(urlExpediente);
    assert.equal(
      await conta.getByRole('heading', { name: `Expediente ${IDENT}` }).count(),
      0,
      'Contaduría no ve un expediente que todavía no pasó por su oficina',
    );
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/expedientes/buscar`);
    await admin.getByLabel('Número o asunto').fill(IDENT);
    await admin.getByRole('button', { name: 'Buscar' }).click();
    await admin.getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) }).click();
    await admin.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    for (const boton of ['Agregar actuación', 'Agregar la nota inicial', 'Dar pase', 'Archivar', 'Recibir expediente']) {
      assert.equal(await admin.getByRole('button', { name: boton }).count(), 0, `el administrador no ve «${boton}»`);
    }
    ok('Contaduría no lo ve todavía; el administrador lo consulta sin poder actuar');

    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    assert.equal(
      await compras.getByRole('navigation', { name: 'Secciones de expedientes' }).count(),
      0,
      'todavía no abrió expedientes',
    );
    await abrirDesdeBandeja(compras, /En mi oficina/);
    assert.equal(await compras.getByRole('link', { name: 'Oficinas e integrantes' }).count(), 0, 'Compras no administra oficinas');
    // Recién caratulado: el botón dice qué actuación sigue y el texto sugerido aparece en gris.
    await compras.getByRole('button', { name: 'Agregar la nota inicial' }).click();
    d = compras.getByRole('dialog', { name: 'Agregar la nota inicial' });
    await d.getByText('Empieza en la foja 3.').waitFor();
    const texto = d.getByRole('textbox', { name: 'Texto', exact: true });
    // Es la nota inicial de una compra: el modelo de nota de pedido ya está puesto.
    await d.getByRole('status').filter({ hasText: 'Modelo sugerido: Compra o contratación: nota de pedido de la oficina' }).waitFor();
    // En blanco, vuelve el texto sugerido en gris, que no se escribe solo.
    await d.getByRole('button', { name: 'Empezar en blanco' }).click();
    await d.getByText('Texto sugerido (modelo de Configuración)').waitFor();
    assert.equal((await texto.innerText()).trim(), '', 'la sugerencia no se escribe sola');
    await texto.focus();
    await compras.keyboard.press('Tab');
    assert.match(await texto.innerText(), new RegExp(`^${COMPRAS} solicita: Compra de insumos de prueba`));
    assert.equal(await d.getByText('Texto sugerido (modelo de Configuración)').count(), 0, 'usada la sugerencia, ya no se muestra');
    await texto.fill('Nota de pedido de insumos de prueba (PRUEBA-E2E).');
    await d.getByLabel('Fojas que ocupa').fill('3');
    // Archivos y fotos: botones visibles; la foto abre la cámara en el celular.
    assert.equal(await d.locator('input[type=file][capture=environment]').count(), 1, 'hay botón de cámara');
    const [elegir] = await Promise.all([
      compras.waitForEvent('filechooser'),
      d.getByRole('button', { name: 'Subir archivos' }).click(),
    ]);
    await elegir.setFiles({ name: 'pedido-prueba.pdf', mimeType: 'application/pdf', buffer: PDF });
    await d.getByRole('list', { name: 'Archivos elegidos' }).getByText('pedido-prueba.pdf').waitFor();
    // En la computadora, «Sacar foto» abre la cámara web en una ventana y suma la foto a la lista.
    await compras.context().grantPermissions(['camera'], { origin: WEB });
    await d.getByRole('button', { name: 'Sacar foto' }).click();
    const camara = compras.getByRole('dialog', { name: 'Sacar foto' });
    await camara.getByRole('button', { name: 'Tomar la foto' }).click();
    await d.getByRole('list', { name: 'Archivos elegidos' }).getByText(/foto-.*\.jpg/).waitFor();
    assert.equal(await camara.count(), 0, 'la ventana de la cámara se cierra al sacar la foto');
    await confirmar(compras, d, 'Agregar', 'Se agregó la actuación al expediente.');
    await compras.getByText('fs. 3 a 5').waitFor();
    ok('Compras agrega el pedido: ocupa fs. 3 a 5 (sigue después de las 2 en papel)');

    const enlace = compras.getByRole('link', { name: /pedido-prueba\.pdf/ });
    const respuesta = await compras.request.get(new URL(await enlace.getAttribute('href'), WEB).toString());
    assert.equal(respuesta.status(), 200);
    assert.equal(respuesta.headers()['content-type'], 'application/pdf');
    assert.deepEqual(Buffer.from(await respuesta.body()), PDF);
    ok('el PDF adjunto se descarga igual al que se subió');

    // --- Pase equivocado, anulación y pase correcto ---
    await compras.getByRole('button', { name: 'Dar pase' }).click();
    d = compras.getByRole('dialog', { name: 'Dar pase a otra oficina' });
    await d.getByLabel('Pasar a').selectOption({ label: 'Auditoría Municipal' });
    await d.getByLabel('Providencia').fill('Pasen a Auditoría (pase equivocado, PRUEBA-E2E).');
    await confirmar(compras, d, 'Dar pase', 'Se dio el pase.');
    await compras.getByText('Falta que lo reciban.').waitFor();
    assert.equal(await compras.getByRole('button', { name: 'Agregar actuación' }).count(), 0, 'en pase nadie actúa');
    ok('da un pase (fs. 6) y el expediente queda en pase');

    await compras.getByRole('button', { name: 'Anular pase' }).click();
    d = compras.getByRole('dialog', { name: 'Anular el pase pendiente' });
    await d.getByLabel('Motivo').fill('Se eligió mal la oficina (PRUEBA-E2E).');
    await confirmar(compras, d, 'Anular pase', 'Se anuló el pase');
    await compras.getByText(/Pase anulado por .*Se eligió mal la oficina/).waitFor();
    ok('anula el pase con motivo; la providencia queda con su foja');

    await compras.getByRole('button', { name: 'Dar pase' }).click();
    d = compras.getByRole('dialog', { name: 'Dar pase a otra oficina' });
    await d.getByText('empieza en la foja 7').waitFor();
    await d.getByLabel('Pasar a').selectOption({ label: CONTADURIA });
    await d.getByLabel('Providencia').fill('Pasen a Contaduría para su imputación (PRUEBA-E2E).');
    await confirmar(compras, d, 'Dar pase', 'Se dio el pase.');
    await compras.goto(`${WEB}/expedientes`);
    await compras
      .getByRole('region', { name: /Enviados, sin recibir/ })
      .getByRole('link', { name: new RegExp(IDENT) })
      .waitFor();
    ok('da el pase correcto a Contaduría (fs. 7) y lo ve en «Enviados, sin recibir»');

    // --- Contaduría recibe y archiva ---
    await abrirDesdeBandeja(conta, /Para recibir/);
    assert.equal(await conta.getByRole('button', { name: 'Agregar actuación' }).count(), 0, 'sin recibir no actúa');
    await conta.getByRole('button', { name: 'Recibir expediente' }).click();
    d = conta.getByRole('dialog', { name: `Recibir el expediente ${IDENT}` });
    await confirmar(conta, d, 'Confirmar recepción', 'Recibiste el expediente');
    await conta.getByText(/Recibido por .* el /).waitFor();
    await conta.getByRole('button', { name: 'Agregar actuación' }).waitFor();
    ok('Contaduría recibe el expediente y desde ahí puede actuar');

    await conta.getByRole('button', { name: 'Archivar' }).click();
    d = conta.getByRole('dialog', { name: `Archivar el expediente ${IDENT}` });
    await d.getByLabel('Motivo').fill('Trámite de prueba terminado (PRUEBA-E2E).');
    await confirmar(conta, d, 'Archivar', 'El expediente quedó archivado.');
    await conta.getByText('Archivado en').waitFor();
    assert.equal(await conta.getByRole('button', { name: 'Desarchivar' }).count(), 0, 'Contaduría no desarchiva');
    ok('Contaduría lo archiva con motivo; no puede desarchivar');

    // --- Mesa de Entradas busca y desarchiva ---
    await mesa.goto(`${WEB}/expedientes/buscar`);
    await mesa.getByLabel('Número o asunto').fill('99901-zzz');
    await mesa.getByRole('button', { name: 'Buscar' }).click();
    await mesa.getByRole('link', { name: new RegExp(`Expediente ${IDENT}`) }).click();
    await mesa.waitForURL(urlExpediente);
    await mesa.getByRole('button', { name: 'Desarchivar' }).click();
    d = mesa.getByRole('dialog', { name: `Desarchivar el expediente ${IDENT}` });
    await d.getByLabel('Motivo').fill('Se pide volver a revisarlo (PRUEBA-E2E).');
    await confirmar(mesa, d, 'Desarchivar', 'El expediente se desarchivó');
    await mesa.getByText('Está en').waitFor();
    ok('Mesa de Entradas lo encuentra por número y lo desarchiva');
    await mesa.screenshot({ path: path.join(CAPTURAS, 'expedientes-detalle.png'), fullPage: true });

    const resumen = sql(
      "SELECT ultimo_folio || '/' || cantidad_actuaciones || '/' || estado || '/' || oficina_actual " +
        "FROM expedientes.expediente WHERE letra = 'ZZZ'",
    );
    assert.equal(resumen, '7/5/en_oficina/PRBB');
    ok('en la base: 7 fojas, 5 actuaciones, en Contaduría de prueba');

    // --- Sin oficina y celular ---
    const u = await nueva();
    await ingresar(u, 'usuario.prueba', 'Prueba-Usuario-2026');
    await u.goto(`${WEB}/expedientes`);
    await u.getByText('Todavía no integrás ninguna oficina de expedientes.').waitFor();
    const directo = await u.request.get(urlExpediente);
    assert.ok(!(await directo.text()).includes(IDENT), 'quien no integra oficinas no ve el expediente');
    ok('un usuario sin oficina no participa ni ve el expediente por su dirección');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, 'contador.prueba', 'Prueba-Contador-2026');
    await m.goto(urlExpediente);
    await m.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'expedientes-celular.png'), fullPage: true });
    ok('vista en celular sin desbordes');

    // --- Carátula nueva: el sistema da el número del año ---
    const proximo = Number(
      sql(`SELECT COALESCE((SELECT ultimo FROM expedientes.numerador WHERE anio = ${Number(ANIO)}), 0) + 1`),
    );
    await mesa.goto(`${WEB}/expedientes/oficinas`);
    await mesa.getByRole('region', { name: `Numeración de expedientes ${ANIO}` }).getByText(`n.º ${proximo}`).waitFor();
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    d = mesa.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByText(`Automático (próximo: n.º ${proximo}/${ANIO})`).waitFor();
    assert.equal(await d.getByLabel('Fecha de la carátula').count(), 0, 'la fecha es la de hoy');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    // La oficina nueva tomó su código como letra.
    assert.equal(await d.locator('#c-letra-auto').textContent(), 'PRBA');
    await d.getByLabel('Asunto').fill('Carátula nueva con número automático PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    const auto = `${proximo}-PRBA-${ANIO}`;
    await mesa.getByRole('heading', { name: `Expediente ${auto}` }).waitFor();
    await mesa.getByRole('status').filter({ hasText: `Se registró la carátula ${auto}.` }).waitFor();
    ok(`una carátula nueva recibe el número automático ${auto}, con el código de la oficina como letra`);

    // --- Letra de la oficina y registro desde el celular, dictando el asunto ---
    await mesa.goto(`${WEB}/expedientes/oficinas`);
    await mesa.getByRole('button', { name: `Editar ${CONTADURIA}` }).click();
    d = mesa.getByRole('dialog', { name: 'Editar oficina PRBB' });
    await d.getByLabel('Letra del expediente').fill('zzz');
    await confirmar(mesa, d, 'Guardar', 'Se guardó la oficina.');
    await mesa.getByRole('row', { name: new RegExp(CONTADURIA) }).getByRole('cell', { name: 'ZZZ', exact: true }).waitFor();
    ok('Mesa de Entradas carga la letra de una oficina');

    // Reconocimiento de voz simulado: el navegador de prueba no tiene micrófono. Como el real, corta
    // en cada pausa: dos frases (la primera con un resultado provisorio antes del final) y después
    // silencio hasta que se toca «Terminar de dictar».
    const celular = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await celular.addInitScript(() => {
      window.__idiomasDictado = [];
      const frases = [
        ['carátula dictada', 'carátula dictada desde el celular'],
        ['PRUEBA-E2E', 'PRUEBA-E2E'],
      ];
      class VozDePrueba {
        start() {
          window.__idiomasDictado.push(this.lang);
          const frase = frases.shift();
          if (!frase) return; // silencio: sigue escuchando
          const resultado = (texto, isFinal) => ({
            resultIndex: 0,
            results: [Object.assign([{ transcript: texto }], { isFinal })],
          });
          setTimeout(() => this.onresult?.(resultado(frase[0], false)), 50);
          setTimeout(() => {
            this.onresult?.(resultado(frase[1], true));
            this.onend?.(); // pausa: el navegador corta
          }, 150);
        }
        stop() {
          this.onend?.();
        }
        abort() {}
      }
      window.SpeechRecognition = VozDePrueba;
      window.webkitSpeechRecognition = VozDePrueba;
    });
    await ingresar(celular, 'mesa.prueba', 'Prueba-Mesa-2026');
    await celular.goto(`${WEB}/expedientes`);
    await celular.getByRole('button', { name: 'Registrar carátula' }).click();
    d = celular.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.waitFor();
    const pantalla = celular.viewportSize();
    const caja = await d.boundingBox();
    assert.ok(caja && caja.x >= 0 && caja.width <= pantalla.width + 1, 'la ventana entra a lo ancho del celular');
    const desborde = await d.evaluate((el) => el.scrollWidth - el.clientWidth);
    assert.ok(desborde <= 1, `nada se corta a lo ancho (sobra ${desborde}px)`);
    const registrar = d.getByRole('button', { name: 'Registrar', exact: true });
    const boton = await registrar.boundingBox();
    assert.ok(boton && boton.y >= 0 && boton.y + boton.height <= pantalla.height, 'el botón Registrar está a la vista');
    assert.ok(boton.height >= 40, `el botón Registrar es cómodo para el dedo (${boton.height}px)`);
    await d.getByLabel('Oficina iniciadora').selectOption({ label: CONTADURIA });
    assert.equal(await d.locator('#c-letra-auto').textContent(), 'ZZZ');
    assert.equal(await d.getByLabel('Letra').count(), 0, 'la letra no se escribe: sale de la oficina');
    await celular.screenshot({ path: path.join(CAPTURAS, 'expedientes-caratula-celular.png') });
    ok('en el celular la ventana ocupa la pantalla, sin cortes, y la letra sale de la oficina');

    await d.getByRole('button', { name: 'Dictar el asunto' }).click();
    await celular.waitForFunction(
      () => document.querySelector('#c-asunto')?.value === 'Carátula dictada desde el celular PRUEBA-E2E',
    );
    // Las pausas no cortan el dictado: después de la segunda frase vuelve a escuchar (tercer
    // arranque) y sigue así hasta que la persona lo termina.
    await celular.waitForFunction(() => window.__idiomasDictado.length === 3);
    await d.getByRole('button', { name: 'Terminar de dictar' }).waitFor();
    await d.getByRole('button', { name: 'Terminar de dictar' }).click();
    await d.getByRole('button', { name: 'Dictar el asunto' }).waitFor();
    assert.deepEqual(await celular.evaluate(() => window.__idiomasDictado), ['es-AR', 'es-AR', 'es-AR']);
    ok('el asunto se dicta con pausas (en castellano de Argentina), sin cortarse, y queda escrito en el campo');
    await registrar.click();
    const dictado = `${proximo + 1}-ZZZ-${ANIO}`;
    await celular.getByRole('heading', { name: `Expediente ${dictado}` }).waitFor();
    await celular.getByText('Carátula dictada desde el celular PRUEBA-E2E').first().waitFor();
    ok(`desde el celular se registra ${dictado} con la letra de la oficina y el asunto dictado`);

    // Navegador sin reconocimiento de voz (por ejemplo, Firefox): no aparece un botón que no anda.
    const sinVoz = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await sinVoz.addInitScript(() => {
      delete window.SpeechRecognition;
      delete window.webkitSpeechRecognition;
    });
    await ingresar(sinVoz, 'mesa.prueba', 'Prueba-Mesa-2026');
    await sinVoz.goto(`${WEB}/expedientes`);
    await sinVoz.getByRole('button', { name: 'Registrar carátula' }).click();
    d = sinVoz.getByRole('dialog', { name: 'Registrar carátula de expediente' });
    await d.getByLabel('Asunto').waitFor();
    assert.equal(await d.getByRole('button', { name: /Dictar/ }).count(), 0);
    ok('si el navegador no puede dictar, no se muestra el botón');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('sin errores en la consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos verificados. Se borraron las oficinas y el expediente de prueba.`);
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano las oficinas PRBA/PRBB y los expedientes ZZZ.');
  }
  process.exit(1);
});
