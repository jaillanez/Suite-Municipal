'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi } from '@/lib/expedientes';

import { crearPedido } from '../../compras/acciones';
import { Accion } from '../../presupuesto/Accion';

/** La oficina que tiene el expediente arma el pedido de compra (uno por expediente). */
export function ArmarPedido({
  expediente,
  oficinaActual,
  oficinas,
}: {
  expediente: string;
  oficinaActual: string;
  oficinas: OficinaApi[];
}) {
  return (
    <Accion
      accion={crearPedido}
      ocultos={{ expediente }}
      texto="Armar pedido"
      titulo="Armar el pedido de compra"
      descripcion="El pedido recibe su número al crearlo. Después cargás cada artículo con su cantidad y lo confirmás: queda en el expediente como actuación."
      textoConfirmar="Crear pedido"
      variante="principal"
    >
      <label htmlFor="ap-destino" className="mt-4 block text-sm font-medium">
        Destino (para quién es lo que se compra)
      </label>
      <select id="ap-destino" name="oficina_destino" defaultValue={oficinaActual} className={CLASE_CAMPO}>
        {oficinas
          .filter((o) => o.activa)
          .map((o) => (
            <option key={o.codigo} value={o.codigo}>
              {o.nombre}
            </option>
          ))}
      </select>
      <label htmlFor="ap-obs" className="mt-4 block text-sm font-medium">
        Observaciones <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea id="ap-obs" name="observaciones" maxLength={2000} rows={3} className={CLASE_CAMPO} />
    </Accion>
  );
}
