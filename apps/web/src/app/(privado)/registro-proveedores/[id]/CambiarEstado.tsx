'use client';

import { useActionState, useEffect, useRef, useState } from 'react';

import type { EstadoProveedor } from '@/lib/api';

import { cambiarEstadoProveedor, type EstadoCambio } from './acciones';

const BOTON: Record<EstadoProveedor, { texto: string; clase: string; ayuda: string }> = {
  inscripto: {
    texto: 'Inscribir',
    clase: 'bg-exito text-white',
    ayuda: 'El proveedor queda habilitado para venderle al municipio y ser invitado a cotizar.',
  },
  observada: {
    texto: 'Observar',
    clase: 'border border-borde bg-white',
    ayuda: 'El proveedor recibe el motivo y un enlace para corregir y volver a presentar.',
  },
  rechazada: {
    texto: 'Rechazar',
    clase: 'border border-error/40 bg-white text-error',
    ayuda: 'La inscripción se cierra. El proveedor puede presentar una solicitud nueva.',
  },
  suspendido: {
    texto: 'Suspender',
    clase: 'border border-error/40 bg-white text-error',
    ayuda: 'Deja de estar habilitado para venderle al municipio hasta que se lo vuelva a inscribir.',
  },
  presentada: { texto: 'Volver a revisión', clase: 'border border-borde bg-white', ayuda: '' },
};

type Paso = { estado: EstadoProveedor; etiqueta: string; requiere_motivo: boolean };

interface Props {
  proveedorId: string;
  paso: Paso;
  alTerminar: (mensaje: string) => void;
}

/** Botones de revisión. El aviso de éxito vive acá para que no desaparezca cuando, al cambiar el
 * estado, cambian los botones disponibles. */
export function AccionesRevision({ proveedorId, pasos }: { proveedorId: string; pasos: Paso[] }) {
  const [aviso, setAviso] = useState<string | null>(null);
  return (
    <>
      {aviso && (
        <p role="status" className="mt-3 text-sm text-exito">
          {aviso}
        </p>
      )}
      {pasos.length > 0 ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {pasos.map((paso) => (
            <CambiarEstado key={paso.estado} proveedorId={proveedorId} paso={paso} alTerminar={setAviso} />
          ))}
        </div>
      ) : (
        <p className="mt-3 text-sm text-suave">No hay pasos de revisión para este estado.</p>
      )}
    </>
  );
}

function CambiarEstado({ proveedorId, paso, alTerminar }: Props) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoCambio | null, FormData>(async (anterior, datos) => {
    const r = await cambiarEstadoProveedor(anterior, datos);
    if (r.ok) {
      setAbierto(false);
      alTerminar(r.mensaje);
    }
    return r;
  }, null);

  useEffect(() => {
    if (abierto) dialogo.current?.showModal();
    else dialogo.current?.close();
  }, [abierto]);

  const b = BOTON[paso.estado];
  const titulo = `${b.texto} proveedor`;
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={`rounded-md px-4 py-2 text-sm font-medium ${b.clase}`}>
        {b.texto}
      </button>
      <dialog
        ref={dialogo}
        onClose={() => setAbierto(false)}
        aria-labelledby={`t-paso-${paso.estado}`}
        className="m-auto w-[min(32rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/30"
      >
        <form action={accion} className="p-5">
          <h2 id={`t-paso-${paso.estado}`} className="text-lg font-semibold">
            {titulo}
          </h2>
          <p className="mt-2 text-sm text-suave">{b.ayuda}</p>
          <input type="hidden" name="id" value={proveedorId} />
          <input type="hidden" name="estado" value={paso.estado} />
          <label htmlFor={`motivo-${paso.estado}`} className="mt-4 block text-sm font-medium">
            Motivo {paso.requiere_motivo ? '' : <span className="font-normal text-suave">(opcional)</span>}
          </label>
          <textarea
            id={`motivo-${paso.estado}`}
            name="motivo"
            rows={4}
            required={paso.requiere_motivo}
            minLength={paso.requiere_motivo ? 5 : undefined}
            maxLength={1000}
            aria-describedby={`ayuda-motivo-${paso.estado}`}
            className="mt-1 w-full rounded-md border border-borde px-3 py-2"
          />
          <p id={`ayuda-motivo-${paso.estado}`} className="mt-1 text-xs text-suave">
            El proveedor lo lee en el correo y en su enlace de seguimiento.
          </p>
          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className="rounded-md border border-borde px-4 py-2 text-sm">
              Cancelar
            </button>
            <button
              type="submit"
              disabled={guardando}
              className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            >
              {guardando ? 'Guardando…' : `Confirmar: ${b.texto.toLowerCase()}`}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
