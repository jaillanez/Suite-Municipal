'use client';

import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import type { EstadoAccion } from '@/lib/contabilidad';

import { anularAsiento } from '../acciones-diario';

/** Anula un asiento con un contraasiento (pide el motivo). */
export function AnularAsiento({ id, numero }: { id: string; numero: string }) {
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, enviando] = useActionState<EstadoAccion | null, FormData>(async (a, d) => {
    const r = await anularAsiento(a, d);
    if (r.ok) setAbierto(false);
    return r;
  }, null);
  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className="rounded-md border border-borde px-3 py-1 text-sm hover:bg-fondo print:hidden"
      >
        Anular<span className="sr-only"> el asiento {numero}</span>
      </button>
      {estado?.ok && (
        <p role="status" className="mt-1 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={`anular-${id}`} titulo={`Anular el asiento n.º ${numero}`}>
        <form action={accion}>
          <input type="hidden" name="id" value={id} />
          <p className="mt-3 text-sm text-suave">
            El asiento no se borra: se registra un contraasiento con fecha de hoy, con las mismas cuentas y el Debe y el
            Haber invertidos. Los dos quedan en el diario.
          </p>
          <label htmlFor={`motivo-${id}`} className="mt-4 block text-sm font-medium">
            Motivo
          </label>
          <textarea
            id={`motivo-${id}`}
            name="motivo"
            required
            minLength={10}
            maxLength={1000}
            rows={3}
            placeholder="Por ejemplo: se imputó a la cuenta equivocada"
            className={CLASE_CAMPO}
          />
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
              {enviando ? 'Anulando…' : 'Anular con contraasiento'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
