import { Suspense } from 'react';

import { Avisos } from './Avisos';
import { accesoPresupuesto } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutPresupuesto({ children }: { children: React.ReactNode }) {
  const resultado = await accesoPresupuesto();
  const participa = resultado.ok && (resultado.acceso.hacienda || resultado.acceso.sectores.length > 0);
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Preparación del presupuesto</h1>
      <p className="mt-1 text-suave">
        Cada sector carga sus necesidades y revisa su proyección; Hacienda controla, consolida y cierra el
        anteproyecto.
      </p>
      {!resultado.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {resultado.mensaje}
        </p>
      ) : !participa ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">Todavía no participás de la preparación del presupuesto.</p>
          <p className="mt-1 text-sm text-suave">
            Si sos responsable de un sector, pedile a Hacienda que te habilite con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Suspense>
            <Pestanas hacienda={resultado.acceso.hacienda} />
          </Suspense>
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
