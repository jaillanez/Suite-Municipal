'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi, type ParametroApi } from '@/lib/api';

export interface EstadoFormulario {
  ok: boolean;
  mensaje: string;
  /** Lo que escribió el usuario, para no borrárselo si hay un error. */
  valor?: string;
}

export async function guardarParametro(
  _anterior: EstadoFormulario | null,
  datos: FormData,
): Promise<EstadoFormulario> {
  const clave = String(datos.get('clave') ?? '');
  const valor = String(datos.get('valor') ?? '');
  if (!valor.trim()) return { ok: false, mensaje: 'El valor es obligatorio.', valor };
  try {
    const p = await llamarApi<ParametroApi>(`/api/v1/configuracion/parametros/${encodeURIComponent(clave)}`, {
      method: 'PUT',
      body: JSON.stringify({ valor }),
    });
    revalidatePath('/configuracion');
    return { ok: true, mensaje: `Se guardó «${p.etiqueta}».` };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar el cambio.';
    return { ok: false, mensaje, valor };
  }
}
