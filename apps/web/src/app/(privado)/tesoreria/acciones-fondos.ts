'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { AsientoMovimientoApi, BoletaLeidaApi, LiquidacionLeidaApi, OpcionesDiferenciaApi, PlanillaConciliacionApi } from '@/lib/bancos';
import { pesos, type EstadoAccion } from '@/lib/presupuesto';

const BANCOS = '/api/v1/bancos';
const CAJA = '/api/v1/caja';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

const id = (datos: FormData, campo: string) => encodeURIComponent(texto(datos, campo));

async function ejecutar<T = unknown>(
  ruta: string,
  metodo: string,
  cuerpo: unknown,
  exito: string | ((r: T) => string),
  generico: string,
): Promise<EstadoAccion> {
  try {
    const r = await llamarApi<T>(ruta, { method: metodo, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
    revalidatePath('/tesoreria', 'layout');
    return { ok: true, mensaje: typeof exito === 'function' ? exito(r) : exito };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

const motivo = (datos: FormData) => ({ motivo: texto(datos, 'observacion') });

// --- Bancos ------------------------------------------------------------------------------------

/** Planilla .xlsx: es un ZIP. */
function esXlsx(b: Uint8Array): boolean {
  return b[0] === 0x50 && b[1] === 0x4b && b[2] === 0x03 && b[3] === 0x04;
}

/** Planilla .xls (Excel 97-2003, la que baja el Banco Nación): archivo compuesto de Office. */
function esXls(b: Uint8Array): boolean {
  const firma = [0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1];
  return firma.every((x, i) => b[i] === x);
}

export async function abrirLibro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/cuentas/${id(datos, 'cuenta')}/libro`,
    'PUT',
    { fecha_inicio: texto(datos, 'fecha_inicio'), saldo_inicial: texto(datos, 'saldo_inicial') },
    'Se guardó el saldo inicial: el libro de la cuenta quedó abierto.',
    'No pudimos guardar el saldo inicial.',
  );
}

export async function importarLibro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const archivo = datos.get('archivo');
  if (!(archivo instanceof File) || archivo.size === 0) {
    return { ok: false, mensaje: 'Elegí el Excel del libro banco.' };
  }
  if (archivo.size > 5_000_000) return { ok: false, mensaje: 'El archivo es demasiado grande (hasta 5 MB).' };
  const bytes = new Uint8Array(await archivo.arrayBuffer());
  if (!esXlsx(bytes) && !esXls(bytes)) {
    return { ok: false, mensaje: 'Tiene que ser el Excel (.xlsx o .xls) que exporta el sistema anterior.' };
  }
  return ejecutar<{ importados: number; repetidos: number }>(
    `${BANCOS}/cuentas/${id(datos, 'cuenta')}/libro/importar`,
    'POST',
    { xlsx: Buffer.from(bytes).toString('base64') },
    (r) =>
      `Se cargaron ${r.importados} movimiento(s) en el libro.` +
      (r.repetidos ? ` ${r.repetidos} ya estaban y no se repitieron.` : ''),
    'No pudimos importar el libro banco.',
  );
}

export async function registrarMovimiento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/cuentas/${id(datos, 'cuenta')}/movimientos`,
    'POST',
    {
      tipo: texto(datos, 'tipo'),
      fecha: texto(datos, 'fecha'),
      importe: texto(datos, 'importe'),
      concepto: texto(datos, 'concepto'),
      comprobante: texto(datos, 'comprobante'),
    },
    'Se registró el movimiento en el libro.',
    'No pudimos registrar el movimiento.',
  );
}

export async function transferir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/transferencias`,
    'POST',
    {
      origen: texto(datos, 'origen'),
      destino: texto(datos, 'destino'),
      fecha: texto(datos, 'fecha'),
      importe: texto(datos, 'importe'),
      concepto: texto(datos, 'concepto'),
      comprobante: texto(datos, 'comprobante'),
    },
    'Se registró la transferencia en el libro de las dos cuentas.',
    'No pudimos registrar la transferencia.',
  );
}

export async function anularMovimiento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/movimientos/${id(datos, 'movimiento')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló el movimiento.',
    'No pudimos anular el movimiento.',
  );
}

export async function fijarTolerancia(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const dias = Number(texto(datos, 'tolerancia_dias'));
  if (!Number.isInteger(dias)) return { ok: false, mensaje: 'Escribí la cantidad de días (de 0 a 60).' };
  const importe = texto(datos, 'tolerancia_importe');
  return ejecutar(
    `${BANCOS}/configuracion`,
    'PUT',
    importe ? { tolerancia_dias: dias, tolerancia_importe: importe } : { tolerancia_dias: dias },
    'Se guardó la tolerancia de la conciliación.',
    'No pudimos guardar la tolerancia.',
  );
}

export async function guardarVinculos(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const vinculos: { clave: string; cuenta_id: string | null }[] = [];
  for (const [campo, valor] of datos.entries()) {
    if (!campo.startsWith('vinculo:')) continue;
    const cuenta = String(valor).trim();
    vinculos.push({ clave: campo.slice('vinculo:'.length), cuenta_id: cuenta || null });
  }
  return ejecutar<{ cambiados: number }>(
    `${BANCOS}/vinculos-contables`,
    'PUT',
    { vinculos },
    (r) =>
      r.cambiados === 0
        ? 'No había cambios para guardar.'
        : `Se guardaron las cuentas contables (${r.cambiados} cambio${r.cambiados === 1 ? '' : 's'}).`,
    'No pudimos guardar las cuentas contables.',
  );
}

// --- Conciliación ------------------------------------------------------------------------------

const ext = (datos: FormData) => `${BANCOS}/conciliaciones/${id(datos, 'extracto')}`;
const renglon = (datos: FormData) => `${ext(datos)}/renglones/${id(datos, 'renglon')}`;

export async function crearConciliacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar<{ id: string }>(
    `${BANCOS}/conciliaciones`,
    'POST',
    {
      cuenta_id: texto(datos, 'cuenta'),
      desde: texto(datos, 'desde'),
      hasta: texto(datos, 'hasta'),
      saldo_inicial: texto(datos, 'saldo_inicial'),
      saldo_final: texto(datos, 'saldo_final'),
    },
    `Se creó la conciliación. Abrila, en la pestaña ${texto(datos, 'banco') || 'de su banco'}, para cargar los renglones del extracto.`,
    'No pudimos crear la conciliación.',
  );
}

export async function corregirSaldoLibro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/saldo-libro`,
    'PUT',
    {
      saldo_visto: texto(datos, 'saldo_visto'),
      saldo_correcto: texto(datos, 'saldo_correcto'),
      motivo: texto(datos, 'observacion'),
    },
    'Se corrigió el saldo del libro.',
    'No pudimos corregir el saldo del libro.',
  );
}

