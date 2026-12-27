import { redirect } from 'next/navigation';

import { accesoAntenas } from '../antenas/datos';
import { Avisos } from '../presupuesto/Avisos';
import { accesoRentas } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutRentas({ children }: { children: React.ReactNode }) {
  const [acceso, antenas] = await Promise.all([accesoRentas(), accesoAntenas()]);
  const veAntenas = antenas.ok && antenas.datos.ve;
  // Una oficina que solo se ocupa de Antenas entra por Rentas y va directo a lo suyo.
  if (acceso.ok && !acceso.datos.ve && veAntenas) redirect('/antenas');
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold print:hidden">Rentas</h1>
      <p className="mt-1 text-suave print:hidden">
        Valores de la Ordenanza Tributaria Anual (OTA), calculadora y liquidación de aranceles. Las boletas de inmuebles y
        comercio se siguen emitiendo en el sistema actual de Rentas.
      </p>
      {!acceso.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {acceso.mensaje}
        </p>
      ) : !acceso.datos.ve ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">No tenés acceso a Rentas.</p>
          <p className="mt-1 text-sm text-suave">
            La usan la oficina de Rentas y las oficinas que un administrador habilite para consultar o para liquidar sus aranceles. Si tendrías que
            tenerlo, pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas contribuyentes={acceso.datos.ve_contribuyentes} antenas={veAntenas} />
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
