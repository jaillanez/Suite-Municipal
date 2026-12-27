import { ProveedorMapa } from '@/components/Mapa';
import { config } from '@/lib/config';

import { AvisosDePantalla } from './AvisosDePantalla';
import { accesoAntenas } from './datos';
import { Secciones } from './Secciones';

export default async function LayoutAntenas({ children }: { children: React.ReactNode }) {
  const a = await accesoAntenas();
  const ve = a.ok && a.datos.ve;
  return (
    <div className="mx-auto max-w-6xl">
      <div className="print:hidden">
        <h1 className="text-2xl font-semibold">Antenas</h1>
        {ve && <Secciones emite={a.datos.emite} configura={a.datos.configura} />}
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
