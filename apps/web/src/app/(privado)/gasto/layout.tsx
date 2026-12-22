import { Avisos } from '../presupuesto/Avisos';
import { accesoGasto } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutGasto({ children }: { children: React.ReactNode }) {
  const resultado = await accesoGasto();
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Autorización del gasto</h1>
      <p className="mt-1 text-suave">
        Después de la adjudicación: imputación preventiva de Contaduría, factibilidad financiera de Hacienda,
        intervención de Auditoría, dictamen de Asesoría Letrada y decreto. Cada paso se hace desde el pedido de compra,
        con el expediente en la oficina que corresponde.
      </p>
      {!resultado.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {resultado.mensaje}
        </p>
      ) : !resultado.acceso.participa ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">Todavía no integrás ninguna oficina.</p>
          <p className="mt-1 text-sm text-suave">
            Pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas
            configuracion={
              resultado.acceso.configura ||
              resultado.acceso.es_contaduria ||
              resultado.acceso.es_auditoria ||
              resultado.acceso.es_compras
            }
          />
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