export async function editarSaldos(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/saldos`,
    'PUT',
    { saldo_inicial: texto(datos, 'saldo_inicial'), saldo_final: texto(datos, 'saldo_final') },
    'Se guardaron los saldos del extracto.',
    'No pudimos guardar los saldos.',
  );
}

export async function agregarRenglon(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const sentido = texto(datos, 'sentido');
  const importe = texto(datos, 'importe').replace(/^-/, '');
  return ejecutar(
    `${ext(datos)}/renglones`,
    'POST',
    {
      fecha: texto(datos, 'fecha'),
      concepto: texto(datos, 'concepto'),
      comprobante: texto(datos, 'comprobante'),
      importe: sentido === 'debito' ? `-${importe}` : importe,
    },
    'Se agregó el renglón.',
    'No pudimos agregar el renglón.',
  );
}

export async function importarRenglones(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  let contenido = texto(datos, 'texto');
  const archivo = datos.get('archivo');
  if (archivo instanceof File && archivo.size > 0) {
    const bytes = new Uint8Array(await archivo.arrayBuffer());
    // El resumen en PDF del Banco San Juan, del BBVA, del Santander o del Nación: lo lee la API.
    if (bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46) {
      if (archivo.size > 10_000_000) return { ok: false, mensaje: 'El PDF es demasiado grande (hasta 10 MB).' };
      return ejecutar<{ cantidad: number }>(
        `${ext(datos)}/importar`,
        'POST',
        { pdf: Buffer.from(bytes).toString('base64') },
        (r) => `Se cargaron ${r.cantidad} renglón(es) del resumen del banco.`,
        'No pudimos cargar los renglones.',
      );
    }
    if (archivo.size > 900_000) return { ok: false, mensaje: 'El archivo es demasiado grande (hasta 900 KB).' };
    // Una planilla de Excel (.xlsx, que es un ZIP, o .xls, el formato viejo): la lee la API.
    if (esXlsx(bytes) || esXls(bytes)) {
      return ejecutar<{ cantidad: number }>(
        `${ext(datos)}/importar`,
        'POST',
        { xlsx: Buffer.from(bytes).toString('base64') },
        (r) => `Se cargaron ${r.cantidad} renglón(es) del extracto.`,
        'No pudimos cargar los renglones.',
      );
    }
    // Los bancos suelen exportar en UTF-8 o en Latin-1 (Windows).
    try {
      contenido = new TextDecoder('utf-8', { fatal: true }).decode(bytes);
    } catch {
      contenido = new TextDecoder('windows-1252').decode(bytes);
    }
  }
  if (!contenido.trim()) return { ok: false, mensaje: 'Pegá los renglones o elegí el archivo del extracto.' };
  return ejecutar<{ cantidad: number }>(
    `${ext(datos)}/importar`,
    'POST',
    { texto: contenido },
    (r) => `Se cargaron ${r.cantidad} renglón(es) del extracto.`,
    'No pudimos cargar los renglones.',
  );
}

export async function conciliarAutomatico(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar<{ pares: number; comisiones: number; casi_iguales: number; comisiones_del_mes: number; con_comision: number; anulaciones: number }>(
    `${ext(datos)}/automatico`,
    'POST',
    undefined,
    (r) => {
      const anuladas =
        r.anulaciones > 0 ? `Se conciliaron ${r.anulaciones} pago(s) del libro con su anulación. ` : '';
      if (r.pares === 0 && anuladas) return `${anuladas}No se encontraron otros pares seguros.`;
      if (r.pares === 0) return 'No se encontraron pares seguros: revisá las listas y las pistas de cada renglón.';
      const detalle = [
        r.comisiones > 0 ? `${r.comisiones} comisión(es) e IVA registradas en el libro` : '',
        r.comisiones_del_mes > 0
          ? `${r.comisiones_del_mes} comisión(es) e IVA por el total del mes, sin agregarlas al libro`
          : '',
        r.con_comision > 0
          ? `${r.con_comision} cobro(s) de empresas que descuentan, con su comisión registrada`
          : '',
        r.casi_iguales > 0 ? `${r.casi_iguales} pareja(s) casi iguales con su ajuste` : '',
      ].filter(Boolean);
      return `${anuladas}Se conciliaron ${r.pares} renglón(es)${detalle.length ? ` (entre ellos, ${detalle.join('; ')})` : ''}. Revisá los que quedan.`;
    },
    'No pudimos conciliar.',
  );
}

export async function vincular(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const movimiento = texto(datos, 'movimiento');
  if (!movimiento) return { ok: false, mensaje: 'Elegí el movimiento del libro.' };
  return ejecutar(
    `${renglon(datos)}/vincular`,
    'POST',
    { movimiento_id: movimiento },
    'Se concilió el renglón.',
    'No pudimos conciliar el renglón.',
  );
}

export async function conciliarGrupo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const renglones = datos.getAll('renglon_grupo').map(String).filter(Boolean);
  const movimientos = datos.getAll('movimiento_grupo').map(String).filter(Boolean);
  if (renglones.length === 0 || movimientos.length === 0) {
    return { ok: false, mensaje: 'Marcá al menos un renglón del banco y un movimiento del libro.' };
  }
  return ejecutar(
    `${ext(datos)}/grupos`,
    'POST',
    { renglones, movimientos },
    'Se concilió el grupo.',
    'No pudimos conciliar el grupo.',
  );
}

export async function desvincular(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(`${renglon(datos)}/desvincular`, 'POST', undefined, 'Se desconcilió el renglón.', 'No pudimos desconciliar.');
}

export async function quitarRenglon(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(renglon(datos), 'DELETE', undefined, 'Se quitó el renglón.', 'No pudimos quitar el renglón.');
}

export async function registrarRenglon(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${renglon(datos)}/registrar`,
    'POST',
    {
      tipo: texto(datos, 'tipo'),
      concepto: texto(datos, 'concepto'),
      canal: texto(datos, 'canal'),
      bruto: texto(datos, 'bruto'),
      ya_revisado: texto(datos, 'ya_revisado') === 'si',
    },
    'Se registró en el libro y quedó conciliado.',
    'No pudimos registrar el movimiento.',
  );
}

