'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import { cuentasSuperiores, type CuentaApi, type EstadoAccion } from '@/lib/contabilidad';

import { guardarCuenta } from '../acciones';

/** Alta (sin `cuenta`) o modificación de una cuenta del plan. */
export function FormularioCuenta({ cuenta, cuentas }: { cuenta?: CuentaApi; cuentas: CuentaApi[] }) {
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await guardarCuenta(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);
  const sufijo = cuenta?.id ?? 'nueva';
  const superiores = cuentasSuperiores(cuentas);
  const superior = cuenta?.padre_id ? cuentas.find((c) => c.id === cuenta.padre_id) : undefined;

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          cuenta
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {cuenta ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {cuenta ? 'Modificar' : 'Agregar cuenta'}
        {cuenta && <span className="sr-only"> la cuenta {cuenta.codigo}</span>}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo={`titulo-cuenta-${sufijo}`}
        titulo={cuenta ? `Modificar cuenta ${cuenta.codigo}` : 'Agregar cuenta'}
      >
        <form action={accion}>
          {cuenta ? (
            <>
              <input type="hidden" name="id" value={cuenta.id} />
              <p className="mt-4 text-sm">
                <span className="text-suave">Código:</span> <span className="font-mono">{cuenta.codigo}</span>
                {superior && (
                  <>
                    {' '}
                    · <span className="text-suave">Debajo de:</span> {superior.codigo} {superior.nombre}
                  </>
                )}
              </p>
              <p className="text-xs text-suave">El código y la cuenta superior no se cambian.</p>
            </>
          ) : (
            <>
              <label htmlFor={`padre-${sufijo}`} className="mt-4 block text-sm font-medium">
                Cuenta superior
              </label>
              <select id={`padre-${sufijo}`} name="padre_id" defaultValue="" className={CLASE_CAMPO}>
                <option value="">Ninguna (cuenta de primer nivel)</option>
                {superiores.map((c) => (
                  <option key={c.id} value={c.id}>
                    {'  '.repeat(c.nivel - 1)}
                    {c.codigo} {c.nombre}
                  </option>
                ))}
              </select>
              <label htmlFor={`codigo-${sufijo}`} className="mt-4 block text-sm font-medium">
                Código
              </label>
              <input
                id={`codigo-${sufijo}`}
                name="codigo"
                required
                maxLength={30}
                pattern="\d+([.\-]\d+)*"
                placeholder="1.1.01"
                aria-describedby={`ayuda-codigo-${sufijo}`}
                className={`${CLASE_CAMPO} font-mono`}
              />
              <p id={`ayuda-codigo-${sufijo}`} className="mt-1 text-xs text-suave">
                Números separados por puntos o guiones, tal como figura en el plan del municipio.
              </p>
            </>
          )}
          <label htmlFor={`nombre-${sufijo}`} className="mt-4 block text-sm font-medium">
            Nombre
          </label>
          <input
            id={`nombre-${sufijo}`}
            name="nombre"
            defaultValue={cuenta?.nombre}
            required
            minLength={2}
            maxLength={200}
            className={CLASE_CAMPO}
          />
          <fieldset className="mt-4">
            <legend className="text-sm font-medium">¿Recibe movimientos?</legend>
            <div className="mt-2 flex flex-col gap-2">
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" name="imputable" value="si" defaultChecked={cuenta?.imputable ?? false} />
                Sí, es imputable (no puede tener cuentas debajo)
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" name="imputable" value="no" defaultChecked={!(cuenta?.imputable ?? false)} />
                No, solo agrupa otras cuentas
              </label>
            </div>
          </fieldset>
          {cuenta && (
            <label className="mt-4 flex items-center gap-2 text-sm">
              <input type="checkbox" name="activo" defaultChecked={cuenta.activo} />
              Cuenta en uso (desmarcar para darla de baja sin borrarla)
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
