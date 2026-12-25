import 'server-only';
import { cache } from 'react';

import { leer } from '../habilitaciones/datos';

/** Si quien ingresó es inspector: tiene su propia pantalla para el celular. */
export const accesoInspector = cache(async () => {
  const r = await leer<{ es_inspector: boolean }>('/api/v1/inspector/yo', 'No pudimos cargar tu usuario.');
  return r.ok && r.datos.es_inspector;
});