export async function cerrarConciliacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/cerrar`,
    'POST',
    undefined,
    'Se cerró la conciliación. Ya se puede imprimir.',
    'No pudimos cerrar la conciliación.',
  );
}

export async function registrarRecaudacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar<{ recaudaciones: number; comisiones: number }>(
    `${ext(datos)}/recaudacion`,
    'POST',
    undefined,
    (r) => `Se registraron ${r.recaudaciones} cobro(s) y ${r.comisiones} comisión(es) en el libro, ya conciliados.`,
    'No pudimos registrar la recaudación.',
  );
}

export async function conciliarConAjuste(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/con-ajuste`,
    'POST',
    { renglon: texto(datos, 'renglon'), movimiento: texto(datos, 'movimiento') },
    'Se concilió con un ajuste por la diferencia.',
    'No pudimos conciliar.',
  );
}

export async function conciliarElegidos(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const renglones = datos.getAll('renglon_dia').map(String).filter(Boolean);
  const movimientos = datos.getAll('movimiento_dia').map(String).filter(Boolean);
  if (renglones.length === 0 || movimientos.length === 0) {
    return { ok: false, mensaje: 'Marcá al menos un lote del banco y un cobro del libro.' };
  }
  const comision = texto(datos, 'es_comision') === 'si';
  return ejecutar<{ nombre: string; renglones: number; movimientos: number; diferencia: string }>(
    `${ext(datos)}/canales/${id(datos, 'canal')}/elegidos`,
    'POST',
    { renglones, movimientos, es_comision: comision, nota: texto(datos, 'nota_diferencia') },
    (r) =>
      `Se concilió ${r.nombre}: ${r.renglones} lote(s) del banco con ${r.movimientos} cobro(s) del libro.` +
      (comision
        ? ` Se registró la comisión de ${pesos(r.diferencia)}.`
        : Number(r.diferencia) !== 0
          ? ` La diferencia de ${pesos(r.diferencia)} quedó en Tesorería → Diferencias para revisar.`
          : ''),
    'No pudimos conciliar los marcados.',
  );
}

