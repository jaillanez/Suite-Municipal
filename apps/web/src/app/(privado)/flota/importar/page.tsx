import type { Metadata } from 'next';

import { accesoFlota } from '../datos';
import { Importador } from './Importador';

export const metadata: Metadata = { title: 'Importar planillas · Flota' };

export default async function Importar() {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  if (!acceso.datos.opera) {
    return (
      <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
        Importar planillas lo hace la oficina de Flota o un administrador.
      </p>
    );
  }
  return (
    <div className="space-y-5">
      <Importador
        tipo="patrimonial"
        titulo="Planilla patrimonial"
        descripcion="El listado de vehículos de Patrimonio. Crea borradores de las unidades nuevas y completa datos vacíos de las que ya están (nunca pisa lo confirmado a mano). Los borradores se confirman en «Borradores»."
      />
      <Importador
        tipo="poliza"
        titulo="Póliza del seguro"
        descripcion="El listado de vehículos asegurados. Reemplaza la póliza anterior y, si en Configuración está activado, completa marca, modelo, año, motor y chasis vacíos de las unidades con la misma patente."
      />
    </div>
  );
}
