import 'server-only';

import { llamarApi, type MunicipioApi } from './api';

/** Nombre y provincia para mostrar. Si la API no responde, devuelve null y la página sigue. */
export async function datosMunicipio(): Promise<{ nombre: string; provincia: string } | null> {
  try {
    const datos = await llamarApi<MunicipioApi>('/api/v1/publico/municipio', {}, false);
    if (!datos.municipio_nombre) return null;
    return { nombre: datos.municipio_nombre, provincia: datos.municipio_provincia ?? '' };
  } catch {
    return null;
  }
}