// --- Cobros armados y repetidos -----------------------------------------------------------------

export async function conciliarArmados(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar<{ cantidad: number }>(
    `${ext(datos)}/armados`,
    'POST',
    { cobros: texto(datos, 'cobros').split(',').filter(Boolean) },
    (r) => (r.cantidad === 1 ? 'Se concilió el cobro con sus depósitos.' : `Se conciliaron ${r.cantidad} cobros con sus depósitos.`),
    'No pudimos conciliar los cobros.',
  );
}

async function planillaBase64(datos: FormData): Promise<{ xlsx: string } | { error: string }> {
  const archivo = datos.get('archivo');
  if (!(archivo instanceof File) || archivo.size === 0) return { error: 'Elegí el Excel con los cobros.' };
  if (archivo.size > 900_000) return { error: 'El archivo es demasiado grande (hasta 900 KB).' };
  const bytes = new Uint8Array(await archivo.arrayBuffer());
  if (!esXlsx(bytes) && !esXls(bytes)) return { error: 'Tiene que ser una planilla de Excel (.xlsx o .xls).' };
  return { xlsx: Buffer.from(bytes).toString('base64') };
}

/** Lee la planilla de cobros emparejados y dice qué se puede conciliar. No guarda nada. */
export async function revisarPlanilla(
  datos: FormData,
): Promise<{ ok: true; planilla: PlanillaConciliacionApi } | { ok: false; mensaje: string }> {
  const x = await planillaBase64(datos);
  if ('error' in x) return { ok: false, mensaje: x.error };
  try {
    const planilla = await llamarApi<PlanillaConciliacionApi>(`${ext(datos)}/planilla`, {
      method: 'POST',
      body: JSON.stringify(x),
    });
    return { ok: true, planilla };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos leer la planilla.' };
  }
}

export async function conciliarPlanilla(datos: FormData): Promise<EstadoAccion> {
  const x = await planillaBase64(datos);
  if ('error' in x) return { ok: false, mensaje: x.error };
  return ejecutar<{ cantidad: number }>(
    `${ext(datos)}/planilla/conciliar`,
    'POST',
    { ...x, cobros: texto(datos, 'cobros').split(',').filter(Boolean) },
    (r) =>
      r.cantidad === 1
        ? 'Se concilió 1 cobro de la planilla con sus depósitos.'
        : `Se conciliaron ${r.cantidad} cobros de la planilla con sus depósitos.`,
    'No pudimos conciliar los cobros.',
  );
}

export async function subirAnterior(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const archivo = datos.get('archivo');
  if (!(archivo instanceof File) || archivo.size === 0) return { ok: false, mensaje: 'Elegí el PDF del extracto.' };
  if (archivo.size > 10_000_000) return { ok: false, mensaje: 'El PDF es demasiado grande (hasta 10 MB).' };
  return ejecutar<{ nuevos: number; repetidos: number }>(
    `${ext(datos)}/depositos-anteriores`,
    'POST',
    { pdf: Buffer.from(await archivo.arrayBuffer()).toString('base64') },
    (r) =>
      r.nuevos === 0
        ? 'Los depósitos de ese extracto ya estaban cargados.'
        : `Se tomaron ${r.nuevos} depósito(s) del extracto anterior. Revisá los cobros armados.`,
    'No pudimos leer el extracto.',
  );
}

export async function marcarRepetido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/repetidos`,
    'POST',
    { movimiento: texto(datos, 'movimiento'), nota: texto(datos, 'nota') },
    'Quedó en Tesorería → Diferencias, para hacer la contrapartida.',
    'No pudimos marcarlo como repetido.',
  );
}

export async function deshacerApartado(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${ext(datos)}/apartados/${id(datos, 'grupo')}/deshacer`,
    'POST',
    undefined,
    'Se deshizo: queda sin conciliar otra vez.',
    'No pudimos deshacerlo.',
  );
}

// --- Diferencias para revisar ------------------------------------------------------------------

const DIFERENCIAS = `${BANCOS}/diferencias`;
const marcadas = (datos: FormData) => texto(datos, 'diferencias').split(',').filter(Boolean);

/** Lo suelto del banco y del libro que puede explicar las marcadas. Solo lee. */
export async function buscarParaDiferencias(
  diferencias: string[],
  buscar: string,
): Promise<{ ok: true; datos: OpcionesDiferenciaApi } | { ok: false; mensaje: string }> {
  try {
    const datos = await llamarApi<OpcionesDiferenciaApi>(`${DIFERENCIAS}/candidatos`, {
      method: 'POST',
      body: JSON.stringify({ diferencias, buscar }),
    });
    return { ok: true, datos };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos buscar en el banco y en el libro.' };
  }
}

