/* Prueba de punta a punta de la preparación del presupuesto, en un navegador real.
 *
 * Requiere los servicios de desarrollo, la API en :8000 y el frontend en :3000, con el realm de
 * Keycloak que trae los usuarios hacienda.prueba y sector.prueba. Usa Playwright (ver
 * docs/desarrollo.md).
 *
 *   node apps/web/e2e/presupuesto.cjs
 *
 * Recorre el circuito completo con el ejercicio 2027 (base real 2026 de suite-tarjeta):
 * Hacienda abre el ejercicio y habilita al responsable de Servicios; el sector carga una necesidad
 * y la envía; Hacienda la devuelve; el sector la corrige y la reenvía; Hacienda la aprueba con una
 * partida; el sector ve la necesidad sumada en su proyección, carga un monto propio y envía;
 * Hacienda aprueba, revisa el consolidado, cierra (versión 1), mira la versión y reabre. También
 * prueba que un usuario sin sector no participa y la vista en celular.
 *
 * Solo corre si la base NO tiene ningún ejercicio (no toca datos de nadie). Al terminar borra el
 * ejercicio 2027 y el responsable de prueba. Para borrar usa psql: dentro del contenedor de la base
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

const ANIO = 2027;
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
  for (const tabla of ['cierre', 'proyeccion_linea', 'proyeccion_sector', 'necesidad', 'ejercicio']) {
    sql(`DELETE FROM presupuesto.${tabla} WHERE anio = ${ANIO}`);
  }
  sql("DELETE FROM presupuesto.responsable WHERE email = 'sector.prueba@rivadavia.test'");
}

async function ingresar(pagina, usuario, clave) {
  await pagina.goto(`${WEB}/auth/login`);
  await pagina.waitForURL(`${KEYCLOAK}/**`);
  await pagina.fill('#username', usuario);
  await pagina.fill('#password', clave);
  await pagina.click('#kc-login');
  await pagina.waitForURL(`${WEB}/inicio`);
}

/** Abre la ventana de un botón, completa y confirma. Espera el aviso de éxito. */
async function confirmar(pagina, dialogo, textoBoton, aviso) {
  await dialogo.getByRole('button', { name: textoBoton, exact: true }).click();
  await pagina.getByRole('status').filter({ hasText: aviso }).waitFor();
}

