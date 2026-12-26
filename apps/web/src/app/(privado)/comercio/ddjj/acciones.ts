'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  cuerpoDeclaracion,
  DatoInvalido,
  papelParaEnviar,
  type BandejaDdjjApi,
  type FiltrosDdjj,
} from '@/lib/declaraciones';
import type { EstadoAccion } from '@/lib/presupuesto';

import type { Lectura } from '../acciones';

const DDJJ = '/api/v1/declaraciones';
const texto = (datos: FormData, campo: string) => String(datos.get(campo) ?? '').trim();

const mensajeDe = (e: unknown) =>
  e instanceof ErrorApi || e instanceof DatoInvalido
    ? e.message
    : 'No pudimos completar la operación. Intentá de nuevo en unos minutos.';

export async function buscarDeclaraciones({ anio, estado, q, pagina }: FiltrosDdjj): Promise<Lectura<BandejaDdjjApi>> {
  try {
    const datos = await llamarApi<BandejaDdjjApi>(`${DDJJ}/buscar`, {
      method: 'POST',
      body: JSON.stringify({ ejercicio: anio, estado: estado || null, q, pagina }),
    });
    return { ok: true, datos };
  } catch (e) {
    return { ok: false, mensaje: mensajeDe(e) };
  }
}

async function guardar(ruta: string, metodo: string, cuerpo: unknown, exito: string): Promise<EstadoAccion> {
  try {
    await llamarApi(`${DDJJ}${ruta}`, { method: metodo, body: JSON.stringify(cuerpo) });
  } catch (e) {
    return { ok: false, mensaje: mensajeDe(e) };
  }
  revalidatePath('/comercio/ddjj', 'layout');
  return { ok: true, mensaje: exito };
}

const ficha = (datos: FormData) => `/${encodeURIComponent(texto(datos, 'id'))}`;

export async function anotarArca(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cuerpo = { resultado: texto(datos, 'resultado'), detalle: texto(datos, 'detalle') };
  return guardar(`${ficha(datos)}/arca`, 'POST', cuerpo, 'Comparación guardada.');
}

export async function devolver(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const estado = texto(datos, 'estado');
  return guardar(
    `${ficha(datos)}/devolver`,
    'POST',
    { estado, motivo: texto(datos, 'observacion') },
    estado === 'OBSERVADA' ? 'Quedó para que el comercio la corrija.' : 'Declaración rechazada.',
  );
}

export async function aceptar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(
    `${ficha(datos)}/aceptar`,
    'POST',
    { zona: texto(datos, 'zona'), comercio_id: texto(datos, 'comercio') || null },
    'Declaración aceptada.',
  );
}

export async function reabrir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return guardar(`${ficha(datos)}/reabrir`, 'POST', { motivo: texto(datos, 'observacion') }, 'Volvió a revisión.');
}

export async function guardarEjercicio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  if (!/^\d{4}$/.test(anio)) return { ok: false, mensaje: 'Escribí el año, por ejemplo 2028.' };
  if (!texto(datos, 'vence_el')) return { ok: false, mensaje: 'Escribí la fecha de vencimiento.' };
  if (!texto(datos, 'abre_el')) return { ok: false, mensaje: 'Escribí desde qué día se puede presentar.' };
  return guardar(
    `/ejercicios/${anio}`,
    'PUT',
    {
      vence_el: texto(datos, 'vence_el'),
      abierta: datos.get('abierta') === 'on',
      abre_el: texto(datos, 'abre_el'),
      iva_obligatoria: datos.get('iva_obligatoria') === 'on',
      sin_iva: texto(datos, 'sin_iva') === 'si',
    },
    'Cambios guardados.',
  );
}

export async function cargarEnPapel(datos: FormData): Promise<EstadoAccion & { id?: string }> {
  try {
    const archivos = [];
    for (const [clave, valor] of datos.entries()) {
      if (!clave.startsWith('papel:') || !(valor instanceof File) || valor.size === 0) continue;
      archivos.push(await papelParaEnviar(clave.slice('papel:'.length), valor));
    }
    const recibida = texto(datos, 'recibida_el');
    if (!recibida) throw new DatoInvalido('Escribí el día en que la trajeron.');
    const { id } = await llamarApi<{ id: string }>(DDJJ, {
      method: 'POST',
      body: JSON.stringify({
        ...cuerpoDeclaracion(datos),
        ejercicio: Number(texto(datos, 'ejercicio')),
        recibida_el: recibida,
        archivos,
      }),
    });
    revalidatePath('/comercio/ddjj', 'layout');
    return { ok: true, mensaje: 'Declaración cargada.', id };
  } catch (e) {
    return { ok: false, mensaje: mensajeDe(e) };
  }
}