export async function conciliarDiferencias(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cruzar = texto(datos, 'modo') === 'cruzar';
  const renglones = cruzar ? [] : datos.getAll('renglon_dif').map(String);
  const movimientos = cruzar ? [] : datos.getAll('movimiento_dif').map(String);
  if (!cruzar && renglones.length === 0 && movimientos.length === 0) {
    return { ok: false, mensaje: 'Marcá con qué renglón del banco o movimiento del libro se concilia.' };
  }
  return ejecutar<{ resto: string }>(
    `${DIFERENCIAS}/conciliar`,
    'POST',
    { diferencias: marcadas(datos), renglones, movimientos, nota: texto(datos, 'nota') },
    (r) =>
      Number(r.resto) === 0
        ? 'Se conciliaron las diferencias marcadas.'
        : `Se conciliaron las diferencias marcadas. Quedan ${pesos(r.resto)} para revisar.`,
    'No pudimos conciliar las diferencias.',
  );
}

export async function pasarDiferenciasAlLibro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const juntas = texto(datos, 'juntas') !== 'no';
  return ejecutar<{ revisiones: number }>(
    `${DIFERENCIAS}/al-libro`,
    'POST',
    {
      diferencias: marcadas(datos),
      juntas,
      fecha: juntas ? texto(datos, 'fecha') || null : null,
      concepto: texto(datos, 'concepto'),
      ya_revisado: texto(datos, 'ya_revisado') === 'si',
    },
    (r) => (r.revisiones === 1 ? 'Se agregó 1 movimiento al libro.' : `Se agregaron ${r.revisiones} movimientos al libro.`),
    'No pudimos pasar las diferencias al libro.',
  );
}

export async function cambiarDestinoDiferencias(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const comision = texto(datos, 'destino') === 'comision';
  return ejecutar(
    `${DIFERENCIAS}/destino`,
    'POST',
    { diferencias: marcadas(datos), es_comision: comision, nota: texto(datos, 'nota') },
    comision ? 'Quedaron registradas como comisión de la empresa.' : 'Quedaron como diferencias para revisar.',
    'No pudimos cambiar el destino.',
  );
}

export async function deshacerRevision(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${DIFERENCIAS}/revisiones/${id(datos, 'revision')}/deshacer`,
    'POST',
    undefined,
    'Se deshizo la revisión: las diferencias volvieron a la lista.',
    'No pudimos deshacer la revisión.',
  );
}

export async function fijarBruto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/movimientos/${id(datos, 'movimiento')}/bruto`,
    'PUT',
    { bruto: texto(datos, 'bruto') },
    texto(datos, 'bruto') ? 'Se guardó el bruto de la liquidación.' : 'Se borró el bruto.',
    'No pudimos guardar el bruto.',
  );
}

export async function guardarCanal(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  return ejecutar(
    clave ? `${BANCOS}/canales/${encodeURIComponent(clave)}` : `${BANCOS}/canales`,
    clave ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      frases_credito: texto(datos, 'frases_credito'),
      frases_comision: texto(datos, 'frases_comision'),
      frases_libro: texto(datos, 'frases_libro'),
      acredita: texto(datos, 'acredita'),
      porcentaje: texto(datos, 'porcentaje'),
      tasas_comision: texto(datos, 'tasas_comision'),
      activo: texto(datos, 'activa') !== 'no',
    },
    'Se guardó el canal de recaudación.',
    'No pudimos guardar el canal.',
  );
}

// --- Caja --------------------------------------------------------------------------------------

const dia = (datos: FormData) => `${CAJA}/dias/${id(datos, 'dia')}`;

export async function guardarCaja(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  const activo = texto(datos, 'activa') !== 'no';
  return ejecutar(
    clave ? `${CAJA}/configuracion/cajas/${encodeURIComponent(clave)}` : `${CAJA}/configuracion/cajas`,
    clave ? 'PUT' : 'POST',
    { nombre: texto(datos, 'nombre'), activo },
    clave ? 'Se guardó la caja.' : 'Se agregó la caja.',
    'No pudimos guardar la caja.',
  );
}

export async function guardarConcepto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  const activo = texto(datos, 'activa') !== 'no';
  return ejecutar(
    clave ? `${CAJA}/configuracion/conceptos/${encodeURIComponent(clave)}` : `${CAJA}/configuracion/conceptos`,
    clave ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      activo,
      codigo_boleta: texto(datos, 'codigo_boleta'),
      ramo: texto(datos, 'ramo'),
      importe_boleta: texto(datos, 'importe_boleta'),
      // Si los rubros no se pudieron mostrar, quedan como estaban.
      rubros: datos.has('con_rubros') ? datos.getAll('rubros').map(String) : null,
    },
    clave ? 'Se guardó el concepto.' : 'Se agregó el concepto.',
    'No pudimos guardar el concepto.',
  );
}

