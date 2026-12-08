import { Avisos } from '../presupuesto/Avisos';
import { accesoHabilitaciones } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutHabilitaciones({ children }: { children: React.ReactNode }) {
  const acceso = await accesoHabilitaciones();
  return (
    <div className="mx-auto max-w-6xl">
      <div className="print:hidden">
        <h1 className="text-2xl font-semibold">Habilitaciones comerciales</h1>
        <p className="mt-1 text-suave">
          Solicitudes de habilitación, provisoria, inspección, definitiva y decreto. Las rutas de inspección siguen en
          suite-tarjeta: acá se carga el resultado.
        </p>
      </div>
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
