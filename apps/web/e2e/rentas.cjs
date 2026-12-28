/* Prueba de punta a punta de Rentas (valores de la OTA y calculadora), en un navegador real.
 *
 * Mismos requisitos y cuidados que contratacion.cjs (servicios locales, datos ficticios PRUEBA-E2E,
 * que se borran al terminar; no corre si ya existen).
 *
 *   node apps/web/e2e/rentas.cjs
 *
 * Un administrador elige las oficinas; Rentas calcula un inmueble, un comercio y un arancel, y carga
 * un decreto ficticio que sube la UTM en 2090; la oficina de consulta mira pero no cambia nada.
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

let previa = null; // configuración de Rentas antes de la prueba

function limpiar() {
  if (!previa) return; // no se llegó a crear nada
  sql("DELETE FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%'");
  const [oficina, consulta, redondeo, baldio] = previa.split('|');
  sql(
    `UPDATE rentas.configuracion SET oficina_rentas = '${oficina}', oficinas_consulta = '${consulta}', ` +
      `redondeo = '${redondeo}', orden_baldio = '${baldio}'`,
  );
  sql("DELETE FROM expedientes.integrante WHERE oficina_codigo IN ('PRBA', 'PRBB')");
  sql("DELETE FROM expedientes.oficina WHERE codigo IN ('PRBA', 'PRBB')");
}

function preparar() {
  const previos = sql(
    "SELECT (SELECT count(*) FROM expedientes.oficina WHERE codigo IN ('PRBA','PRBB')) + " +
      "(SELECT count(*) FROM rentas.norma WHERE nombre LIKE 'PRUEBA-E2E%')",
  );
  if (previos !== '0') {
    throw new Error('La base ya tiene datos de prueba PRUEBA-E2E: esta prueba no corre para no tocarlos.');
  }
  previa = sql(
    "SELECT oficina_rentas || '|' || oficinas_consulta::text || '|' || redondeo || '|' || orden_baldio FROM rentas.configuracion",
  );
  sql(
    'INSERT INTO expedientes.oficina (codigo, nombre, activa, actualizado_en, actualizado_por) VALUES ' +
      "('PRBA', 'PRUEBA-E2E Rentas', true, now(), 'PRUEBA-E2E'), ('PRBB', 'PRUEBA-E2E Consulta', true, now(), 'PRUEBA-E2E')",
  );
  sql(
    'INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, actualizado_en, actualizado_por) VALUES ' +
      "(gen_random_uuid(), 'PRBA', 'contador.prueba@rivadavia.test', 'Contadora De Prueba', true, now(), 'PRUEBA-E2E'), " +
      "(gen_random_uuid(), 'PRBB', 'compras.prueba@rivadavia.test', 'Compras De Prueba', true, now(), 'PRUEBA-E2E')",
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

/** Abre una ventana por el botón y la devuelve (reintenta si la página todavía no respondía). */
async function abrir(pagina, boton, titulo) {
  const dialogo = pagina.getByRole('dialog', { name: titulo });
  const b = pagina.getByRole('button', { name: boton, exact: true });
  await b.click();
  try {
    await dialogo.waitFor({ timeout: 5000 });
  } catch {
    await b.click();
    await dialogo.waitFor();
  }
  return dialogo;
}

