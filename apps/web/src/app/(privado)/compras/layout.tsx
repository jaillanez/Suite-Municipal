import { Avisos } from '../presupuesto/Avisos';
import { accesoCompras } from './datos';
import { Pestanas } from './Pestanas';

export default async function LayoutCompras({ children }: { children: React.ReactNode }) {
  const resultado = await accesoCompras();
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Compras</h1>
      <p className="mt-1 text-suave">
        La oficina que pide arma el pedido en su expediente; Compras carga los presupuestos en el cuadro comparativo y
        adjudica cada artículo al menor precio.
      </p>
      {!resultado.ok ? (
        <p role="alert" className="mt-5 rounded-md border border-borde bg-white p-4 text-error">
          {resultado.mensaje}
        </p>
      ) : !resultado.acceso.participa ? (
        <div className="mt-5 rounded-md border border-borde bg-white p-4">
          <p className="font-medium">Todavía no integrás ninguna oficina.</p>
          <p className="mt-1 text-sm text-suave">
            Los pedidos se arman desde el expediente de tu oficina. Pedile a Mesa de Entradas que te agregue con el
            correo con el que ingresás.
          </p>
        </div>
      ) : (
        <Avisos>
          <Pestanas configura={resultado.acceso.configura} />
          <div className="mt-5">{children}</div>
        </Avisos>
      )}
    </div>
  );
}
