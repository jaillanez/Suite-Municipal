'use server';

import { ErrorApi, llamarApi } from '@/lib/api';

import { archivosDesdeFormulario, cuerpoSolicitud } from './habilitaciones';

export interface EstadoEnvio {
  ok: boolean;
  mensaje: string;
}

const ERROR_GENERICO = 'No pudimos enviar la solicitud. Intentá de nuevo en unos minutos.';
const PUB = '/api/v1/publico/habilitaciones';

async function enviar(f: () => Promise<{ mensaje: string }>): Promise<EstadoEnvio> {
  try {
    return { ok: true, mensaje: (await f()).mensaje };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : ERROR_GENERICO };
  }
}

/** Formulario público: presenta la solicitud de habilitación. */
export async function presentarSolicitud(datos: FormData): Promise<EstadoEnvio> {
  return enviar(async () =>
    llamarApi<{ mensaje: string }>(
      `${PUB}/solicitud`,
      { method: 'POST', body: JSON.stringify(await cuerpoSolicitud(datos)) },
      false,
    ),
  );
}

/** Seguimiento: el titular adjunta lo que le pidieron. */
export async function completarSolicitud(token: string, datos: FormData): Promise<EstadoEnvio> {
  return enviar(async () => {
    const archivos = await archivosDesdeFormulario(datos);
    if (archivos.length === 0) throw new ErrorApi(422, 'Adjuntá al menos un archivo.');
    return llamarApi<{ mensaje: string }>(
      `${PUB}/seguimiento/${encodeURIComponent(token)}/archivos`,
      { method: 'POST', body: JSON.stringify({ archivos }) },
      false,
    );
  });
}

/** Carga manual desde el área (con sesión): una solicitud que llegó en papel. */
export async function cargarSolicitudManual(datos: FormData): Promise<EstadoEnvio & { id?: string }> {
  try {
    const r = await llamarApi<{ id: string; numero: string }>('/api/v1/habilitaciones/solicitudes', {
      method: 'POST',
      body: JSON.stringify(await cuerpoSolicitud(datos)),
    });
    return { ok: true, mensaje: `Solicitud ${r.numero} cargada. El titular recibe el enlace por correo.`, id: r.id };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : ERROR_GENERICO };
  }
}