export async function guardarPosnet(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  const activo = texto(datos, 'activa') !== 'no';
  return ejecutar(
    clave ? `${CAJA}/configuracion/posnets/${encodeURIComponent(clave)}` : `${CAJA}/configuracion/posnets`,
    clave ? 'PUT' : 'POST',
    { nombre: texto(datos, 'nombre'), activo },
    clave ? 'Se guardó el posnet.' : 'Se agregó el posnet.',
    'No pudimos guardar el posnet.',
  );
}

/** Lee el código de barras de una boleta de Rentas. No guarda nada. */
export async function leerBoleta(
  codigo: string,
): Promise<{ ok: true; boleta: BoletaLeidaApi } | { ok: false; mensaje: string }> {
  try {
    const boleta = await llamarApi<BoletaLeidaApi>(`${CAJA}/boletas/leer`, {
      method: 'POST',
      body: JSON.stringify({ codigo }),
    });
    return { ok: true, boleta };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos leer la boleta.' };
  }
}

/** Busca una liquidación de aranceles por su número. No guarda nada. */
export async function leerLiquidacion(
  numero: string,
): Promise<{ ok: true; liquidacion: LiquidacionLeidaApi } | { ok: false; mensaje: string }> {
  try {
    const liquidacion = await llamarApi<LiquidacionLeidaApi>(`${CAJA}/liquidaciones/leer`, {
      method: 'POST',
      body: JSON.stringify({ numero }),
    });
    return { ok: true, liquidacion };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos buscar la liquidación.' };
  }
}

export async function fijarRecibo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const proximo = Number(texto(datos, 'proximo'));
  if (!Number.isInteger(proximo) || proximo < 1) return { ok: false, mensaje: 'Escribí el próximo número.' };
  return ejecutar(
    `${CAJA}/configuracion/numeracion`,
    'PUT',
    { anio: Number(texto(datos, 'anio')), proximo },
    'Se guardó el próximo número de recibo.',
    'No pudimos guardar el número.',
  );
}

export async function abrirCaja(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${CAJA}/cajas/${id(datos, 'caja')}/abrir`,
    'POST',
    { fondo_inicial: texto(datos, 'fondo_inicial') || '0', motivo: texto(datos, 'observacion') },
    'Se abrió la caja. Ya se puede cobrar.',
    'No pudimos abrir la caja.',
  );
}

export async function cobrar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const conceptos = datos.getAll('concepto').map(String);
  const detalles = datos.getAll('detalle').map(String);
  const importes = datos.getAll('importe').map(String);
  const codigos = datos.getAll('codigo_barras').map(String);
  const lineas = conceptos
    .map((c, i) => ({
      concepto_id: c,
      detalle: (detalles[i] ?? '').trim(),
      importe: (importes[i] ?? '').trim(),
      codigo_barras: (codigos[i] ?? '').trim(),
    }))
    .filter((x) => x.concepto_id || x.importe || x.codigo_barras);
  if (lineas.some((x) => !x.concepto_id)) return { ok: false, mensaje: 'Elegí el concepto de cada renglón.' };
  return ejecutar<{ recibo: string }>(
    `${dia(datos)}/cobros`,
    'POST',
    {
      contribuyente: texto(datos, 'contribuyente'),
      documento: texto(datos, 'documento'),
      medio: texto(datos, 'medio'),
      cheque_banco: texto(datos, 'cheque_banco'),
      cheque_numero: texto(datos, 'cheque_numero'),
      tarjeta_clase: texto(datos, 'tarjeta_clase'),
      tarjeta_marca: texto(datos, 'tarjeta_marca'),
      tarjeta_cupon: texto(datos, 'tarjeta_cupon'),
      posnet_id: texto(datos, 'posnet') || null,
      transferencia_cuenta_id: texto(datos, 'transferencia_cuenta') || null,
      transferencia_referencia: texto(datos, 'transferencia_referencia'),
      lineas,
      liquidaciones: datos.getAll('liquidacion').map(String),
    },
    (r) => `Se registró el cobro con el recibo n.º ${r.recibo}. Podés imprimirlo desde la lista.`,
    'No pudimos registrar el cobro.',
  );
}

export async function anularCobro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${dia(datos)}/cobros/${id(datos, 'cobro')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló el cobro.',
    'No pudimos anular el cobro.',
  );
}

export async function depositar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${dia(datos)}/depositos`,
    'POST',
    {
      cuenta_id: texto(datos, 'cuenta'),
      comprobante: texto(datos, 'comprobante'),
      efectivo: texto(datos, 'efectivo') || '0',
      cheques: datos.getAll('cheque').map(String),
    },
    'Se registró el depósito y entró al libro banco de la cuenta.',
    'No pudimos registrar el depósito.',
  );
}

