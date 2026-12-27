import { ProveedorMapa } from '@/components/Mapa';
import { config } from '@/lib/config';

import { AvisosDePantalla } from './AvisosDePantalla';
import { accesoRentas } from '../rentas/datos';
import { Pestanas } from '../rentas/Pestanas';
import { accesoAntenas } from './datos';
import { Secciones } from './Secciones';

/** Es una sección de Rentas. La empresa que inspecciona no entra a Rentas: ve solo Antenas. */
export default async function LayoutAntenas({ children }: { children: React.ReactNode }) {
  const [a, rentas] = await Promise.all([accesoAntenas(), accesoRentas()]);
  const ve = a.ok && a.datos.ve;
  const enRentas = rentas.ok && rentas.datos.ve;
  return (
    <div className="mx-auto max-w-6xl">
      <div className="print:hidden">
        {enRentas ? (
          <>
            <h1 className="text-2xl font-semibold max-sm:hidden">Rentas</h1>
            <div className="max-sm:hidden">
              <Pestanas contribuyentes={rentas.datos.ve_contribuyentes} antenas={ve} />
            </div>
          </>
        ) : (
          <h1 className="text-2xl font-semibold">Antenas</h1>
        )}
        {ve && <Secciones emite={a.datos.emite} configura={a.datos.configura} titulo={enRentas} />}
      </div>
      {!a.ok && (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {a.mensaje}
        </p>
      )}
      {a.ok && !ve && (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">No tenés acceso a Antenas.</p>
          <p className="mt-1 text-sm text-suave">
            Si tendrías que tenerlo, pedile a un administrador que elija a tu oficina en la configuración de Antenas.
          </p>
        </div>
      )}
      {ve && (
        <ProveedorMapa imagenes={config.mapaImagenes}>
          <AvisosDePantalla>
            <div className="mt-5 print:mt-0">{children}</div>
          </AvisosDePantalla>
        </ProveedorMapa>
      )}
    </div>
  );
}
