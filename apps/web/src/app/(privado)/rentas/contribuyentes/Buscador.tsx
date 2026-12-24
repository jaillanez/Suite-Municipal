'use client';

import Link from 'next/link';
import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import type { BusquedaApi } from '@/lib/rentas';

import { buscarContribuyentes } from '../acciones';
import { Impagas } from './Impagas';

/** El texto no va en la dirección de la página: puede ser un nombre o un DNI. */
export function Buscador({ cuentas }: { cuentas: number }) {
  const [resultado, setResultado] = useState<BusquedaApi | null>(null);
  const [error, setError] = useState('');
  const [buscando, buscar] = useTransition();

  function pedir(texto: string, soloConCuenta = false) {
    buscar(async () => {
      const r = await buscarContribuyentes(texto, soloConCuenta);
      setError(r.ok ? '' : r.mensaje);
      setResultado(r.ok ? r.resultado : null);
    });
  }

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    pedir(String(new FormData(e.currentTarget).get('texto') ?? ''));
  }

  return (
    <>
      <form
        onSubmit={enviar}
        role="search"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4"
      >
        <div className="min-w-48 flex-1">
          <label htmlFor="c-texto" className="text-sm font-medium">
            Nombre, DNI o CUIT, nomenclatura o domicilio
          </label>
          <input id="c-texto" name="texto" maxLength={100} autoComplete="off" className={CLASE_CAMPO} />
        </div>
        <button type="submit" disabled={buscando} className={CLASE_BOTON_PRINCIPAL}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
        {cuentas > 0 && (
          <button type="button" disabled={buscando} onClick={() => pedir('', true)} className={CLASE_BOTON_SECUNDARIO}>
            Ver los que tienen el detalle de cuotas
          </button>
        )}
        <p className="basis-full text-xs text-suave">
          Por DNI se encuentra solo a quien firmó un plan de pago: el padrón no lo trae.
        </p>
      </form>
      <div aria-live="polite">
        {error && (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        )}
        {resultado && resultado.filas.length === 0 && (
          <p className="rounded-md border border-borde bg-white p-4 text-sm">No hay nadie que coincida en los informes subidos.</p>
        )}
        {resultado && resultado.filas.length > 0 && (
          <>
            <ul className="divide-y divide-borde rounded-lg border border-borde bg-white text-sm">
              {resultado.filas.map((f) => (
                <li key={f.nomenclatura} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 px-4 py-3">
                  <div className="min-w-0">
                    <Link
                      href={`/rentas/contribuyentes/${f.nomenclatura}`}
                      prefetch={false}
                      className="font-medium text-marca-700 underline"
                    >
                      {f.titular || 'Sin titular'}
                    </Link>
                    <p className="text-suave">{f.domicilio}</p>
                    <p className="text-xs text-suave">Nomenclatura {f.nomenclatura}</p>
                  </div>
                  <div className="space-y-1 sm:text-right">
                    {f.con_cuenta && <p className="font-medium">Con el detalle de cuotas</p>}
                    {f.planes > 0 && (
                      <p>
                        {f.planes === 1 ? '1 plan' : `${f.planes} planes`} <Impagas n={f.impagas} />
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            {resultado.hay_mas && (
              <p className="mt-2 text-sm text-suave">
                Se muestran los primeros {resultado.filas.length}. Para encontrar otro, escribí algo más preciso.
              </p>
            )}
          </>
        )}
      </div>
    </>
  );
}
