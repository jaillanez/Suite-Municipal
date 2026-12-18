'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { EstadoAccion } from '@/lib/contabilidad';
import type { LineaFormulario } from '@/lib/diario';
import { aDecimal } from '@/lib/presupuesto';

const API = '/api/v1/contabilidad';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

function fallo(error: unknown, generico: string): EstadoAccion {
  return { ok: false, mensaje: error instanceof ErrorApi ? error.message : generico };
}

/** Registra un asiento cargado a mano. Las líneas llegan como JSON en el campo `lineas`. */
export async function registrarAsiento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  let lineas: LineaFormulario[];
  try {
    lineas = JSON.parse(texto(datos, 'lineas')) as LineaFormulario[];
  } catch {
    return { ok: false, mensaje: 'No pudimos leer las líneas del asiento. Actualizá la página.' };
  }
  const cuerpo = [];
  for (const [i, l] of lineas.entries()) {
    if (!l.cuenta && !l.debe.trim() && !l.haber.trim()) continue; // renglón vacío
    const debe = l.debe.trim() ? aDecimal(l.debe) : '0';
    const haber = l.haber.trim() ? aDecimal(l.haber) : '0';
    if (debe === null || haber === null) {
      return { ok: false, mensaje: `Línea ${i + 1}: el importe no es válido (por ejemplo, 1.234,56).` };
    }
    if (!l.cuenta) return { ok: false, mensaje: `Línea ${i + 1}: elegí la cuenta.` };
    cuerpo.push({ cuenta_id: l.cuenta, debe, haber, detalle: l.detalle.trim() });
  }
  try {
    const r = await llamarApi<{ numero: number; ejercicio: number }>(`${API}/asientos`, {
      method: 'POST',
      body: JSON.stringify({ fecha: texto(datos, 'fecha'), concepto: texto(datos, 'concepto'), lineas: cuerpo }),
    });
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se registró el asiento n.º ${r.numero}/${r.ejercicio}.` };
  } catch (e) {
    return fallo(e, 'No pudimos registrar el asiento.');
  }
}

export async function anularAsiento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  try {
    const r = await llamarApi<{ numero: number; ejercicio: number }>(
      `${API}/asientos/${encodeURIComponent(texto(datos, 'id'))}/anular`,
      { method: 'POST', body: JSON.stringify({ motivo: texto(datos, 'motivo') }) },
    );
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se anuló con el contraasiento n.º ${r.numero}/${r.ejercicio}.` };
  } catch (e) {
    return fallo(e, 'No pudimos anular el asiento.');
  }
}

/** Pasa al diario los asientos propuestos de los movimientos tildados. */
export async function pasarAlDiario(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const movimientos = datos.getAll('movimiento').map(String);
  if (movimientos.length === 0) return { ok: false, mensaje: 'Tildá al menos un movimiento.' };
  try {
    const r = await llamarApi<{ pasados: number; numeros: string[] }>(`${API}/tesoreria/pasar`, {
      method: 'POST',
      body: JSON.stringify({
        cuenta_id: texto(datos, 'cuenta_id'),
        desde: texto(datos, 'desde'),
        hasta: texto(datos, 'hasta'),
        movimientos,
      }),
    });
    revalidatePath('/contabilidad', 'layout');
    revalidatePath('/tesoreria', 'layout');
    const nums = r.numeros.length > 0 ? ` (n.º ${r.numeros[0]}${r.numeros.length > 1 ? ` a ${r.numeros.at(-1)}` : ''})` : '';
    return { ok: true, mensaje: `Se pasaron ${r.pasados} asientos al libro diario${nums}.` };
  } catch (e) {
    return fallo(e, 'No pudimos pasar los asientos al diario.');
  }
}

/** Pasa al diario los asientos de los cobros con tarjeta tildados. */
export async function pasarTarjetasAlDiario(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cobros = datos.getAll('cobro').map(String);
  if (cobros.length === 0) return { ok: false, mensaje: 'Tildá al menos un cobro.' };
  try {
    const r = await llamarApi<{ pasados: number; numeros: string[] }>(`${API}/tesoreria/tarjetas/pasar`, {
      method: 'POST',
      body: JSON.stringify({ desde: texto(datos, 'desde'), hasta: texto(datos, 'hasta'), cobros }),
    });
    revalidatePath('/contabilidad', 'layout');
    revalidatePath('/tesoreria', 'layout');
    const nums = r.numeros.length > 0 ? ` (n.º ${r.numeros[0]}${r.numeros.length > 1 ? ` a ${r.numeros.at(-1)}` : ''})` : '';
    return { ok: true, mensaje: `Se pasaron ${r.pasados} asientos al libro diario${nums}.` };
  } catch (e) {
    return fallo(e, 'No pudimos pasar los asientos al diario.');
  }
}

/** Pasa al diario los asientos de las rendiciones de colectores tildadas. */
export async function pasarColectoresAlDiario(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const rendiciones = datos.getAll('rendicion').map(String);
  if (rendiciones.length === 0) return { ok: false, mensaje: 'Tildá al menos una rendición.' };
  try {
    const r = await llamarApi<{ pasados: number; numeros: string[] }>(`${API}/tesoreria/colectores/pasar`, {
      method: 'POST',
      body: JSON.stringify({ desde: texto(datos, 'desde'), hasta: texto(datos, 'hasta'), rendiciones }),
    });
    revalidatePath('/contabilidad', 'layout');
    revalidatePath('/tesoreria', 'layout');
    const nums = r.numeros.length > 0 ? ` (n.º ${r.numeros[0]}${r.numeros.length > 1 ? ` a ${r.numeros.at(-1)}` : ''})` : '';
    return { ok: true, mensaje: `Se pasaron ${r.pasados} asientos al libro diario${nums}.` };
  } catch (e) {
    return fallo(e, 'No pudimos pasar los asientos al diario.');
  }
}

/** Pasa al diario los asientos de los partes de transferencias y QR tildados. */
export async function pasarPartesAlDiario(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const partes = datos.getAll('parte').map(String);
  if (partes.length === 0) return { ok: false, mensaje: 'Tildá al menos un parte.' };
  try {
    const r = await llamarApi<{ pasados: number; numeros: string[] }>(`${API}/tesoreria/partes/pasar`, {
      method: 'POST',
      body: JSON.stringify({ desde: texto(datos, 'desde'), hasta: texto(datos, 'hasta'), partes }),
    });
    revalidatePath('/contabilidad', 'layout');
    revalidatePath('/tesoreria', 'layout');
    const nums = r.numeros.length > 0 ? ` (n.º ${r.numeros[0]}${r.numeros.length > 1 ? ` a ${r.numeros.at(-1)}` : ''})` : '';
    return { ok: true, mensaje: `Se pasaron ${r.pasados} asientos al libro diario${nums}.` };
  } catch (e) {
    return fallo(e, 'No pudimos pasar los asientos al diario.');
  }
}