async function confirmar(pagina, dialogo, boton, aviso) {
  await dialogo.getByRole('button', { name: boton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

/** Calcula y espera el total. */
async function total(pagina, esperado) {
  await pagina.getByRole('button', { name: 'Calcular', exact: true }).click();
  await pagina.getByTestId('total').filter({ hasText: esperado }).waitFor();
}

const foto = (pagina, nombre) => pagina.screenshot({ path: path.join(CAPTURAS, `rentas-${nombre}.png`), fullPage: true });

async function main() {
  preparar();
  const navegador = await chromium.launch();
  const erroresConsola = [];
  const nueva = async (opciones = {}) => {
    const ctx = await navegador.newContext({ locale: 'es-AR', deviceScaleFactor: 2, ...opciones });
    const p = await ctx.newPage();
    p.on('console', (m) => {
      if (m.type() === 'error') erroresConsola.push(m.text().slice(0, 500));
    });
    return p;
  };
  try {
    // --- Sin oficina no se ve; el administrador elige las oficinas ---
    const rentas = await nueva();
    await ingresar(rentas, 'contador.prueba', 'Prueba-Contador-2026');
    await rentas.goto(`${WEB}/rentas`);
    await rentas.getByText('No tenés acceso a Rentas.').waitFor();
    const admin = await nueva();
    await ingresar(admin, 'admin.prueba', 'Prueba-Admin-2026');
    await admin.goto(`${WEB}/rentas/configuracion`);
    let d = await abrir(admin, 'Modificar configuración', 'Configuración de Rentas');
    await d.getByLabel('Oficina de Rentas').selectOption('PRBA');
    await d.locator('input[name=oficinas_consulta][value=PRBB]').check();
    await confirmar(admin, d, 'Guardar', 'Se guardó la configuración');
    ok('el administrador elige la oficina de Rentas y la de consulta; antes no se veía nada');

    // --- Calculadora ---
    await rentas.goto(`${WEB}/inicio`);
    await rentas.getByRole('link', { name: 'Rentas', exact: true }).first().click();
    await rentas.waitForURL(`${WEB}/rentas`);
    await rentas.getByLabel('Categoría del inmueble').selectOption('B');
    await total(rentas, '$ 10.400,00');
    assert.equal(await rentas.getByText(/orientativo/i).count(), 0, 'sin avisos sobre la norma');
    await rentas.getByLabel('Es propiedad horizontal (PH)').check();
    assert.equal(await rentas.getByTestId('total').count(), 0, 'al cambiar un dato se oculta el resultado anterior');
    await total(rentas, '$ 7.800,00');
    await rentas.getByLabel('Es propiedad horizontal (PH)').uncheck();
    await rentas.getByLabel('Categoría del inmueble').selectOption('C');
    await rentas.getByLabel(/Vecino Responsable/).check();
    await rentas.getByLabel(/Tarjeta RIVA\+/).check();
    await total(rentas, '$ 10.900,00');
    await rentas.getByLabel('Categoría del inmueble').selectOption('B');
    await rentas.getByLabel(/Paga por la página web/).check();
    await total(rentas, '$ 6.700,00');
    await rentas.getByText(/Pago por la página web: 10 %, quedan \$\s6\.771,60/).waitFor();
    await foto(rentas, 'calculadora-inmueble');
    await rentas.getByLabel('Paga por la página web del municipio/Antes del 10 de Abril').waitFor();
    await rentas.getByLabel('Es un baldío').check();
    await total(rentas, '$ 8.400,00');
    await foto(rentas, 'calculadora-baldio');
    ok('calcula la tasa de inmuebles: categoría B, B en PH, y cada bonificación sobre el resultado de la anterior');

    // Todas las categorías y formas de pago, contra la cuenta hecha aparte: total × 0,8 × 0,9 × 0,9…
    const enPesos = (n) => `$ ${n.toLocaleString('es-AR')},00`;
    for (const tipo of ['', 'Es propiedad horizontal (PH)', 'Es un baldío']) {
      if (await rentas.getByLabel('Es un baldío').isChecked()) await rentas.getByLabel('Es un baldío').uncheck();
      if (tipo) {
        await rentas.getByLabel('Es propiedad horizontal (PH)').uncheck();
        await rentas.getByLabel(tipo).check();
      }
      for (const [categoria, utm] of Object.entries({ B: 110, C: 160, D: 240, E: 320, F: 320 })) {
        await rentas.getByLabel('Categoría del inmueble').selectOption(categoria);
        for (const [pago, meses] of [['mensual', 1], ['semestral', 6], ['anual', 12]]) {
          await rentas.getByLabel('Forma de pago').selectOption(pago);
          const quita = tipo === 'Es un baldío' ? [90, 95, 95, 95] : [80, 90, 90, 90];
          let importe = BigInt(utm * 95 * meses) * (tipo.includes('PH') ? 75n : 100n);
          let divisor = 100n;
          for (const q of pago === 'mensual' ? quita.slice(0, 3) : quita) {
            importe *= BigInt(q);
            divisor *= 100n;
          }
          await total(rentas, enPesos(Number(importe / divisor / 100n) * 100));
          if (categoria === 'C' && pago === 'anual' && !tipo) await foto(rentas, 'calculadora-anual');
        }
      }
    }
    ok('las categorías B a F, comunes, PH y baldíos, por mes, semestre y año, descuentan una bonificación sobre la otra');

    await rentas.getByRole('button', { name: 'Comercio', exact: true }).click();
    await rentas.getByLabel('Régimen').selectOption('general');
    await rentas.getByLabel('Facturación mensual').fill('45.000.000');
    await rentas.getByLabel('Zona del comercio').selectOption('A');
    await total(rentas, '$ 85.500,00');
    await foto(rentas, 'calculadora-comercio');
    await rentas.getByLabel('Régimen').selectOption('monotributo');
    await rentas.getByLabel('Categoría de monotributo en ARCA').selectOption('A');
    await total(rentas, '$ 9.500,00');
    ok('calcula comercio: encuadra por facturación y zona, y monotributo');

    await rentas.getByRole('button', { name: 'Aranceles y otros derechos' }).click();
    await rentas.getByLabel('Rubro').selectOption('Publicidad y propaganda');
    await rentas.getByLabel('Arancel', { exact: true }).selectOption('publicidad:avisos');
    await rentas.getByLabel(/Metros cuadrados/).fill('2,3');
    await rentas.getByLabel(/Faces/).fill('2');
    await rentas.getByLabel(/Meses/).fill('1');
    await total(rentas, '$ 57.000,00');
    await rentas.getByText(/2,3 se cuenta como 3/).waitFor();
    await foto(rentas, 'calculadora-arancel');
    ok('calcula un arancel por metro cuadrado o fracción');

    await rentas.getByLabel('Rubro').selectOption('Construcción');
    const arancel = rentas.getByLabel('Arancel', { exact: true });
    assert.equal(await arancel.locator('option', { hasText: 'exentos' }).count(), 0, 'los m² exentos no son un arancel');
    await arancel.selectOption('obra:privada');
    await rentas.getByLabel(/Valor del m²/).fill('1.000.000');
    await rentas.getByLabel(/^Metros cuadrados/).fill('220');
    await rentas.getByLabel('¿Es la primera y única vivienda familiar?').selectOption('si');
    await total(rentas, '$ 1.400.000,00');
    await rentas.getByText(/220 m² menos 80 m² exentos, pagan 140 m²/).waitFor();
    await foto(rentas, 'calculadora-obra');
    await rentas.getByLabel(/^Metros ya construidos/).fill('50');
    await total(rentas, '$ 1.900.000,00');
    await rentas.getByLabel('¿Es la primera y única vivienda familiar?').selectOption('no');
    await total(rentas, '$ 2.200.000,00');
    ok('en una obra privada descuenta los 80 m² de la primera y única vivienda familiar');

    // --- Un decreto que sube la UTM ---
    await rentas.getByRole('link', { name: 'Valores de la OTA' }).click();
    d = await abrir(rentas, 'Agregar norma', 'Agregar norma');
    await d.getByLabel('Nombre').fill('PRUEBA-E2E Decreto');
    await d.getByLabel('Rige desde').fill('01/07/2090');
    await confirmar(rentas, d, 'Agregar', 'Se agregó la norma');
    await foto(rentas, 'normas');
    await rentas.getByRole('link', { name: 'Ver valores de PRUEBA-E2E Decreto' }).click();
    await rentas.getByText('Esta norma todavía no tiene valores').waitFor();
    await rentas.getByText('Cargar otro valor en esta norma').click();
    d = await abrir(rentas, 'Cargar Valor de la UTM', 'Valor de la UTM');
    await d.getByLabel('Valor').fill('0');
    await d.getByRole('button', { name: 'Guardar', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'mayor que cero' }).waitFor();
    await d.getByLabel('Valor').fill('110,50');
    await confirmar(rentas, d, 'Guardar', 'Se guardó el valor');
    await rentas.getByText('$ 110,50').waitFor();
    await rentas.getByRole('link', { name: 'Calculadora' }).click();
    for (const [fecha, importe] of [
      ['30/06/2090', '$ 10.400,00'],
      ['01/07/2090', '$ 12.100,00'],
    ]) {
      await rentas.getByLabel('Valores vigentes al').fill(fecha);
      await rentas.getByLabel('Categoría del inmueble').selectOption('B');
      await total(rentas, importe);
    }
    ok('un decreto cambia la UTM desde su fecha y no toca lo anterior');

    // --- Confirmar la norma la cierra ---
    await rentas.goto(`${WEB}/rentas/valores`);
    d = await abrir(rentas, 'Modificar PRUEBA-E2E Decreto', 'Modificar PRUEBA-E2E Decreto');
    await d.getByLabel(/^Confirmada/).check();
    await confirmar(rentas, d, 'Guardar', 'Se guardó la norma');
    await rentas.getByRole('link', { name: 'Ver valores de PRUEBA-E2E Decreto' }).click();
    await rentas.getByText(/Confirmada: para cambiar un valor/).waitFor();
    assert.equal(await rentas.getByRole('button', { name: /^Modificar/ }).count(), 0);
    ok('al confirmar una norma, sin pedir el número, no deja cambiar los valores');

    await rentas.goto(`${WEB}/rentas/valores`);
    await rentas.getByRole('link', { name: 'Ver valores de OTA 2027' }).click();
    await rentas.getByRole('heading', { name: 'Servicios sobre inmuebles' }).waitFor();
    await foto(rentas, 'valores');

    // --- La oficina de consulta, en el celular ---
    const consulta = await nueva({ ...devices['Pixel 7'] });
    await ingresar(consulta, 'compras.prueba', 'Prueba-Compras-2026');
    for (const ruta of ['/rentas/valores', '/rentas/configuracion', '/rentas']) {
      await consulta.goto(`${WEB}${ruta}`);
      await consulta.getByRole('navigation', { name: 'Secciones de Rentas' }).waitFor();
      assert.equal(await consulta.getByRole('button', { name: /^(Agregar|Modificar|Borrar|Quitar)/ }).count(), 0);
      const ancho = await consulta.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert.ok(ancho <= 0, `en el celular ${ruta} no se desplaza a lo ancho`);
    }
    await consulta.getByLabel('Categoría del inmueble').selectOption('D');
    await total(consulta, '$ 22.800,00');
    await foto(consulta, 'celular');
    ok('la oficina de consulta calcula desde el celular y no puede cambiar nada');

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
