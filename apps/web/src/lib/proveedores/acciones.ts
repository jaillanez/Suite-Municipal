'use server';

import { ErrorApi, llamarApi } from '@/lib/api';

import { cuerpoDesdeFormulario } from './formulario';

export interface EstadoEnvio {
  ok: boolean;
  mensaje: string;
}

const ERROR_GENERICO = 'No pudimos enviar la solicitud. Intentá de nuevo en unos minutos.';

/** Presenta la inscripción (sin token) o la corrección de una inscripción observada (con token). */
export async function enviarInscripcion(token: string | null, datos: FormData): Promise<EstadoEnvio> {
  try {
    const cuerpo = await cuerpoDesdeFormulario(datos);
    const ruta = token
      ? `/api/v1/publico/proveedores/seguimiento/${encodeURIComponent(token)}`
      : '/api/v1/publico/proveedores/inscripcion';
    const r = await llamarApi<{ mensaje: string }>(
      ruta,
      { method: token ? 'PUT' : 'POST', body: JSON.stringify(cuerpo) },
      false,
    );
    return { ok: true, mensaje: r.mensaje };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : ERROR_GENERICO };
  }
}
