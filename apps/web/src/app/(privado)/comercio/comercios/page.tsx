import type { Metadata } from 'next';
import Link from 'next/link';

import { buscarComercios } from '../../rentas/acciones';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { accesoRentas } from '../../rentas/datos';
import { ListaComercios } from '../BuscarEn';

export const metadata: Metadata = { title: 'Comercios · Comercio' };

export default async function ListaDeComercios() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_registro) return null;
  const r = await buscarComercios('');
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  return (
    <div className="space-y-5">
      {acceso.datos.edita_comercios && (
        <p className="text-sm">
          Para cargar uno nuevo, abrí la ficha de su dueño en{' '}
          <Link href="/comercio/propietarios" className="text-marca-700 underline">
            Propietarios
          </Link>
          .
        </p>
      )}
      <ListaComercios inicial={r.datos} />
    </div>
  );
}
