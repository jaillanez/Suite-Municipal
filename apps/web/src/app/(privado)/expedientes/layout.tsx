import { Avisos } from '../presupuesto/Avisos';
import { accesoExpedientes } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutExpedientes({ children }: { children: React.ReactNode }) {
  const resultado = await accesoExpedientes();
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Expedientes</h1>
      <p className="mt-1 text-suave">
        Cada oficina agrega sus actuaciones, que se folian en orden, y da pase a la siguiente. La oficina que lo
        recibe lo confirma.
      </p>
      {!resultado.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {resultado.mensaje}
        </p>
      ) : !resultado.acceso.participa ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">Todavía no integrás ninguna oficina de expedientes.</p>
          <p className="mt-1 text-sm text-suave">
            Pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas gestiona={resultado.acceso.gestiona} />
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
