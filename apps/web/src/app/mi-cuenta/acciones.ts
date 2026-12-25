'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi } from '@/lib/api';
import { cuerpoDeclaracion, DatoInvalido, papelParaEnviar } from '@/lib/declaraciones';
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
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${id}` };
  });
}

export async function corregirDeclaracion(id: string, datos: FormData): Promise<Envio> {
  return intentar(async () => {
    await llamarPortal(ruta(id), { method: 'PUT', body: JSON.stringify(cuerpoDeclaracion(datos)) });
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${encodeURIComponent(id)}` };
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
    return { mensaje: '', ir: `/mi-cuenta/declaraciones/${r.id}/datos` };
  });
}
