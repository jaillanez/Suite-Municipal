'use client';

import { useActionState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/components/Modal';
import type { ConfiguracionAsistenteApi } from '@/lib/asistente';

import { guardarAsistente, type EstadoDocumento } from './acciones';

/** Interruptor, oficinas, tope de gasto, precios y aviso de expedientes parados. */
export function FormularioAsistente({
  cfg,
  oficinas,
}: {
  cfg: ConfiguracionAsistenteApi;
  oficinas: { codigo: string; nombre: string }[];
}) {
  const [estado, accion, guardando] = useActionState<EstadoDocumento | null, FormData>(guardarAsistente, null);
  return (
    <form action={accion} className="space-y-4 px-4 py-4">
      <label className="flex items-start gap-2">
        <input type="checkbox" name="activo" defaultChecked={cfg.activo} className="mt-1" />
        <span>
          <span className="font-medium">Asistente encendido</span>
          <span className="block text-sm text-suave">
            Apagado, nadie puede pedir resúmenes ni borradores y no se envía nada al servicio de IA.
          </span>
        </span>
      </label>

      <label className="flex items-start gap-2">
        <input type="checkbox" name="leer_adjuntos" defaultChecked={cfg.leer_adjuntos} className="mt-1" />
        <span>
          <span className="font-medium">Leer el texto de los PDF adjuntos</span>
          <span className="block text-sm text-suave">
            Encendido, el asistente también manda el texto de los PDF del expediente (con DNI, CUIL, correos, teléfonos y
            CBU ocultos) para resumir y responder preguntas. Los PDF escaneados no tienen texto y las fotos no se leen.
          </span>
        </span>
      </label>

      <fieldset>
        <legend className="text-sm font-medium">Oficinas que lo usan</legend>
        <p className="text-xs text-suave">Sin ninguna marcada, lo usan todas.</p>
        <div className="mt-2 grid gap-1 sm:grid-cols-2">
          {oficinas.map((o) => (
            <label key={o.codigo} className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="oficinas" value={o.codigo} defaultChecked={cfg.oficinas.includes(o.codigo)} />
              {o.nombre}
            </label>
          ))}
        </div>
      </fieldset>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="ia-tope" className="block text-sm font-medium">
            Tope de gasto por mes (dólares)
          </label>
          <input
            id="ia-tope"
            name="tope_mensual_usd"
            inputMode="decimal"
            required
            defaultValue={cfg.tope_mensual_usd}
            className={CLASE_CAMPO}
          />
          <p className="mt-1 text-xs text-suave">Al llegar al tope, el asistente deja de responder hasta el mes siguiente.</p>
        </div>
        <div>
          <label htmlFor="ia-dias" className="block text-sm font-medium">
            Avisar si un expediente lleva más de… días en una oficina <span className="font-normal text-suave">(opcional)</span>
          </label>
          <input
            id="ia-dias"
            name="dias_parado"
            inputMode="numeric"
            pattern="\d{1,3}"
            defaultValue={cfg.dias_parado ?? ''}
            placeholder="Por ejemplo: 5"
            className={CLASE_CAMPO}
          />
          <p className="mt-1 text-xs text-suave">Vacío: no avisa. No usa IA.</p>
        </div>
        <div>
          <label htmlFor="ia-entrada" className="block text-sm font-medium">
            Precio por millón de tokens enviados (dólares)
          </label>
          <input
            id="ia-entrada"
            name="precio_entrada_usd"
            inputMode="decimal"
            required
            defaultValue={cfg.precio_entrada_usd}
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="ia-salida" className="block text-sm font-medium">
            Precio por millón de tokens recibidos (dólares)
          </label>
          <input
            id="ia-salida"
            name="precio_salida_usd"
            inputMode="decimal"
            required
            defaultValue={cfg.precio_salida_usd}
            className={CLASE_CAMPO}
          />
        </div>
      </div>
      <p className="text-xs text-suave">
        Los precios sirven para calcular el gasto y controlar el tope; copialos de la lista de precios del servicio
        contratado.
      </p>

      {estado && (
        <p role={estado.ok ? 'status' : 'alert'} className={`text-sm ${estado.ok ? 'text-exito' : 'text-error'}`}>
          {estado.mensaje}
        </p>
      )}
      <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
        {guardando ? 'Guardando…' : 'Guardar'}
      </button>
    </form>
  );
}
