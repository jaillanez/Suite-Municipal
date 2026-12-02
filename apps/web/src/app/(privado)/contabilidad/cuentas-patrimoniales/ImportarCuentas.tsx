'use client';

import { Upload } from 'lucide-react';
import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, Modal } from '@/components/Modal';

import { importarCuentas, type EstadoImportacion } from '../acciones';

/** Importación en dos pasos: revisar la planilla y, si está bien, confirmar. */
export function ImportarCuentas() {
  const [abierto, setAbierto] = useState(false);
  // Cada apertura empieza de cero.
  const [apertura, setApertura] = useState(0);

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setApertura((n) => n + 1);
          setAbierto(true);
        }}
        className="inline-flex items-center gap-1 rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
      >
        <Upload aria-hidden className="size-4" />
        Importar planilla
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo="titulo-importar"
        titulo="Importar cuentas patrimoniales"
        ancho="40rem"
      >
        <Contenido key={apertura} alCerrar={() => setAbierto(false)} />
      </Modal>
    </>
  );
}

function Contenido({ alCerrar }: { alCerrar: () => void }) {
  const [estado, accion, trabajando] = useActionState<EstadoImportacion | null, FormData>(importarCuentas, null);
  const listaParaConfirmar = Boolean(estado && !estado.importado && estado.errores.length === 0 && estado.contenido);
  return (
    <>
        <div className="mt-3 space-y-2 text-sm">
          <p>
            Guardá la planilla como <strong>CSV</strong> (en Excel: Archivo → Guardar como → CSV). La primera fila tiene
            que tener estos títulos:
          </p>
          <p className="rounded bg-fondo px-3 py-2 font-mono text-xs">Código;Nombre;Código padre;Imputable</p>
          <p className="text-suave">
            «Código padre» es la cuenta de arriba (vacío para las de primer nivel). En «Imputable» escribí sí o no. Se
            revisa todo antes de importar: si hay un solo error no se importa ninguna cuenta.
          </p>
        </div>
        {estado?.importado ? (
          <div className="mt-4">
            <p role="status" className="text-sm text-exito">
              {estado.mensaje}
            </p>
            <div className="mt-5 flex justify-end">
              <button type="button" onClick={alCerrar} className={CLASE_BOTON_PRINCIPAL}>
                Cerrar
              </button>
            </div>
          </div>
        ) : (
          <form action={accion} className="mt-4">
            {listaParaConfirmar ? (
              <>
                <input key="contenido" type="hidden" name="contenido" value={estado?.contenido ?? ''} />
                <input key="confirmar" type="hidden" name="confirmar" value="si" />
                <p role="status" className="text-sm text-exito">
                  {estado?.mensaje}
                </p>
              </>
            ) : (
              <>
                <label htmlFor="archivo-cuentas" className="block text-sm font-medium">
                  Archivo CSV
                </label>
                <input
                  key="archivo"
                  id="archivo-cuentas"
                  name="archivo"
                  type="file"
                  accept=".csv,text/csv"
                  required
                  className="mt-1 block w-full text-sm"
                />
              </>
            )}
            {estado && !estado.importado && estado.errores.length === 0 && !listaParaConfirmar && (
              <p role="alert" className="mt-3 text-sm text-error">
                {estado.mensaje}
              </p>
            )}
            {estado && estado.errores.length > 0 && (
              <div role="alert" className="mt-3 text-sm">
                <p className="text-error">{estado.mensaje}</p>
                <ul className="mt-2 max-h-48 list-disc space-y-1 overflow-y-auto pl-5">
                  {estado.errores.map((e) => (
                    <li key={e}>{e}</li>
                  ))}
                </ul>
              </div>
            )}
            <div className="mt-5 flex justify-end gap-2">
              <button type="button" onClick={alCerrar} className={CLASE_BOTON_SECUNDARIO}>
                Cancelar
              </button>
              <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRINCIPAL}>
                {trabajando ? 'Procesando…' : listaParaConfirmar ? `Importar ${estado?.cuentas} cuentas` : 'Revisar planilla'}
              </button>
            </div>
          </form>
        )}
    </>
  );
}
