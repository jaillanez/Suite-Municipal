/* Prueba de punta a punta del editor de notas con formato y de las descargas de cada nota.
 *
 * Requiere los servicios de desarrollo (API :8000 con un servicio de IA FALSO local, frontend :3000,
 * Keycloak con mesa.prueba y compras.prueba). Nunca usa el servicio de IA real.
 *
 *   E2E_DB_URL=postgresql://municipal_migrator:...@localhost:5433/municipal node apps/web/e2e/notas.cjs
 *
 * Con datos ficticios (oficina PRBA, expediente 99904-ZZZ-2026): Compras escribe una nota con
 * título centrado en negrita, párrafo justificado con sangría y una lista; pide un borrador a la IA
 * falsa y lo deshace (vuelve el formato); la guarda; la ve con formato en el expediente; la baja en
 * PDF y en Word y la abre para imprimir. Al terminar borra todo y deja el asistente como estaba.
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
if (!DB_URL) throw new Error('Falta E2E_DB_URL (base local de desarrollo).');

const IDENT = '99904-ZZZ-2026';
const COMPRAS = 'PRUEBA-E2E Compras';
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

let configPrevia = null;

function limpiar() {
  if (configPrevia) {
    const [activo, oficinas] = configPrevia.split('|');
    sql(`UPDATE asistente.configuracion SET activo = ${activo === 't'}, oficinas = '${oficinas}' WHERE id = 1`);
  }
  const sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'";
  sql(`DELETE FROM asistente.sugerencia WHERE expediente_id IN (${sub})`);
  for (const tabla of ['pase', 'adjunto', 'actuacion']) {
    sql(`DELETE FROM expedientes.${tabla} WHERE expediente_id IN (${sub})`);
  }
  sql("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'");
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo = 'PRBA'");
  sql("DELETE FROM expedientes.oficina WHERE codigo = 'PRBA'");
  sql("DELETE FROM asistente.modelo_texto WHERE titulo LIKE 'PRUEBA-E2E%'");
  sql("DELETE FROM expedientes.membrete_logo WHERE clave = 'decretos'");
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

async function main() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo = 'PRBA') + " +
      "(SELECT count(*) FROM expedientes.expediente WHERE letra = 'ZZZ') + " +
      "(SELECT count(*) FROM expedientes.membrete_logo WHERE clave = 'decretos')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene la oficina PRBA, expedientes ZZZ o logos del membrete: la prueba no corre.');
  }
  configPrevia = sql("SELECT activo || '|' || oficinas::text FROM asistente.configuracion WHERE id = 1");
  const ahora = "now(), 'prueba e2e'";
  sql(
    `INSERT INTO expedientes.oficina (codigo, nombre, letra, activa, actualizado_en, actualizado_por) VALUES ('PRBA', '${COMPRAS}', 'PRBA', true, ${ahora})`,
  );
  sql(
    `INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ` +
      `('${crypto.randomUUID()}', 'PRBA', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, ${ahora})`,
  );
  sql("UPDATE asistente.configuracion SET activo = true, oficinas = '{}' WHERE id = 1");

  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async () => {
    const ctx = await navegador.newContext({
      locale: 'es-AR',
      acceptDownloads: true,
    });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    const mesa = await nueva();
    await ingresar(mesa, 'mesa.prueba', 'Prueba-Mesa-2026');
    await mesa.goto(`${WEB}/expedientes`);
    await mesa.getByRole('button', { name: 'Registrar carátula' }).click();
    let d = mesa.getByRole('dialog', {
      name: 'Registrar carátula de expediente',
    });
    await d.getByLabel('Es un expediente anterior que ya tiene número').check();
    await d.getByLabel('Número', { exact: true }).fill('99904');
    await d.getByLabel('Letra').fill('zzz');
    await d.getByLabel('Año').fill('2026');
    await d.getByLabel('Fecha de la carátula').fill('2026-12-01');
    await d.getByLabel('Oficina iniciadora').selectOption({ label: COMPRAS });
    await d.getByLabel('Asunto').fill('Compra de resmas PRUEBA-E2E');
    await d.getByRole('button', { name: 'Registrar', exact: true }).click();
    await mesa.getByRole('heading', { name: `Expediente ${IDENT}` }).waitFor();
    const url = mesa.url().split('?')[0];
    ok(`registra ${IDENT}`);

    // --- Compras escribe la nota con formato ---
    const compras = await nueva();
    await ingresar(compras, 'compras.prueba', 'Prueba-Compras-2026');
    await compras.goto(url);
    await compras.getByRole('button', { name: 'Agregar la nota inicial' }).click();
    d = compras.getByRole('dialog', { name: 'Agregar la nota inicial' });
    const texto = d.getByRole('textbox', { name: 'Texto', exact: true });
    // Al abrir, el modelo que corresponde ya está puesto: es la nota inicial de una compra.
    const aviso = d.getByRole('status').filter({ hasText: 'Modelo sugerido' });
    await aviso.waitFor();
    assert.match(await aviso.innerText(), /Compra o contratación: nota de pedido de la oficina/);
    assert.match(await aviso.innerText(), /es la nota de inicio/);
    assert.match(await texto.innerText(), /solicitar la compra de \[qué se compra o contrata\]/, 'el modelo ya está escrito');
    await d.screenshot({ path: path.join(CAPTURAS, 'notas-modelo-sugerido.png') });
    await d.getByRole('button', { name: 'Empezar en blanco' }).click();
    assert.equal((await texto.innerText()).trim(), '', 'empieza en blanco');
    ok('al abrir la nota inicial ya está puesto el modelo que corresponde (nota de pedido de compra)');

    // Buscar otro con errores de ortografía.
    const buscador = d.getByRole('combobox', { name: 'Buscar un modelo de nota' });
    await buscador.fill('exsimision decretto');
    const opcion = d.getByRole('option', { name: 'Eximición de tasas: decreto que la otorga' });
    await opcion.waitFor();
    await d.screenshot({ path: path.join(CAPTURAS, 'notas-buscar-modelo.png') });
    assert.equal(
      await d.getByRole('option').first().innerText(),
      'Eximición de tasas: decreto que la otorga',
      'el más parecido va primero',
    );
    await buscador.click();
    await opcion.waitFor();
    await buscador.press('Enter');
    await d.getByRole('status').filter({ hasText: 'Modelo: Eximición de tasas: decreto que la otorga' }).waitFor();
    assert.equal(await texto.locator('p[style*="center"] strong', { hasText: 'DECRETA' }).count(), 1);
    assert.match(
      await texto.innerText(),
      /VISTO: El Expediente N° 99904-ZZZ-2026; y/,
      'completa el número de expediente',
    );
    assert.match(await texto.innerText(), /\[apellido y nombre\]/, 'lo que no sabe queda entre corchetes');
    await d.getByRole('button', { name: 'Volver a lo que había' }).click();
    assert.equal((await texto.innerText()).trim(), '', 'vuelve a lo que había (vacío)');
    ok('busca «exsimision decretto» y encuentra el decreto de eximición; «Volver a lo que había» lo saca');

    const boton = (nombre) =>
      d.getByRole('toolbar', { name: 'Formato de texto' }).getByRole('button', { name: nombre, exact: true });
    await texto.click();
    await boton('Centrar').click();
    await boton('Negrita').click();
    assert.equal(await boton('Negrita').getAttribute('aria-pressed'), 'true', 'el botón Negrita queda marcado');
    await compras.keyboard.type('NOTA DE PEDIDO');
    await boton('Negrita').click();
    await compras.keyboard.press('Enter');
    await boton('Justificar').click();
    await boton('Sangría de primera línea').click();
    await compras.keyboard.type('Por la presente se solicita la compra de los siguientes insumos:');
    await compras.keyboard.press('Enter');
    await boton('Lista con viñetas').click();
    await compras.keyboard.type('Resmas A4');
    await compras.keyboard.press('Enter');
    await compras.keyboard.type('Tóner');
    await compras.keyboard.press('Enter');
    await compras.keyboard.press('Enter'); // sale de la lista
    await compras.keyboard.type('Saludo atentamente.');
    assert.equal(await texto.locator('p[style*="center"] strong').innerText(), 'NOTA DE PEDIDO');
    assert.match(
      await texto.locator('p[data-sangria]').first().innerText(),
      /^Por la presente/,
      'el párrafo tiene sangría',
    );
    assert.equal(await texto.locator('ul li').count(), 2);
    await d.getByText(/\d+ de 20\.000 caracteres/).waitFor();
    ok('escribe título centrado en negrita, párrafo justificado con sangría y una lista con viñetas');

    // --- Borrador de la IA (falsa) y Deshacer: vuelve el formato ---
    await d.getByRole('button', { name: 'Redactar' }).click();
    await d.getByText('El borrador está en el campo de arriba.').waitFor();
    assert.match(await texto.innerText(), /^PRUEBA-/, 'el borrador reemplaza el texto');
    await d.getByRole('button', { name: 'Deshacer', exact: true }).last().click(); // el de la IA (el primero es el de la barra)
    assert.equal(await texto.locator('strong').first().innerText(), 'NOTA DE PEDIDO', 'Deshacer devuelve el formato');
    assert.equal(await texto.locator('ul li').count(), 2);
    ok('pide un borrador a la IA y con Deshacer vuelve la nota con su formato');

    await compras.screenshot({
      path: path.join(CAPTURAS, 'notas-editor.png'),
      fullPage: true,
    });
    await d.getByRole('button', { name: 'Agregar', exact: true }).click();
    await compras.getByRole('status').filter({ hasText: 'Se agregó la actuación al expediente.' }).waitFor();
    const nota = compras
      .getByRole('region', { name: /Actuaciones/ })
      .or(compras.locator('section[aria-labelledby="t-actuaciones"]'))
      .first();
    await nota.locator('strong', { hasText: 'NOTA DE PEDIDO' }).waitFor();
    await nota.locator('.texto-nota li', { hasText: 'Tóner' }).waitFor();
    ok('la guarda y en el expediente se ve con su formato');

    const fila = sql(
      "SELECT a.formato || '|' || a.texto FROM expedientes.actuacion a JOIN expedientes.expediente e " +
        "ON e.id = a.expediente_id WHERE e.letra = 'ZZZ'",
    );
    assert.match(fila, /<strong>NOTA DE PEDIDO<\/strong>/);
    assert.match(fila, /text-align: center/);
    assert.match(fila, /data-sangria="1"/);
    assert.match(fila, /\|NOTA DE PEDIDO\n\nPor la presente/, 'el texto plano también queda guardado');
    ok('en la base queda el formato (limpio) y el texto plano');

    // --- Descargas ---
    const bajar = async (nombre) => {
      const [descarga] = await Promise.all([
        compras.waitForEvent('download'),
        compras.getByRole('link', { name: nombre }).click(),
      ]);
      return {
        nombre: descarga.suggestedFilename(),
        bytes: fs.readFileSync(await descarga.path()),
      };
    };
    const pdf = await bajar('PDF de la actuación 1');
    assert.match(pdf.nombre, /actuacion-1\.pdf$/);
    assert.equal(pdf.bytes.subarray(0, 5).toString(), '%PDF-');
    const word = await bajar('Word de la actuación 1 (copia para editar)');
    assert.match(word.nombre, /actuacion-1\.docx$/);
    assert.equal(word.bytes.subarray(0, 2).toString(), 'PK', 'el Word es un .docx (zip)');
    fs.writeFileSync(path.join(CAPTURAS, 'nota.pdf'), pdf.bytes);
    fs.writeFileSync(path.join(CAPTURAS, 'nota.docx'), word.bytes);
    ok('baja la nota en PDF y en Word');

    const [ventana] = await Promise.all([
      compras.context().waitForEvent('page'),
      compras.getByRole('link', { name: 'Imprimir la actuación 1' }).click(),
    ]);
    const enlace = await compras.getByRole('link', { name: 'Imprimir la actuación 1' }).getAttribute('href');
    const respuesta = await compras.context().request.get(`${WEB}${enlace}`);
    assert.equal(respuesta.status(), 200);
    assert.match(respuesta.headers()['content-disposition'] ?? '', /^inline/);
    await ventana.close();
    ok('Imprimir abre la nota en PDF en otra pestaña, lista para imprimir');

    const descargas = sql(
      "SELECT count(*) FROM auditoria.evento WHERE accion = 'expediente.nota_descargada' AND ocurrido_en > now() - interval '5 minutes'",
    );
    assert.ok(Number(descargas) >= 3, 'cada descarga queda registrada');
    ok('cada descarga queda registrada en la auditoría');

    // --- Otra persona sin acceso no la baja ---
    const ajena = await (
      await navegador.newContext()
    ).request.get(`${url}/actuaciones/${crypto.randomUUID()}/nota/pdf`, {
      maxRedirects: 0,
    });
    assert.notEqual(ajena.status(), 200, 'sin sesión no se baja nada');
    ok('sin sesión no se puede bajar la nota');

    // --- Configuración: logos del membrete y biblioteca de modelos ---
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/configuracion`);
    const membrete = admin.getByRole('region', {
      name: 'Membrete de las notas',
    });
    await membrete
      .getByLabel(/Imagen para escudo de los decretos/)
      .setInputFiles(path.join(__dirname, 'datos', 'logo-prueba.png'));
    await membrete
      .getByRole('listitem')
      .filter({ hasText: 'Escudo de los decretos' })
      .getByRole('button', { name: 'Subir' })
      .click();
    await membrete.getByRole('status').filter({ hasText: 'Se guardó el logo.' }).waitFor();
    await membrete.getByRole('img', { name: 'Escudo de los decretos' }).waitFor();
    await admin.waitForFunction(
      () => {
        const i = document.querySelector('img[alt="Escudo de los decretos"]');
        return i && i.complete && i.naturalWidth > 0;
      },
      null,
      { timeout: 30000 },
    );
    ok('el administrador sube el escudo de los decretos y lo ve en Configuración');

    const biblioteca = admin.getByRole('region', { name: 'Modelos de nota' });
    assert.ok((await biblioteca.getByRole('listitem').count()) >= 24, 'trae los modelos de los expedientes reales');
    await biblioteca.getByRole('button', { name: 'Agregar un modelo' }).click();
    const dm = admin.getByRole('dialog', { name: 'Agregar un modelo de nota' });
    await dm.getByLabel('Nombre del modelo').fill('PRUEBA-E2E Modelo nuevo');
    await dm.getByRole('textbox', { name: 'Texto del modelo' }).click();
    await dm.getByRole('button', { name: 'Negrita', exact: true }).click();
    await admin.keyboard.type('PRUEBA {expediente}');
    await dm.getByLabel('Es la nota que inicia el expediente').check();
    await dm.getByLabel('Oficina que lo escribe').selectOption({ label: 'Asesoría Letrada' });
    await dm.getByLabel('Palabras del asunto (separadas por coma)').fill('PRUEBA, resmas');
    await dm.getByRole('button', { name: 'Guardar' }).click();
    await biblioteca.getByRole('listitem').filter({ hasText: 'PRUEBA-E2E Modelo nuevo' }).waitFor();
    assert.equal(
      sql("SELECT inicio || '|' || oficina_codigo || '|' || palabras FROM asistente.modelo_texto WHERE titulo = 'PRUEBA-E2E Modelo nuevo'"),
      'true|LEG|PRUEBA, resmas',
      'guarda cuándo se sugiere',
    );
    await biblioteca
      .getByRole('listitem')
      .filter({ hasText: 'PRUEBA-E2E Modelo nuevo' })
      .getByText('Se sugiere solo: nota de inicio · Asesoría Letrada · asunto con: PRUEBA, resmas')
      .waitFor();
    assert.match(
      sql("SELECT formato FROM asistente.modelo_texto WHERE titulo = 'PRUEBA-E2E Modelo nuevo'"),
      /<strong>PRUEBA \{expediente\}<\/strong>/,
    );
    await biblioteca
      .getByRole('button', {
        name: 'Borrar el modelo «PRUEBA-E2E Modelo nuevo»',
      })
      .click();
    const db = admin.getByRole('dialog', { name: 'Borrar el modelo' });
    await db.getByRole('button', { name: 'Borrar', exact: true }).click();
    await biblioteca
      .getByRole('listitem')
      .filter({ hasText: 'PRUEBA-E2E Modelo nuevo' })
      .waitFor({ state: 'detached' });
    ok('el administrador agrega un modelo con formato y cuándo se sugiere, y lo borra');

    const errores = erroresConsola.filter((e) => !/caret-color/.test(e));
    assert.deepEqual(errores, [], 'sin errores en consola');
    ok('sin errores en consola');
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
