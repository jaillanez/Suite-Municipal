import { redirect } from 'next/navigation';

import { ProveedorMapa } from '@/components/Mapa';
import { config } from '@/lib/config';

import { accesoHabilitaciones } from '../habilitaciones/datos';
import { Avisos } from '../presupuesto/Avisos';
import { accesoRentas } from '../rentas/datos';
import { accesoInspector } from './datos';
import { Encabezado } from './Encabezado';

export default async function LayoutComercio({ children }: { children: React.ReactNode }) {
  const [registro, habilitaciones] = await Promise.all([accesoRentas(), accesoHabilitaciones()]);
  const ve = (registro.ok && registro.datos.ve_registro) || (habilitaciones.ok && habilitaciones.datos.ve);
  // Un inspector que no es de la oficina solo tiene su ruta.
  if (!ve && registro.ok && habilitaciones.ok && (await accesoInspector())) redirect('/inspector');
  return (
    <div className="mx-auto max-w-6xl">
      <Encabezado />
      {ve ? (
        <ProveedorMapa imagenes={config.mapaImagenes}>
          <Avisos>
            <div className="mt-5">{children}</div>
          </Avisos>
        </ProveedorMapa>
      ) : (
        registro.ok &&
        habilitaciones.ok && (
          <div className="mt-5 rounded-md border border-borde bg-white p-4">
            <p className="font-medium">No tenés acceso a Comercio.</p>
            <p className="mt-1 text-sm text-suave">
              Si tendrías que tenerlo, pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que
              ingresás.
            </p>
          </div>
        )
      )}
    </div>
  );
}
