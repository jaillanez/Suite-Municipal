'use client';

import { useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import { cantidadLegible, type CotizacionPublicaApi } from '@/lib/compras';

import { avisarNoCotiza, presentarPresupuesto, type EstadoEnvio } from './acciones';

type Modo = 'elegir' | 'cotizar' | 'no_cotiza';

export function Responder({ token, pedido }: { token: string; pedido: CotizacionPublicaApi }) {
  const [modo, setModo] = useState<Modo>('elegir');
  const [estado, setEstado] = useState<EstadoEnvio | null>(null);
  const [enviando, iniciar] = useTransition();

  function alEnviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const datos = new FormData(evento.currentTarget);
    const archivo = datos.get('archivo');
    if (archivo instanceof File && archivo.size > pedido.archivo_max_mb * 1024 * 1024) {
      setEstado({ ok: false, mensaje: `El archivo supera ${pedido.archivo_max_mb} MB.` });
      return;
    }
    setEstado(null);
    iniciar(async () => {
      const r = await (modo === 'cotizar' ? presentarPresupuesto : avisarNoCotiza)(token, datos);
      setEstado(r);
      if (r.ok) window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  if (estado?.ok) {
    return (
      <p role="status" className="mt-6 rounded-lg border border-green-300 bg-green-50 p-4 text-green-900">
        {estado.mensaje}
      </p>
    );
  }
  if (modo === 'elegir') {
    return (
      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" onClick={() => setModo('cotizar')} className={CLASE_BOTON_PRINCIPAL}>
          {pedido.presentado_en ? 'Reemplazar mi presupuesto' : 'Cargar mis precios'}
        </button>
        {!pedido.presentado_en && !pedido.no_cotiza && (
          <button type="button" onClick={() => setModo('no_cotiza')} className={`${CLASE_BOTON_SECUNDARIO} bg-white`}>
            No voy a cotizar
          </button>
        )}
      </div>
    );
  }
  return (
    <form onSubmit={alEnviar} onChange={() => setEstado(null)} className="mt-6 rounded-lg border border-borde bg-white p-4 sm:p-5">
      {modo === 'cotizar' ? (
        <>
          <h2 className="font-semibold">Tus precios</h2>
          <p className="mt-1 text-sm text-suave">
            Escribí el precio de cada unidad. Dejá vacío lo que no cotizás.
            {pedido.presentado_en && ' Lo que mandes ahora reemplaza todo lo anterior, también el archivo.'}
          </p>
          <div className="mt-3 divide-y divide-borde">
            {pedido.items.map((i) => (
              <div key={i.id} className="grid items-center gap-1 py-3 sm:grid-cols-[1fr_12rem] sm:gap-3">
                <label htmlFor={`pr-${i.id}`} className="text-sm">
                  {i.orden}. {i.descripcion}{' '}
                  <span className="text-suave">
                    ({cantidadLegible(i.cantidad)} {i.unidad})
                  </span>
                </label>
                <input
                  id={`pr-${i.id}`}
                  name={`precio_${i.id}`}
                  inputMode="decimal"
                  placeholder="$ por unidad"
                  className="w-full rounded-md border border-borde px-3 py-2 text-right"
                />
              </div>
            ))}
          </div>
          <div className="mt-2 grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="c-valido" className="block text-sm font-medium">
                Válido hasta <span className="font-normal text-suave">(opcional)</span>
              </label>
              <CampoFecha id="c-valido" name="valido_hasta" className={CLASE_CAMPO} />
            </div>
            <div>
              <label htmlFor="c-plazo" className="block text-sm font-medium">
                Plazo de entrega <span className="font-normal text-suave">(opcional)</span>
              </label>
              <input id="c-plazo" name="plazo_entrega" maxLength={200} placeholder="10 días" className={CLASE_CAMPO} />
            </div>
            <div>
              <label htmlFor="c-pago" className="block text-sm font-medium">
                Forma de pago <span className="font-normal text-suave">(opcional)</span>
              </label>
              <input id="c-pago" name="forma_pago" maxLength={200} placeholder="30 días" className={CLASE_CAMPO} />
            </div>
          </div>
          <label htmlFor="c-archivo" className="mt-4 block text-sm font-medium">
            Tu presupuesto firmado{' '}
            <span className="font-normal text-suave">
              (opcional: PDF, JPG o PNG de hasta {pedido.archivo_max_mb} MB)
            </span>
          </label>
          <CampoArchivo
            id="c-archivo"
            name="archivo"
            accept="application/pdf,image/jpeg,image/png"
          />
        </>
      ) : (
        <>
          <h2 className="font-semibold">No voy a cotizar</h2>
          <label htmlFor="c-motivo" className="mt-3 block text-sm font-medium">
            Motivo <span className="font-normal text-suave">(opcional)</span>
          </label>
          <textarea id="c-motivo" name="motivo" maxLength={500} rows={3} className={CLASE_CAMPO} />
        </>
      )}
      {estado && !estado.ok && (
        <p role="alert" className="mt-3 text-sm text-error">
          {estado.mensaje}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button
          type="button"
          onClick={() => {
            setEstado(null);
            setModo('elegir');
          }}
          className={CLASE_BOTON_SECUNDARIO}
        >
          Volver
        </button>
        <button type="submit" disabled={enviando} className={CLASE_BOTON_PRINCIPAL}>
          {enviando ? 'Enviando…' : modo === 'cotizar' ? 'Enviar presupuesto' : 'Avisar que no cotizo'}
        </button>
      </div>
    </form>
  );
}
