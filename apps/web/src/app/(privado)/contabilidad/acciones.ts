'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type {
  CuentaApi,
  EstadoAccion,
  ImportacionApi,
  ObjetoGastoApi,
  PartidaApi,
  SectorApi,
} from '@/lib/contabilidad';

const API = '/api/v1/contabilidad';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

function fallo(error: unknown, generico: string): EstadoAccion {
  return { ok: false, mensaje: error instanceof ErrorApi ? error.message : generico };
}

/** Crea (sin `original`) o modifica un sector. */
export async function guardarSector(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const original = texto(datos, 'original');
  const nombre = texto(datos, 'nombre');
  if (nombre.length < 3) return { ok: false, mensaje: 'El nombre del sector debe tener al menos 3 caracteres.' };
  try {
    const s = original
      ? await llamarApi<SectorApi>(`${API}/sectores/${encodeURIComponent(original)}`, {
          method: 'PUT',
          body: JSON.stringify({ nombre, activo: datos.get('activo') === 'on' }),
        })
      : await llamarApi<SectorApi>(`${API}/sectores`, {
          method: 'POST',
          body: JSON.stringify({ codigo: texto(datos, 'codigo'), nombre }),
        });
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se guardó el sector «${s.nombre}».` };
  } catch (e) {
    return fallo(e, 'No pudimos guardar el sector.');
  }
}

/** Crea (sin `original`) o modifica un objeto del gasto. */
export async function guardarObjeto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const original = texto(datos, 'original');
  const nombre = texto(datos, 'nombre');
  if (nombre.length < 3) return { ok: false, mensaje: 'El nombre debe tener al menos 3 caracteres.' };
  try {
    const o = original
      ? await llamarApi<ObjetoGastoApi>(`${API}/objetos-gasto/${encodeURIComponent(original)}`, {
          method: 'PUT',
          body: JSON.stringify({ nombre, activo: datos.get('activo') === 'on' }),
        })
      : await llamarApi<ObjetoGastoApi>(`${API}/objetos-gasto`, {
          method: 'POST',
          body: JSON.stringify({ prefijo: texto(datos, 'prefijo'), nombre }),
        });
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se guardó el objeto del gasto «${o.nombre}».` };
  } catch (e) {
    return fallo(e, 'No pudimos guardar el objeto del gasto.');
  }
}

/** Crea (sin `original`) o modifica una partida presupuestaria. */
export async function guardarPartida(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const original = texto(datos, 'original');
  const codigo = original || texto(datos, 'codigo');
  const descripcion = texto(datos, 'descripcion');
  if (descripcion.length < 3) return { ok: false, mensaje: 'La descripción debe tener al menos 3 caracteres.' };
  const esGasto = codigo.replace(/\D/g, '').startsWith('2');
  const asignacion = esGasto ? texto(datos, 'asignacion') || null : null;
  const cuerpo = {
    codigo,
    descripcion,
    asignacion,
    sector_codigo: asignacion === 'directa' ? texto(datos, 'sector_codigo') || null : null,
    activo: original ? datos.get('activo') === 'on' : true,
  };
  try {
    const p = await llamarApi<PartidaApi>(
      original ? `${API}/partidas/${encodeURIComponent(original)}` : `${API}/partidas`,
      { method: original ? 'PUT' : 'POST', body: JSON.stringify(cuerpo) },
    );
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se guardó la partida ${p.codigo_formateado}.` };
  } catch (e) {
    return fallo(e, 'No pudimos guardar la partida.');
  }
}

/** Crea (sin `id`) o modifica una cuenta del plan. */
export async function guardarCuenta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const nombre = texto(datos, 'nombre');
  if (nombre.length < 2) return { ok: false, mensaje: 'El nombre de la cuenta debe tener al menos 2 caracteres.' };
  const imputable = datos.get('imputable') === 'si';
  try {
    const c = id
      ? await llamarApi<CuentaApi>(`${API}/cuentas/${encodeURIComponent(id)}`, {
          method: 'PUT',
          body: JSON.stringify({ nombre, imputable, activo: datos.get('activo') === 'on' }),
        })
      : await llamarApi<CuentaApi>(`${API}/cuentas`, {
          method: 'POST',
          body: JSON.stringify({
            codigo: texto(datos, 'codigo'),
            nombre,
            padre_id: texto(datos, 'padre_id') || null,
            imputable,
          }),
        });
    revalidatePath('/contabilidad', 'layout');
    return { ok: true, mensaje: `Se guardó la cuenta ${c.codigo} ${c.nombre}.` };
  } catch (e) {
    return fallo(e, 'No pudimos guardar la cuenta.');
  }
}

export interface EstadoImportacion extends ImportacionApi {
  mensaje: string;
  /** Contenido revisado, para confirmar sin volver a elegir el archivo. */
  contenido: string;
}

const MAXIMO_ARCHIVO = 2 * 1024 * 1024;

/** Revisa la planilla (paso 1) o la importa (paso 2, con `confirmar`). */
export async function importarCuentas(
  _a: EstadoImportacion | null,
  datos: FormData,
): Promise<EstadoImportacion> {
  const vacio = { cuentas: 0, errores: [], importado: false, contenido: '' };
  let contenido = String(datos.get('contenido') ?? '');
  const archivo = datos.get('archivo');
  if (archivo instanceof File && archivo.size > 0) {
    if (archivo.size > MAXIMO_ARCHIVO) return { ...vacio, mensaje: 'El archivo supera 2 MB.' };
    contenido = await archivo.text();
  }
  if (!contenido.trim()) return { ...vacio, mensaje: 'Elegí el archivo CSV con las cuentas.' };
  const confirmar = datos.get('confirmar') === 'si';
  try {
    const r = await llamarApi<ImportacionApi>(`${API}/cuentas/importar`, {
      method: 'POST',
      body: JSON.stringify({ contenido, confirmar }),
    });
    if (r.importado) revalidatePath('/contabilidad', 'layout');
    const mensaje = r.importado
      ? `Se importaron ${r.cuentas} cuentas.`
      : r.errores.length
        ? 'La planilla tiene errores. No se importó ninguna cuenta.'
        : `La planilla está bien: ${r.cuentas} cuentas listas para importar.`;
    return { ...r, mensaje, contenido: r.errores.length || r.importado ? '' : contenido };
  } catch (e) {
    return { ...vacio, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos revisar la planilla.' };
  }
}
