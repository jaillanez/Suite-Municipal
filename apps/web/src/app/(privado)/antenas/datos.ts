import 'server-only';
import { cache } from 'react';

import type { AccesoAntenasApi } from '@/lib/antenas';

import { leer } from '../rentas/datos';

export { leer };

export const ANTENAS = '/api/v1/antenas';

/** Qué puede hacer el usuario en Antenas. Se resuelve una vez por pedido. */
export const accesoAntenas = cache(() => leer<AccesoAntenasApi>(`${ANTENAS}/acceso`, 'No pudimos cargar Antenas.'));
