import 'server-only';

import type { DatosContribuyenteApi, FichaPersonaApi, PorUnirApi, RegistroApi } from '@/lib/rentas';

import { leer } from '../../../datos';

const SIN_NOMBRE = 'Sin nombre cargado';

/** La ficha y lo que cargó Rentas de una persona o empresa. */
export async function leerPersona(id: string) {
  const url = `/api/v1/rentas/contribuyentes/personas/${encodeURIComponent(id)}`;
  return Promise.all([
    leer<FichaPersonaApi>(url, 'No pudimos cargar la ficha.'),
    leer<RegistroApi<DatosContribuyenteApi> & { por_unir: PorUnirApi[] }>(
      `${url}/registro`,
      'No pudimos cargar los datos del contribuyente.',
    ),
  ]);
}

/** El nombre que ya se conoce, si hay alguno. */
export const nombreConocido = (f: FichaPersonaApi) => (f.nombre === SIN_NOMBRE ? '' : f.nombre);