async function main() {
  const existentes = sql('SELECT count(*) FROM presupuesto.ejercicio');
  if (existentes !== '0') {
    throw new Error('La base ya tiene ejercicios de presupuesto: esta prueba no corre para no tocarlos.');
  }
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
    // --- Hacienda abre el ejercicio y habilita al responsable ---
    const h = await nueva();
    await ingresar(h, 'hacienda.prueba', 'Prueba-Hacienda-2026');
    await h.getByRole('navigation', { name: 'Menú principal' }).getByRole('link', { name: 'Presupuesto' }).click();
    await h.getByText('Todavía no hay un ejercicio abierto.').waitFor();
    await h.getByRole('navigation', { name: 'Secciones del presupuesto' }).getByRole('link', { name: 'Configuración' }).click();
    await h.waitForURL(`${WEB}/presupuesto/configuracion**`);
    await h.getByRole('button', { name: 'Abrir ejercicio' }).click();
    let d = h.getByRole('dialog', { name: 'Abrir un ejercicio' });
    await d.getByLabel('Año').fill(String(ANIO));
    await d.getByLabel('Pauta general (%)').fill('25');
    await confirmar(h, d, 'Abrir ejercicio', `Se abrió el ejercicio ${ANIO}.`);
    ok('Hacienda abre el ejercicio 2027 con 25 % de pauta');

    await h.getByRole('button', { name: 'Habilitar responsable' }).click();
    d = h.getByRole('dialog', { name: 'Habilitar un responsable de sector' });
    await d.getByLabel('Correo con el que ingresa').fill('Sector.Prueba@rivadavia.test');
    await d.getByLabel('Nombre y apellido').fill('Responsable De Sector');
    await d.getByLabel('Sector').selectOption({ label: 'Servicios' });
    await confirmar(h, d, 'Habilitar', 'ya puede cargar el presupuesto');
    await h.getByText('sector.prueba@rivadavia.test').waitFor();
    ok('Hacienda habilita al responsable de Servicios por su correo');
    await h.screenshot({ path: path.join(CAPTURAS, 'presupuesto-configuracion.png'), fullPage: true });

    // --- El sector carga y envía una necesidad ---
    const s = await nueva();
    await ingresar(s, 'sector.prueba', 'Prueba-Sector-2026');
    await s.goto(`${WEB}/presupuesto`);
    await s.getByRole('heading', { name: /Servicios/ }).waitFor();
    assert.equal(await s.getByRole('link', { name: 'Consolidado y cierre' }).count(), 0, 'el sector no ve el consolidado');
    await s.getByRole('link', { name: 'Cargar necesidades' }).click();
    await s.waitForURL(`${WEB}/presupuesto/necesidades**`);
    await s.getByRole('button', { name: 'Nueva necesidad' }).click();
    d = s.getByRole('dialog', { name: `Nueva necesidad para ${ANIO}` });
    await d.getByLabel('Tipo de necesidad').selectOption('Bien de consumo');
    await d.getByLabel('Rubro').selectOption('Combustibles');
    await d.getByLabel('Prioridad').selectOption('alta');
    await d.getByLabel('Descripción').fill('Gasoil para camiones recolectores (PRUEBA-E2E)');
    await d.getByLabel('Cantidad por vez').fill('200');
    await d.getByLabel('Unidad de medida').selectOption('Litro');
    await d.getByLabel('Frecuencia').selectOption('Mensual');
    await d.getByLabel('Costo unitario ($)').fill('1.500');
    await d.getByText('Costo anual calculado: $ 3.600.000,00').waitFor();
    ok('el formulario calcula 200 litros × 12 meses × $ 1.500 = $ 3.600.000');
    // Sin fundamentación se guarda pero no se envía.
    await confirmar(s, d, 'Guardar borrador', 'Se guardó la necesidad como borrador');
    await s.getByRole('button', { name: /^Enviar a Hacienda/ }).click();
    d = s.getByRole('dialog', { name: 'Enviar la necesidad a Hacienda' });
    await d.getByRole('button', { name: 'Enviar a Hacienda', exact: true }).click();
    await d.getByRole('alert').filter({ hasText: 'Completá la fundamentación' }).waitFor();
    await d.getByRole('button', { name: 'Cancelar' }).click();
    ok('no se puede enviar sin fundamentación');
    await s.getByRole('button', { name: /^Modificar la necesidad/ }).click();
    d = s.getByRole('dialog', { name: 'Corregir necesidad' });
    await d.getByLabel('Fundamentación').fill('Recolección de residuos domiciliarios');
    await confirmar(s, d, 'Guardar borrador', 'Se guardaron los cambios');
    await s.getByRole('button', { name: /^Enviar a Hacienda/ }).click();
    d = s.getByRole('dialog', { name: 'Enviar la necesidad a Hacienda' });
    await confirmar(s, d, 'Enviar a Hacienda', 'Se envió la necesidad a Hacienda.');
    await s.getByText('Enviada a Hacienda', { exact: true }).waitFor();
    assert.equal(await s.getByRole('button', { name: /^Modificar la necesidad/ }).count(), 0);
    ok('el sector guarda y envía la necesidad; enviada ya no se modifica');

    // --- Hacienda la devuelve; el sector corrige y reenvía ---
    await h.goto(`${WEB}/presupuesto`);
    await h.getByRole('link', { name: 'Revisar necesidades de Servicios' }).click();
    await h.getByRole('button', { name: /^Devolver/ }).click();
    d = h.getByRole('dialog', { name: 'Devolver la necesidad al sector' });
    await d.getByRole('button', { name: 'Devolver', exact: true }).click();
    assert.ok(await d.getByLabel('Qué tiene que corregir el sector').evaluate((e) => !e.validity.valid));
    await d.getByLabel('Qué tiene que corregir el sector').fill('Indicá la fuente del precio');
    await confirmar(h, d, 'Devolver', 'Se devolvió la necesidad al sector.');
    ok('Hacienda devuelve la necesidad con un motivo obligatorio');

    await s.reload();
    await s.getByText('Hacienda: Indicá la fuente del precio').waitFor();
    await s.getByRole('button', { name: /^Modificar la necesidad/ }).click();
    d = s.getByRole('dialog', { name: 'Corregir necesidad' });
    await d.getByText('Hacienda pide: Indicá la fuente del precio').waitFor();
    await d.getByLabel('Fuente o antecedente del precio').fill('Cotización estación de servicio');
    await confirmar(s, d, 'Guardar borrador', 'Se guardaron los cambios');
    await s.getByRole('button', { name: /^Enviar a Hacienda/ }).click();
    await confirmar(s, s.getByRole('dialog', { name: 'Enviar la necesidad a Hacienda' }), 'Enviar a Hacienda', 'Se envió');
    ok('el sector ve el motivo, corrige y reenvía');

    // --- Hacienda la aprueba con una partida del sector ---
    await h.reload();
    await h.getByRole('button', { name: /^Aprobar/ }).click();
    d = h.getByRole('dialog', { name: 'Aprobar la necesidad' });
    const opciones = await d.getByLabel('Partida').locator('option').allTextContents();
    assert.ok(opciones.length > 1, 'hay partidas habilitadas para Servicios');
    const elegida = opciones.find((o) => /combustible/i.test(o)) ?? opciones[1];
    await d.getByLabel('Partida').selectOption({ label: elegida });
    await confirmar(h, d, 'Aprobar', 'Se aprobó la necesidad');
    // La lista venía filtrada por «enviadas»: la aprobada sale de ahí y aparece con su filtro.
    await h.goto(h.url().replace('estado=enviada', 'estado=aprobada'));
    await h.getByText('Aprobada por Hacienda', { exact: true }).waitFor();
    ok(`Hacienda aprueba la necesidad en la partida ${elegida.split(' ')[0]}`);

    // --- El sector revisa su proyección ---
    await s.goto(`${WEB}/presupuesto`);
    await s.getByRole('link', { name: 'Revisar proyección' }).click();
    await s.waitForURL(`${WEB}/presupuesto/proyeccion**`);
    await s.getByRole('table', { name: 'Partidas del sector Servicios' }).waitFor();
    const fila = s.getByRole('row').filter({ hasText: elegida.split(' ')[0] });
    await fila.getByText('$ 3.600.000,00').first().waitFor();
    ok('la necesidad aprobada aparece sumada en la partida del sector');
    await s.screenshot({ path: path.join(CAPTURAS, 'presupuesto-proyeccion.png'), fullPage: true });

    const compartida = s.getByRole('row').filter({ hasText: 'Compartida' }).first();
    const codigoCompartida = (await compartida.locator('span.font-mono').textContent()).trim();
    await compartida.getByRole('button', { name: /^Cambiar/ }).click();
    d = s.getByRole('dialog', { name: new RegExp(`^${codigoCompartida}`) });
    await d.getByLabel(/^Monto propio/).check();
    await d.getByLabel('Monto ($)').fill('250.000');
    await d.getByRole('button', { name: 'Guardar' }).click();
    assert.ok(await d.getByRole('textbox', { name: 'Justificación' }).evaluate((e) => !e.validity.valid), 'el monto propio pide justificación');
    await d.getByRole('textbox', { name: 'Justificación' }).fill('Parte de Servicios según consumo 2026');
    await confirmar(s, d, 'Guardar', 'Se guardó la línea.');
    await s
      .getByRole('row')
      .filter({ hasText: codigoCompartida })
      .getByText('Monto propio')
      .waitFor();
    ok('el sector carga un monto propio justificado en una compartida');

    await s.getByRole('button', { name: 'Enviar a Hacienda' }).click();
    await confirmar(s, s.getByRole('dialog', { name: 'Enviar la proyección a Hacienda' }), 'Enviar a Hacienda', 'Se envió la proyección');
    await s.getByText('La proyección ya está en manos de Hacienda.').waitFor();
    assert.equal(await s.getByRole('button', { name: /^Cambiar/ }).count(), 0);
    ok('el sector envía la proyección y ya no la puede cambiar');

    // --- Hacienda aprueba, consolida, cierra y reabre ---
    await h.goto(`${WEB}/presupuesto/proyeccion?anio=${ANIO}&sector=SER`);
    await h.getByRole('button', { name: 'Aprobar', exact: true }).click();
    await confirmar(h, h.getByRole('dialog', { name: /^Aprobar la proyección/ }), 'Aprobar', 'Se aprobó la proyección');
    ok('Hacienda aprueba la proyección de Servicios');

    await h.getByRole('link', { name: 'Consolidado y cierre' }).click();
    await h.waitForURL(`${WEB}/presupuesto/consolidado**`);
    await h.getByText('Crédito vigente 2026', { exact: true }).waitFor();
    await h.getByText('$ 36.475.747.610,00').waitFor();
    const serv = h.getByRole('row').filter({ hasText: 'Servicios' });
    await serv.getByText('Aprobada por Hacienda').waitFor();
    ok('el consolidado muestra el crédito vigente 2026 real ($ 36.475.747.610,00) y Servicios aprobado');
    await h.getByRole('link', { name: 'Por objeto del gasto' }).click();
    await h.getByRole('cell', { name: /Personal/ }).waitFor();
    await h.getByRole('link', { name: 'Por partida' }).click();
    await h.getByRole('cell', { name: /SUELDOS BASICOS/ }).first().waitFor();
    ok('vistas por objeto del gasto y por partida');
    await h.screenshot({ path: path.join(CAPTURAS, 'presupuesto-consolidado.png'), fullPage: true });

    await h.getByRole('button', { name: 'Cerrar anteproyecto' }).click();
    await confirmar(h, h.getByRole('dialog', { name: `Cerrar el anteproyecto ${ANIO}` }), 'Cerrar anteproyecto', 'Se cerró el anteproyecto');
    await h.getByText('Versión 1 cerrada por').waitFor();
    await h.getByRole('link', { name: 'Ver versión 1' }).click();
    await h.getByRole('heading', { name: `Versión 1 cerrada del anteproyecto ${ANIO}` }).waitFor();
    ok('Hacienda cierra el anteproyecto y puede ver la versión 1 guardada');

    await s.goto(`${WEB}/presupuesto/necesidades?anio=${ANIO}`);
    await s.getByText(`El anteproyecto ${ANIO} está cerrado`).waitFor();
    assert.equal(await s.getByRole('button', { name: 'Nueva necesidad' }).count(), 0);
    ok('con el anteproyecto cerrado el sector no puede cargar');

    await h.goto(`${WEB}/presupuesto/consolidado?anio=${ANIO}`);
    await h.getByRole('button', { name: 'Reabrir' }).click();
    d = h.getByRole('dialog', { name: `Reabrir el anteproyecto ${ANIO}` });
    await d.getByLabel('Motivo de la reapertura').fill('Ajuste pedido por el Concejo (PRUEBA-E2E)');
    await confirmar(h, d, 'Reabrir', 'Se reabrió el anteproyecto');
    await h.getByText('Reabierto: Ajuste pedido por el Concejo (PRUEBA-E2E)').waitFor();
    ok('Hacienda reabre con motivo y queda en el historial');

    // --- Sin sector asignado y celular ---
    const u = await nueva();
    await ingresar(u, 'usuario.prueba', 'Prueba-Usuario-2026');
    await u.goto(`${WEB}/presupuesto`);
    await u.getByText('Todavía no participás de la preparación del presupuesto.').waitFor();
    ok('un usuario sin sector ve que no participa');

    const m = await nueva({ ...devices['iPhone 13'], locale: 'es-AR' });
    await ingresar(m, 'sector.prueba', 'Prueba-Sector-2026');
    await m.goto(`${WEB}/presupuesto/necesidades?anio=${ANIO}`);
    await m.getByText('Gasoil para camiones recolectores (PRUEBA-E2E)').waitFor();
    const ancho = await m.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(ancho <= 1, `la página no se desborda en celular (sobra ${ancho}px)`);
    await m.screenshot({ path: path.join(CAPTURAS, 'presupuesto-celular.png'), fullPage: true });
    ok('vista en celular sin desbordes');

    assert.deepEqual(erroresConsola, [], 'sin errores en la consola del navegador');
    ok('sin errores en la consola');
  } finally {
    await navegador.close();
    limpiar();
  }
  console.log(`\n${pasos} pasos verificados. Se borró el ejercicio ${ANIO} de prueba.`);
}

main().catch((e) => {
  console.error(e);
  try {
    limpiar();
  } catch {
    console.error('No se pudo limpiar: borrar a mano el ejercicio 2027 y el responsable de prueba.');
  }
  process.exit(1);
});
