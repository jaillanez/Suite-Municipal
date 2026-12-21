'use server';

import { ErrorApi, llamarApi } from '@/lib/api';
import { condicionesDeFormulario, preciosDeFormulario } from '@/lib/compras';

export interface EstadoEnvio {
  ok: boolean;
  mensaje: string;
}

async function enviar(token: string, sufijo: string, metodo: string, cuerpo: unknown): Promise<EstadoEnvio> {
  try {
    const r = await llamarApi<{ mensaje: string }>(
      `/api/v1/publico/cotizaciones/${encodeURIComponent(token)}${sufijo}`,
      { method: metodo, body: JSON.stringify(cuerpo) },
      false,
    );
    return { ok: true, mensaje: r.mensaje };
  } catch (e) {
    return {
      ok: false,
      mensaje: e instanceof ErrorApi ? e.message : 'No pudimos enviarlo. Intentá de nuevo en unos minutos.',
    };
  }
}

export async function presentarPresupuesto(token: string, datos: FormData): Promise<EstadoEnvio> {
  return enviar(token, '', 'PUT', {
    precios: preciosDeFormulario(datos),
    ...(await condicionesDeFormulario(datos)),
  });
}

export async function avisarNoCotiza(token: string, datos: FormData): Promise<EstadoEnvio> {
  return enviar(token, '/no-cotiza', 'POST', { motivo: String(datos.get('motivo') ?? '').trim() });
}
