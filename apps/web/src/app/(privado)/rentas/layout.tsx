import { Avisos } from '../presupuesto/Avisos';
import { accesoRentas } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutRentas({ children }: { children: React.ReactNode }) {
  const acceso = await accesoRentas();
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Rentas</h1>
      <p className="mt-1 text-suave">
        Valores de la Ordenanza Tributaria Anual (OTA) y calculadora para saber cuánto corresponde pagar. Las boletas
        se siguen emitiendo en el sistema actual de Rentas.
      </p>
      {!acceso.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {acceso.mensaje}
        </p>
      ) : !acceso.datos.ve ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">No tenés acceso a Rentas.</p>
          <p className="mt-1 text-sm text-suave">
            La usan la oficina de Rentas y las oficinas que un administrador habilite para consultarla. Si tendrías que
            tenerlo, pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas />
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
