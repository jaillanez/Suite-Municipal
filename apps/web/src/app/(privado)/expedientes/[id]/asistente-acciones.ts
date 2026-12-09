'use server';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { SugerenciaApi, TipoSugerencia } from '@/lib/asistente';

const API = '/api/v1/asistente';
const ID = /^[0-9a-f-]{36}$/i;

export type RespuestaSugerencia = { ok: true; sugerencia: SugerenciaApi } | { ok: false; mensaje: string };

/** Pide al asistente de IA un resumen o un borrador. No guarda nada en el expediente. */
export async function pedirSugerencia(
  expediente: string,
  tipo: TipoSugerencia,
  instruccion: string,
  destino: string | null,
): Promise<RespuestaSugerencia> {
  if (!ID.test(expediente)) return { ok: false, mensaje: 'El expediente no existe.' };
  try {
    const sugerencia = await llamarApi<SugerenciaApi>(
      `${API}/expedientes/${encodeURIComponent(expediente)}/sugerencias`,
      {
        method: 'POST',
        body: JSON.stringify({ tipo, instruccion: instruccion.trim() || null, destino: destino || null }),
      },
    );
    return { ok: true, sugerencia };
  } catch (e) {
    return {
      ok: false,
      mensaje: e instanceof ErrorApi ? e.message : 'El asistente no pudo responder ahora. Podés escribir el texto vos.',
    };
  }
}

/** Registra qué hizo la persona con el borrador (texto final, o null si lo descartó). Si falla, no
 * se interrumpe a la persona: es solo para las métricas. */
export async function registrarResultado(sugerencia: string, textoFinal: string | null): Promise<void> {
  if (!ID.test(sugerencia)) return;
  try {
    await llamarApi(`${API}/sugerencias/${encodeURIComponent(sugerencia)}/resultado`, {
      method: 'POST',
      body: JSON.stringify({ texto_final: textoFinal }),
    });
  } catch {
    // Sin efecto para la persona.
  }
}
