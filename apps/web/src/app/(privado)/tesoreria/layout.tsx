import { Avisos } from '../presupuesto/Avisos';
import { accesoTesoreria } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutTesoreria({ children }: { children: React.ReactNode }) {
  const resultado = await accesoTesoreria();
  return (
    <div className="mx-auto max-w-6xl">
      <div className="print:hidden">
        <h1 className="text-2xl font-semibold">Tesorería</h1>
        <p className="mt-1 text-suave">
          Órdenes de pago (Contaduría, Auditoría y el pago de Tesorería, desde el pedido de compra), caja de cobros,
          libro banco de cada cuenta del municipio y conciliación con el extracto del banco.
        </p>
      </div>
      {!resultado.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {resultado.mensaje}
        </p>
      ) : !resultado.acceso.participa && !resultado.acceso.configura ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">Todavía no integrás ninguna oficina.</p>
          <p className="mt-1 text-sm text-suave">
            Pedile a Mesa de Entradas que te agregue a tu oficina con el correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas
            fondos={resultado.acceso.administra || resultado.acceso.es_contaduria || resultado.acceso.es_auditoria}
            retenciones={resultado.acceso.ve_retenciones}
            configuracion={resultado.acceso.administra || resultado.acceso.es_contaduria}
          />
          <div className="mt-5 print:mt-0">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
