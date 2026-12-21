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
      descripcion="El pedido recibe su número al crearlo. Después completás los datos, cargás cada artículo con su cantidad y lo confirmás: queda en el expediente como actuación."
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
      <label htmlFor="ap-just" className="mt-4 block text-sm font-medium">
        Para qué se necesita
      </label>
      <textarea
        id="ap-just"
        name="justificacion"
        maxLength={2000}
        rows={3}
        placeholder="Por ejemplo: insumos para el curso de panadería que empieza en marzo"
        className={CLASE_CAMPO}
      />
      <p className="mt-1 text-xs text-suave">
        El rubro, el valor estimado, la partida y la entrega se completan en el pedido.
      </p>
    </Accion>
  );
}
