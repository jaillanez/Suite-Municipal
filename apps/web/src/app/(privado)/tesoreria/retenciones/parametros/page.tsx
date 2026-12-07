import type { Metadata } from 'next';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { TipoRetencionApi } from '@/lib/tesoreria';

import { accesoTesoreria } from '../../datos';
import { ListaRetenciones } from '../../ListaRetenciones';
import { Subsecciones } from '../Subsecciones';

export const metadata: Metadata = { title: 'Parámetros de retenciones' };

export default async function Parametros() {
  const resultado = await accesoTesoreria();
  if (!resultado.ok) return null;
  const { acceso } = resultado;
  if (!acceso.ve_retenciones) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores.
      </p>
    );
  }
  let tipos: TipoRetencionApi[] | null = null;
  try {
    tipos = await llamarApi<TipoRetencionApi[]>('/api/v1/tesoreria/retenciones/tipos');
  } catch (e) {
    if (!(e instanceof ErrorApi)) throw e;
  }
  return (
    <div className="space-y-5">
      <Subsecciones actual="parametros" />
      <ListaRetenciones tipos={tipos} acceso={acceso} />
    </div>
  );
}
