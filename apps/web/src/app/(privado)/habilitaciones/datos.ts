import 'server-only';
import { cache } from 'react';

import type { AccesoHabilitacionesApi } from '@/lib/habilitaciones';

import { leer } from '../flota/datos';

export { leer };

/** Qué puede hacer el usuario en Habilitaciones. Se resuelve una vez por pedido. */
export const accesoHabilitaciones = cache(() =>
  leer<AccesoHabilitacionesApi>('/api/v1/habilitaciones/acceso', 'No pudimos cargar Habilitaciones.'),
);
