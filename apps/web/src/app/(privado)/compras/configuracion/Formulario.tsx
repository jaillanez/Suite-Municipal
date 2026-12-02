'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { AccesoComprasApi } from '@/lib/compras';
import type { OficinaApi } from '@/lib/expedientes';

import { Accion } from '../../presupuesto/Accion';
import { configurar } from '../acciones';

export function EditarConfiguracion({ acceso, oficinas }: { acceso: AccesoComprasApi; oficinas: OficinaApi[] }) {
  return (
    <Accion accion={configurar} ocultos={{}} texto="Editar" titulo="Configuración de compras" textoConfirmar="Guardar" variante="principal">
      <label htmlFor="cf-oficina" className="mt-4 block text-sm font-medium">
        Oficina de Compras
      </label>
      <select id="cf-oficina" name="oficina_compras" defaultValue={acceso.oficina_compras} className={CLASE_CAMPO}>
        {oficinas
          .filter((o) => o.activa)
          .map((o) => (
            <option key={o.codigo} value={o.codigo}>
              {o.nombre}
            </option>
          ))}
      </select>
      <p className="mt-1 text-xs text-suave">Quienes integran esta oficina cargan presupuestos y adjudican.</p>
      <label htmlFor="cf-max" className="mt-4 block text-sm font-medium">
        Presupuestos por cuadro comparativo
      </label>
      <input
        id="cf-max"
        name="max_presupuestos"
        type="number"
        min={1}
        max={12}
        required
        defaultValue={acceso.max_presupuestos}
        className={`${CLASE_CAMPO} max-w-32`}
      />
    </Accion>
  );
}
