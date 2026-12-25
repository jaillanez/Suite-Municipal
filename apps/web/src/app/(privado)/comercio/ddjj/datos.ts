import 'server-only';

import type { InicioDdjjApi } from '@/lib/declaraciones';

import { leer } from '../../habilitaciones/datos';

export const DDJJ = '/api/v1/declaraciones';

export const inicioDdjj = () => leer<InicioDdjjApi>(`${DDJJ}/inicio`, 'No pudimos cargar las declaraciones.');
