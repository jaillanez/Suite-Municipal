import 'server-only';
import { cache } from 'react';

import type { AccesoDiarioApi } from '@/lib/diario';

import { leer } from '../tesoreria/datos';

export { leer };

/** Qué puede hacer el usuario en el libro diario. Se resuelve una vez por pedido. */
export const accesoDiario = cache(() =>
  leer<AccesoDiarioApi>('/api/v1/contabilidad/diario/acceso', 'No pudimos cargar el libro diario.'),
);
