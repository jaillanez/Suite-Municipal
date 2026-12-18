'use client';

import { startTransition, useActionState, useId, useRef, useState } from 'react';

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
  ancho,
  soloAviso = false,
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
  /** Ancho de la ventana (por ejemplo, '48rem' para formularios con tablas). */
  ancho?: string;
  /** No hay nada para enviar (por ejemplo, falta cargar algo antes): solo se muestra el aviso y «Cerrar». */
  soloAviso?: boolean;
}) {
  const [abierto, setAbierto] = useState(false);
  const avisar = useAviso();
  const formulario = useRef<HTMLFormElement>(null);
  const [estado, ejecutar, enviando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await accion(anterior, datos);
    if (r.ok) {
      formulario.current?.reset();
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
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={`t-${id}`} titulo={titulo} ancho={ancho}>
        {/* Se envía a mano (no con `action`) para que, si hay un error, no se borre lo que se escribió. */}
        <form
          ref={formulario}
          onSubmit={(e) => {
            e.preventDefault();
            const datos = new FormData(e.currentTarget);
            startTransition(() => ejecutar(datos));
          }}
        >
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
          {/* Los botones quedan fijos abajo mientras se desplaza el formulario: en el celular siempre
              están a mano, aunque el teclado tape parte de la pantalla. */}
          <div className="sticky bottom-0 -mx-5 -mb-5 mt-5 flex justify-end gap-2 bg-white px-5 pt-3 pb-5 max-sm:border-t max-sm:border-borde">
            <button
              type="button"
              onClick={() => setAbierto(false)}
              className={`${CLASE_BOTON_SECUNDARIO} max-sm:flex-1 max-sm:py-3`}
            >
              {soloAviso ? 'Cerrar' : 'Cancelar'}
            </button>
            {!soloAviso && (
              <button type="submit" disabled={enviando} className={`${CLASE_BOTON_PRINCIPAL} max-sm:flex-1 max-sm:py-3`}>
                {enviando ? 'Procesando…' : (textoConfirmar ?? texto)}
              </button>
            )}
          </div>
        </form>
      </Modal>
    </>
  );
}