export async function anularDeposito(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${dia(datos)}/depositos/${id(datos, 'deposito')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló el depósito. Los cheques volvieron a la caja.',
    'No pudimos anular el depósito.',
  );
}

export async function cerrarCaja(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${dia(datos)}/cerrar`,
    'POST',
    { efectivo_contado: texto(datos, 'efectivo_contado'), motivo: texto(datos, 'observacion') },
    'Se cerró la caja. Imprimí el parte diario.',
    'No pudimos cerrar la caja.',
  );
}

// --- Tarjetas ----------------------------------------------------------------------------------

export async function registrarCobroTarjeta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/tarjetas/cobros`,
    'POST',
    {
      fecha: texto(datos, 'fecha'),
      clase: texto(datos, 'clase'),
      ramo: texto(datos, 'ramo'),
      tarjeta: texto(datos, 'tarjeta'),
      importe: texto(datos, 'importe'),
      detalle: texto(datos, 'detalle'),
    },
    'Se cargó el cobro con tarjeta.',
    'No pudimos cargar el cobro.',
  );
}

export async function anularCobroTarjeta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/tarjetas/cobros/${id(datos, 'cobro')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló el cobro con tarjeta.',
    'No pudimos anular el cobro.',
  );
}

export async function registrarLiquidacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/tarjetas/liquidaciones`,
    'POST',
    {
      numero: texto(datos, 'numero'),
      tarjeta: texto(datos, 'tarjeta'),
      clase: texto(datos, 'clase'),
      fecha_operacion: texto(datos, 'fecha_operacion'),
      fecha_pago: texto(datos, 'fecha_pago'),
      cuenta_id: texto(datos, 'cuenta'),
      bruto: texto(datos, 'bruto'),
      arancel: texto(datos, 'arancel'),
      iva: texto(datos, 'iva'),
      otros: texto(datos, 'otros'),
      neto: texto(datos, 'neto'),
    },
    'Se cargó la liquidación.',
    'No pudimos cargar la liquidación.',
  );
}

export async function vincularLiquidacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const movimiento = texto(datos, 'movimiento');
  return ejecutar(
    `${BANCOS}/tarjetas/liquidaciones/${id(datos, 'liquidacion')}/acreditacion`,
    'PUT',
    { movimiento_id: movimiento || null },
    movimiento ? 'Se vinculó la liquidación con la acreditación del banco.' : 'Se desvinculó la liquidación.',
    'No pudimos guardar el vínculo.',
  );
}

export async function anularLiquidacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/tarjetas/liquidaciones/${id(datos, 'liquidacion')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló la liquidación.',
    'No pudimos anular la liquidación.',
  );
}

// --- Colectores --------------------------------------------------------------------------------

export async function guardarColector(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  return ejecutar(
    clave ? `${BANCOS}/colectores/${encodeURIComponent(clave)}` : `${BANCOS}/colectores`,
    clave ? 'PUT' : 'POST',
    {
      numero: Number(texto(datos, 'numero')) || 0,
      nombre: texto(datos, 'nombre'),
      porcentaje: texto(datos, 'porcentaje'),
      activo: texto(datos, 'activo') !== 'no',
    },
    'Se guardó el colector.',
    'No pudimos guardar el colector.',
  );
}

export async function registrarRendicion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const destino = texto(datos, 'destino');
  return ejecutar(
    `${BANCOS}/colectores/rendiciones`,
    'POST',
    {
      colector_id: texto(datos, 'colector'),
      fecha: texto(datos, 'fecha'),
      ramo: texto(datos, 'ramo'),
      destino,
      cuenta_id: destino === 'banco' ? texto(datos, 'cuenta') : '',
      importe: texto(datos, 'importe'),
      detalle: texto(datos, 'detalle'),
    },
    'Se cargó la rendición del colector.',
    'No pudimos cargar la rendición.',
  );
}

export async function anularRendicion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/colectores/rendiciones/${id(datos, 'rendicion')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló la rendición.',
    'No pudimos anular la rendición.',
  );
}

// --- Parte de Tesorería ------------------------------------------------------------------------

const ramosParte = (datos: FormData) => ({
  inmuebles: texto(datos, 'inmuebles'),
  comercio: texto(datos, 'comercio'),
  varios: texto(datos, 'varios'),
  detalle: texto(datos, 'detalle'),
});

export async function guardarParte(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clave = texto(datos, 'id');
  if (clave) {
    return ejecutar(
      `${BANCOS}/partes/${encodeURIComponent(clave)}`,
      'PUT',
      ramosParte(datos),
      'Se corrigió el parte.',
      'No pudimos corregir el parte.',
    );
  }
  return ejecutar(
    `${BANCOS}/partes`,
    'POST',
    { fecha: texto(datos, 'fecha'), cuenta_id: texto(datos, 'cuenta'), medio: texto(datos, 'medio'), ...ramosParte(datos) },
    'Se cargó el parte.',
    'No pudimos cargar el parte.',
  );
}

export async function confirmarParte(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/partes/${id(datos, 'parte')}/confirmados`,
    'PUT',
    { movimientos: datos.getAll('movimiento').map(String) },
    'Se guardaron los créditos confirmados.',
    'No pudimos guardar los créditos confirmados.',
  );
}

