import { Encabezado } from '../comercio/Encabezado';
import { Avisos } from '../presupuesto/Avisos';
import { accesoHabilitaciones } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutHabilitaciones({ children }: { children: React.ReactNode }) {
  const acceso = await accesoHabilitaciones();
  return (
    <div className="mx-auto max-w-6xl">
      <Encabezado />
      {!acceso.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {acceso.mensaje}
        </p>
      ) : !acceso.datos.ve ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">No tenés acceso a Habilitaciones.</p>
          <p className="mt-1 text-sm text-suave">
            Habilitaciones la usan la oficina de Comercio y las oficinas que un administrador habilite para consultarla.
            Si tendrías que tenerlo, pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que
            ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas opera={acceso.datos.opera} />
          <div className="mt-5 print:mt-0">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
