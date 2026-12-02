'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import type { EstadoAccion, PartidaApi, SectorApi } from '@/lib/contabilidad';

import { guardarPartida } from '../acciones';

/** Botón y formulario modal para agregar (sin `partida`) o modificar una partida. */
export function FormularioPartida({ partida, sectores }: { partida?: PartidaApi; sectores: SectorApi[] }) {
  const [abierto, setAbierto] = useState(false);
  const [codigo, setCodigo] = useState(partida?.codigo_formateado ?? '');
  const [asignacion, setAsignacion] = useState<string>(partida?.asignacion ?? 'directa');
  const [estado, accion, guardando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await guardarPartida(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);

  const esRecurso = codigo.replace(/\D/g, '').startsWith('1');
  const sufijo = partida?.codigo ?? 'nueva';
  const activos = sectores.filter((s) => s.activo || s.codigo === partida?.sector_codigo);

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          partida
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {partida ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {partida ? 'Modificar' : 'Agregar partida'}
        {partida && <span className="sr-only"> la partida {partida.codigo_formateado}</span>}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo={`titulo-partida-${sufijo}`}
        titulo={partida ? `Modificar partida ${partida.codigo_formateado}` : 'Agregar partida'}
      >
        <form action={accion}>
          {partida && <input type="hidden" name="original" value={partida.codigo} />}
          <label htmlFor={`codigo-${sufijo}`} className="mt-4 block text-sm font-medium">
            Código de la partida
          </label>
          <input
            id={`codigo-${sufijo}`}
            name="codigo"
            value={codigo}
            onChange={(e) => setCodigo(e.target.value)}
            readOnly={Boolean(partida)}
            required
            inputMode="numeric"
            placeholder="2-01-02-01-01-01"
            aria-describedby={`ayuda-codigo-${sufijo}`}
            className={`${CLASE_CAMPO} font-mono ${partida ? 'bg-fondo' : ''}`}
          />
          <p id={`ayuda-codigo-${sufijo}`} className="mt-1 text-xs text-suave">
            {partida
              ? 'El código no se cambia.'
              : '11 dígitos. Empieza con 2 para gastos y con 1 para recursos. Los primeros 5 dígitos de un gasto indican su objeto del gasto.'}
          </p>

          <label htmlFor={`descripcion-${sufijo}`} className="mt-4 block text-sm font-medium">
            Descripción
          </label>
          <input
            id={`descripcion-${sufijo}`}
            name="descripcion"
            defaultValue={partida?.descripcion}
            required
            minLength={3}
            maxLength={200}
            className={CLASE_CAMPO}
          />

          {!esRecurso && (
            <fieldset className="mt-4">
              <legend className="text-sm font-medium">Asignación a sectores</legend>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:gap-6">
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="asignacion"
                    value="directa"
                    checked={asignacion === 'directa'}
                    onChange={() => setAsignacion('directa')}
                  />
                  Directa (de un solo sector)
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="asignacion"
                    value="compartida"
                    checked={asignacion === 'compartida'}
                    onChange={() => setAsignacion('compartida')}
                  />
                  Compartida (la usan varios sectores)
                </label>
              </div>
            </fieldset>
          )}

          {!esRecurso && asignacion === 'directa' && (
            <>
              <label htmlFor={`sector-${sufijo}`} className="mt-4 block text-sm font-medium">
                Sector
              </label>
              <select
                id={`sector-${sufijo}`}
                name="sector_codigo"
                defaultValue={partida?.sector_codigo ?? ''}
                className={CLASE_CAMPO}
              >
                <option value="">Sin asignar todavía</option>
                {activos.map((s) => (
                  <option key={s.codigo} value={s.codigo}>
                    {s.nombre} ({s.codigo})
                  </option>
                ))}
              </select>
            </>
          )}

          {partida && (
            <label className="mt-4 flex items-center gap-2 text-sm">
              <input type="checkbox" name="activo" defaultChecked={partida.activo} />
              Partida en uso (desmarcar para darla de baja sin borrarla)
            </label>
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
            <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
