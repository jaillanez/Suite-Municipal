'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi } from '@/lib/api';
import { cuerpoDeclaracion, DatoInvalido, papelParaEnviar, PASOS_DDJJ, type ParteDdjj } from '@/lib/declaraciones';
import { archivosDesdeFormulario } from '@/lib/habilitaciones';
import type { EstadoEnvio } from '@/lib/habilitaciones-acciones';
import { llamarPortal } from '@/lib/portal/api';

export type Envio = EstadoEnvio & { ir?: string };

async function intentar(f: () => Promise<Omit<Envio, 'ok'>>): Promise<Envio> {
  try {
    const r = await f();
    revalidatePath('/mi-cuenta', 'layout');
    return { ok: true, ...r };
  } catch (e) {
    const claro = e instanceof ErrorApi || e instanceof DatoInvalido;
    return { ok: false, mensaje: claro ? e.message : 'No pudimos guardar. Intentá de nuevo en unos minutos.' };
  }
}

const ruta = (id: string) => `/declaraciones/${encodeURIComponent(id)}`;

export async function completarMiSolicitud(id: string, datos: FormData): Promise<EstadoEnvio> {
  return intentar(async () => {
    const archivos = await archivosDesdeFormulario(datos);
    if (archivos.length === 0) throw new DatoInvalido('Adjuntá al menos un archivo.');
    return llamarPortal<{ mensaje: string }>(`/solicitudes/${encodeURIComponent(id)}/archivos`, {
      method: 'POST',
      body: JSON.stringify({ archivos }),
    });
  });
}

export async function empezarDeclaracion(ejercicio: number, datos: FormData): Promise<Envio> {
  return intentar(async () => {
    const { id } = await llamarPortal<{ id: string }>('/declaraciones', {
      method: 'POST',
      body: JSON.stringify({ ...cuerpoDeclaracion(datos), ejercicio }),
    });
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${id}?paso=declarado` };
  });
}

/** Guarda un paso y manda al siguiente. */
export async function guardarPaso(id: string, parte: ParteDdjj, datos: FormData): Promise<Envio> {
  return intentar(async () => {
    const cuerpo = JSON.stringify({ ...cuerpoDeclaracion(datos), parte });
    await llamarPortal(ruta(id), { method: 'PUT', body: cuerpo });
    const siguiente = PASOS_DDJJ[PASOS_DDJJ.findIndex((p) => p.clave === parte) + 1]!;
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${encodeURIComponent(id)}?paso=${siguiente.clave}` };
  });
}

export async function subirPapel(id: string, papel: string, datos: FormData): Promise<Envio> {
  return intentar(async () => {
    const archivo = datos.get('archivo');
    if (!(archivo instanceof File) || archivo.size === 0) throw new DatoInvalido('Elegí un archivo.');
    await llamarPortal(`${ruta(id)}/archivos`, {
      method: 'POST',
      body: JSON.stringify(await papelParaEnviar(papel, archivo)),
    });
    return { mensaje: '' };
  });
}

export async function presentarDeclaracion(id: string): Promise<Envio> {
  return intentar(async () => {
    const r = await llamarPortal<{ numero: string }>(`${ruta(id)}/presentar`, { method: 'POST' });
    return { mensaje: `Declaración ${r.numero} presentada.` };
  });
}

export async function rectificarDeclaracion(id: string): Promise<Envio> {
  return intentar(async () => {
    const r = await llamarPortal<{ id: string }>(`${ruta(id)}/rectificar`, { method: 'POST' });
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${r.id}?paso=declarado` };
  });
}