export async function anularParte(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${BANCOS}/partes/${id(datos, 'parte')}/anular`,
    'POST',
    motivo(datos),
    'Se anuló el parte.',
    'No pudimos anular el parte.',
  );
}

// --- Correo de liquidaciones -------------------------------------------------------------------

export async function guardarCorreo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const puerto = Number(texto(datos, 'puerto'));
  if (!Number.isInteger(puerto)) return { ok: false, mensaje: 'El puerto es un número (por lo general 993).' };
  return ejecutar(
    `${BANCOS}/correo/config`,
    'PUT',
    {
      servidor: texto(datos, 'servidor'),
      puerto,
      usuario: texto(datos, 'usuario'),
      // La contraseña no se recorta: puede tener espacios. Vacía: se mantiene la guardada.
      clave: String(datos.get('clave') ?? '') || null,
      carpetas: String(datos.get('carpetas') ?? ''),
      frases: String(datos.get('frases') ?? ''),
      hora: texto(datos, 'hora'),
      activo: datos.get('activo') === 'on',
    },
    'Se guardó el correo de liquidaciones.',
    'No pudimos guardar el correo.',
  );
}

export async function probarCorreo(): Promise<EstadoAccion> {
  return ejecutar<{ mensaje: string }>(
    `${BANCOS}/correo/probar`,
    'POST',
    undefined,
    (r) => r.mensaje,
    'No pudimos probar la conexión con el correo.',
  );
}

export async function leerCorreo(): Promise<EstadoAccion> {
  return ejecutar<{ mensaje: string }>(
    `${BANCOS}/correo/leer`,
    'POST',
    undefined,
    (r) => r.mensaje,
    'No pudimos leer el correo.',
  );
}

const EXTENSIONES_LIQUIDACION = ['.pdf', '.xls', '.xlsx', '.csv', '.txt', '.zip', '.xml', '.jpg', '.jpeg', '.png'];

/** Sube a la bandeja una liquidación bajada de la página del canal (Pago Fácil, Plus Pago…). */
export async function subirLiquidacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const origen = texto(datos, 'origen');
  if (!origen) return { ok: false, mensaje: 'Escribí de qué canal es la liquidación (por ejemplo «Pago Fácil»).' };
  const elegidos = datos.getAll('archivos').filter((a): a is File => a instanceof File && a.size > 0);
  if (elegidos.length === 0) return { ok: false, mensaje: 'Elegí el archivo de la liquidación.' };
  if (elegidos.length > 5) return { ok: false, mensaje: 'Se pueden subir hasta 5 archivos por vez.' };
  const archivos: { nombre: string; contenido: string }[] = [];
  for (const a of elegidos) {
    const nombre = a.name.toLowerCase();
    if (!EXTENSIONES_LIQUIDACION.some((e) => nombre.endsWith(e))) {
      return { ok: false, mensaje: `«${a.name}»: ese tipo de archivo no se admite. Se aceptan PDF, Excel, CSV, texto, ZIP, XML e imágenes.` };
    }
    if (a.size > 10 * 1024 * 1024) return { ok: false, mensaje: `«${a.name}» supera los 10 MB.` };
    archivos.push({ nombre: a.name, contenido: Buffer.from(await a.arrayBuffer()).toString('base64') });
  }
  return ejecutar(
    `${BANCOS}/correo/mensajes`,
    'POST',
    { origen, detalle: texto(datos, 'detalle'), archivos },
    'Se subió la liquidación: quedó pendiente en la bandeja.',
    'No pudimos subir la liquidación.',
  );
}

export async function revisarCorreo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const estado = texto(datos, 'estado');
  return ejecutar(
    `${BANCOS}/correo/mensajes/${id(datos, 'mensaje')}`,
    'PUT',
    { estado, nota: texto(datos, 'observacion') },
    estado === 'revisado' ? 'Se marcó como revisada.' : estado === 'descartado' ? 'Se descartó el correo.' : 'Volvió a pendiente.',
    'No pudimos guardar la revisión.',
  );
}

/** Asiento contable de un movimiento del libro banco (solo lectura, para la ventana del libro). */
export async function leerAsientoMovimiento(
  idMovimiento: string,
): Promise<{ ok: true; datos: AsientoMovimientoApi } | { ok: false; mensaje: string }> {
  try {
    const datos = await llamarApi<AsientoMovimientoApi>(
      `/api/v1/contabilidad/tesoreria/movimientos/${encodeURIComponent(idMovimiento)}/asiento`,
    );
    return { ok: true, datos };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar el asiento contable.' };
  }
}
