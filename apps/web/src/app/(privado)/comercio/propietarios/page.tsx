import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL } from '@/lib/clases';

import { buscarPropietarios } from '../../rentas/acciones';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { accesoRentas } from '../../rentas/datos';
import { ListaPropietarios } from '../BuscarEn';

export const metadata: Metadata = { title: 'Propietarios · Comercio' };

export default async function Propietarios() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_registro) return null;
  const r = await buscarPropietarios('');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  return (
    <div className="space-y-5">
      {acceso.datos.edita_contribuyentes && (
        <Link href="/comercio/contribuyentes/personas/nueva" className={`${CLASE_BOTON_PRINCIPAL} inline-block`}>
          Nuevo propietario
        </Link>
      )}
      <ListaPropietarios inicial={r.datos} />
    </div>
  );
}
