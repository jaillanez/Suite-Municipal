'use client';

import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/components/Modal';
import type { ComerciosApi, PropietariosApi } from '@/lib/rentas';

import { buscarComercios, buscarPropietarios } from '../rentas/acciones';
import { AbrirFicha } from '../rentas/contribuyentes/AbrirFicha';
import { CAJA, Comercios, Vacio } from '../rentas/contribuyentes/Listas';

type Respuesta<T> = { ok: true; datos: T } | { ok: false; mensaje: string };

/** El texto no va en la dirección de la página: puede ser un nombre o un DNI. */
function Lista<T extends { filas: unknown[]; hay_mas: boolean }>({
  etiqueta,
  inicial,
  vacia,
  buscar,
  mostrar,
}: {
  etiqueta: string;
  inicial: T;
  vacia: string;
  buscar: (texto: string) => Promise<Respuesta<T>>;
  mostrar: (datos: T) => React.ReactNode;
}) {
  const [datos, setDatos] = useState<{ de: T; busco: boolean } | null>(null);
  const [error, setError] = useState('');
  const [buscando, empezar] = useTransition();
  // Sin una búsqueda, lo que trajo la página: así se ve lo recién cargado.
  const actual = datos?.de ?? inicial;

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const texto = String(new FormData(e.currentTarget).get('texto') ?? '').trim();
    empezar(async () => {
      const r = await buscar(texto);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok) setDatos({ de: r.datos, busco: texto !== '' });
    });
  }

  return (
    <>
      <form
        onSubmit={enviar}
        role="search"
        className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4"
      >
        <div className="min-w-48 flex-1">
          <label htmlFor="b-texto" className="text-sm font-medium">
            {etiqueta}
          </label>
          <input id="b-texto" name="texto" maxLength={100} autoComplete="off" className={CLASE_CAMPO} />
        </div>
        <button type="submit" disabled={buscando} className={CLASE_BOTON_PRINCIPAL}>
          {buscando ? 'Buscando…' : 'Buscar'}
        </button>
      </form>
      <div aria-live="polite" className={CAJA}>
        {error ? (
          <p role="alert" className="text-sm text-error">
            {error}
          </p>
        ) : actual.filas.length === 0 ? (
          <Vacio>{datos?.busco ? 'No hay nada que coincida.' : vacia}</Vacio>
        ) : (
          mostrar(actual)
        )}
        {!error && actual.hay_mas && (
          <p className="mt-3 text-sm text-suave">
            Se muestran los primeros {actual.filas.length}. Para encontrar otro, escribí algo más preciso.
          </p>
        )}
      </div>
    </>
  );
}

const cuantos = (n: number, uno: string, varios: string) => (n === 1 ? `1 ${uno}` : `${n} ${varios}`);

export function ListaPropietarios({ inicial }: { inicial: PropietariosApi }) {
  return (
    <Lista
      etiqueta="Nombre, DNI o CUIT"
      inicial={inicial}
      vacia="Todavía no hay comercios cargados."
      buscar={buscarPropietarios}
      mostrar={({ filas }) => (
        <ul className="divide-y divide-borde text-sm">
          {filas.map((p) => (
            <li key={p.documento} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <AbrirFicha documento={p.documento} nombre={p.nombre} ver="comercios" />
                <p className="text-xs text-suave">DNI o CUIT {p.documento}</p>
              </div>
              <p className="sm:text-right">
                {cuantos(p.comercios, 'comercio', 'comercios')} · {cuantos(p.inmuebles, 'inmueble', 'inmuebles')}
              </p>
            </li>
          ))}
        </ul>
      )}
    />
  );
}

export function ListaComercios({ inicial }: { inicial: ComerciosApi }) {
  return (
    <Lista
      etiqueta="Nombre, número, rubro, domicilio o propietario"
      inicial={inicial}
      vacia="Todavía no hay comercios cargados."
      buscar={buscarComercios}
      mostrar={({ filas }) => <Comercios comercios={filas} conTitular />}
    />
  );
}
