'use client';

import { Pencil } from 'lucide-react';
import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import { aTexto, type EstadoAccion, type LineaApi, pesos } from '@/lib/presupuesto';

import { guardarLinea } from '../acciones';
import { useAviso } from '../Avisos';

/** Cambia cómo se obtiene la base de una partida: histórico con pauta o monto propio justificado. */
export function FormularioLinea({ anio, sector, linea }: { anio: number; sector: string; linea: LineaApi }) {
  const [abierto, setAbierto] = useState(false);
  const [metodo, setMetodo] = useState(linea.metodo);
  const avisar = useAviso();
  const [estado, accion, guardando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await guardarLinea(anterior, datos);
    if (r.ok) {
      setAbierto(false);
      avisar(`${r.mensaje} ${linea.codigo_formateado} ${linea.descripcion}.`);
    }
    return r;
  }, null);
  const compartida = linea.asignacion === 'compartida';
  const id = `linea-${linea.partida_codigo}`;

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className="inline-flex items-center gap-1 rounded-md border border-borde bg-white px-2 py-1 text-sm hover:bg-fondo"
      >
        <Pencil aria-hidden className="size-4" />
        Cambiar
        <span className="sr-only"> la partida {linea.codigo_formateado}</span>
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={`t-${id}`} titulo={`${linea.codigo_formateado} ${linea.descripcion}`}>
        <form action={accion}>
          <input type="hidden" name="anio" value={anio} />
          <input type="hidden" name="sector" value={sector} />
          <input type="hidden" name="partida" value={linea.partida_codigo} />
          <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
            <div className="rounded-md bg-fondo p-2">
              <dt className="text-xs text-suave">Crédito vigente {anio - 1}</dt>
              <dd>{pesos(linea.base_anterior)}</dd>
            </div>
            <div className="rounded-md bg-fondo p-2">
              <dt className="text-xs text-suave">Necesidades aprobadas</dt>
              <dd>{pesos(linea.necesidades)}</dd>
            </div>
          </dl>
          {compartida && (
            <p className="mt-3 text-sm text-suave">
              Es una partida compartida: el crédito {anio - 1} es de todo el Ejecutivo y no hay apertura por sector, así
              que no se sugiere monto. Cargá un monto propio si tu sector la usa.
            </p>
          )}
          <fieldset className="mt-4">
            <legend className="text-sm font-medium">Base de la partida</legend>
            <label className="mt-2 flex items-start gap-2 text-sm">
              <input
                type="radio"
                name="metodo"
                value="historico"
                checked={metodo === 'historico'}
                onChange={() => setMetodo('historico')}
                className="mt-1"
              />
              <span>
                Histórico con pauta: {pesos(linea.sugerido)}
                <span className="block text-xs text-suave">Sigue a la pauta general mientras el sector prepara su proyección.</span>
              </span>
            </label>
            <label className="mt-2 flex items-start gap-2 text-sm">
              <input
                type="radio"
                name="metodo"
                value="propio"
                checked={metodo === 'propio'}
                onChange={() => setMetodo('propio')}
                className="mt-1"
              />
              <span>Monto propio (con justificación). Se puede cargar cero si el sector no la va a usar.</span>
            </label>
          </fieldset>
          {metodo === 'propio' && (
            <>
              <label htmlFor={`monto-${id}`} className="mt-4 block text-sm font-medium">
                Monto ($)
              </label>
              <input
                id={`monto-${id}`}
                name="monto_base"
                required
                inputMode="decimal"
                placeholder="Ej.: 1.500.000,00"
                defaultValue={linea.metodo === 'propio' ? aTexto(linea.monto_base) : ''}
                className={CLASE_CAMPO}
              />
              <p className="mt-1 text-xs text-suave">Sin contar las necesidades aprobadas: esas se suman aparte.</p>
            </>
          )}
          <label htmlFor={`just-${id}`} className="mt-4 block text-sm font-medium">
            Justificación
            {metodo === 'historico' && <span className="font-normal text-suave"> (opcional)</span>}
          </label>
          <textarea
            id={`just-${id}`}
            name="justificacion"
            required={metodo === 'propio'}
            minLength={metodo === 'propio' ? 3 : undefined}
            maxLength={2000}
            rows={3}
            defaultValue={linea.justificacion}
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
            <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
