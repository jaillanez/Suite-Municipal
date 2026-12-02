'use client';

import { useActionState, useId, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import type { EstadoAccion } from '@/lib/presupuesto';

import { useAviso } from './Avisos';

type AccionServidor = (anterior: EstadoAccion | null, datos: FormData) => Promise<EstadoAccion>;

const VARIANTES = {
  principal: 'rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60',
  secundario: 'rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo disabled:opacity-60',
  peligro: 'rounded-md border border-error/40 bg-white px-3 py-1.5 text-sm text-error disabled:opacity-60',
  exito: 'rounded-md bg-exito px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60',
} as const;

/**
 * Botón que ejecuta una acción del servidor. Abre una ventana para confirmar y, si corresponde,
 * pedir una observación (obligatoria para devolver) u otros datos (`children`).
 */
export function Accion({
  accion,
  ocultos,
  texto,
  titulo,
  descripcion,
  observacion = 'no',
  etiquetaObservacion = 'Observación',
  textoConfirmar,
  variante = 'secundario',
  children,
  accesible,
}: {
  accion: AccionServidor;
  ocultos: Record<string, string>;
  texto: string;
  titulo: string;
  descripcion?: string;
  observacion?: 'no' | 'opcional' | 'obligatoria';
  etiquetaObservacion?: string;
  textoConfirmar?: string;
  variante?: keyof typeof VARIANTES;
  children?: React.ReactNode;
  /** Texto extra para lectores de pantalla, por ejemplo qué registro afecta. */
  accesible?: string;
}) {
  const [abierto, setAbierto] = useState(false);
  const avisar = useAviso();
  const [estado, ejecutar, enviando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await accion(anterior, datos);
    if (r.ok) {
      setAbierto(false);
      avisar(r.mensaje);
    }
    return r;
  }, null);
  const id = `accion${useId().replace(/[^\w-]/g, '')}`;

  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={VARIANTES[variante]}>
        {texto}
        {accesible && <span className="sr-only"> {accesible}</span>}
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={`t-${id}`} titulo={titulo}>
        <form action={ejecutar}>
          {Object.entries(ocultos).map(([k, v]) => (
            <input key={k} type="hidden" name={k} value={v} />
          ))}
          {descripcion && <p className="mt-2 text-sm text-suave">{descripcion}</p>}
          {children}
          {observacion !== 'no' && (
            <>
              <label htmlFor={`obs-${id}`} className="mt-4 block text-sm font-medium">
                {etiquetaObservacion}
                {observacion === 'opcional' && <span className="font-normal text-suave"> (opcional)</span>}
              </label>
              <textarea
                id={`obs-${id}`}
                name="observacion"
                required={observacion === 'obligatoria'}
                minLength={observacion === 'obligatoria' ? 3 : undefined}
                maxLength={1000}
                rows={3}
                className={CLASE_CAMPO}
              />
            </>
          )}
          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_SECUNDARIO}>
              Cancelar
            </button>
            <button type="submit" disabled={enviando} className={CLASE_BOTON_PRINCIPAL}>
              {enviando ? 'Procesando…' : (textoConfirmar ?? texto)}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
