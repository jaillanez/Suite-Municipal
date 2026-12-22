'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import { DATOS_PEDIDO, type AccesoComprasApi } from '@/lib/compras';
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
      <label htmlFor="cf-repetidos" className="mt-4 block text-sm font-medium">
        Avisar si la misma oficina pidió lo mismo en los últimos… días{' '}
        <span className="font-normal text-suave">(vacío = no avisar)</span>
      </label>
      <input
        id="cf-repetidos"
        name="dias_repetidos"
        type="number"
        min={1}
        max={365}
        defaultValue={acceso.dias_repetidos ?? ''}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <p className="mt-1 text-xs text-suave">
        Mira los pedidos del mismo rubro o con algún artículo igual. Solo avisa: no impide comprar.
      </p>
      <label htmlFor="cf-suba" className="mt-4 block text-sm font-medium">
        Avisar si un precio sube más de… % sobre el último pagado{' '}
        <span className="font-normal text-suave">(vacío = no avisar)</span>
      </label>
      <input
        id="cf-suba"
        name="aviso_suba_pct"
        type="number"
        min={1}
        max={1000}
        defaultValue={acceso.aviso_suba_pct ?? ''}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <p className="mt-1 text-xs text-suave">Solo avisa: no impide cargar el presupuesto ni adjudicar.</p>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Datos obligatorios para confirmar un pedido</legend>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {DATOS_PEDIDO.map((d) => (
            <label key={d.valor} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                name="obligatorio"
                value={d.valor}
                defaultChecked={acceso.datos_obligatorios.includes(d.valor)}
              />
              {d.etiqueta}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Pedidos de precios</legend>
        <label className="mt-2 flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            name="invitar_por_correo"
            value="si"
            defaultChecked={acceso.invitar_por_correo}
            className="mt-1"
          />
          <span>
            Permitir que Compras los mande por correo a los proveedores
            <span className="block text-xs text-suave">
              Son correos reales a la dirección que cada proveedor tiene en el registro. Apagado, Compras copia el enlace
              o imprime el pedido.
            </span>
          </span>
        </label>
      </fieldset>
    </Accion>
  );
}
