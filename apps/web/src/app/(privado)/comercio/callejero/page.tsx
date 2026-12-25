import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type CallejeroApi, type VarianteApi } from '@/lib/comercio';

import { accesoHabilitaciones, leer } from '../../habilitaciones/datos';
import { Accion } from '../../presupuesto/Accion';
import { CAJA, Vacio } from '../../rentas/contribuyentes/Listas';
import { Problema } from '../../rentas/contribuyentes/Problema';
import { confirmarVariante, guardarCalle } from '../acciones';
import { CamposCalle } from './CamposCalle';

export const metadata: Metadata = { title: 'Callejero · Comercio' };

export default async function Callejero({ searchParams }: { searchParams: Promise<{ q?: string; pagina?: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera } = acceso.datos;
  const consulta = await searchParams;
  const q = (typeof consulta.q === 'string' ? consulta.q : '').slice(0, 120);
  const pagina = Math.min(Math.max(Math.trunc(Number(consulta.pagina)) || 1, 1), 10_000);
  const [r, pendientes] = await Promise.all([
    leer<CallejeroApi>(`${API_COMERCIO}/callejero?${new URLSearchParams({ q, pagina: String(pagina) })}`, 'No pudimos cargar las calles.'),
    leer<VarianteApi[]>(`${API_COMERCIO}/callejero/por-confirmar`, 'No pudimos cargar los nombres por confirmar.'),
  ]);
  if (!r.ok) return <Problema mensaje={r.mensaje} />;
  const c = r.datos;
  const ultima = Math.max(1, Math.ceil(c.total / c.por_pagina));
  const ir = (n: number) => `/comercio/callejero?${new URLSearchParams({ ...(q && { q }), pagina: String(n) })}`;

  return (
    <div className="space-y-5 text-sm">
      {!pendientes.ok ? (
        <Problema mensaje={pendientes.mensaje} />
      ) : (
        pendientes.datos.length > 0 && (
          <details className={CAJA}>
            <summary className="cursor-pointer text-base font-semibold">Nombres por confirmar ({c.por_confirmar})</summary>
            <p className="mt-2 text-suave">Formas de escribir una calle que se reconocieron solas.</p>
            <ul className="mt-2 divide-y divide-borde">
              {pendientes.datos.map((v) => (
                <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 py-2">
                  <div className="min-w-0">
                    <p>
                      «{v.texto}» es <span className="font-medium">{v.calle}</span>
                    </p>
                    <p className="text-xs text-suave">
                      {[v.justificacion, v.impacto > 0 && `${v.impacto} ${v.impacto === 1 ? 'domicilio' : 'domicilios'}`]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                  </div>
                  {opera && (
                    <Accion
                      accion={confirmarVariante}
                      ocultos={{ variante: v.id }}
                      texto="Confirmar"
                      titulo="Confirmar el nombre"
                      descripcion={`«${v.texto}» se va a tomar siempre como ${v.calle}.`}
                      accesible={v.texto}
                    />
                  )}
                </li>
              ))}
            </ul>
            {c.por_confirmar > pendientes.datos.length && (
              <p className="mt-2 text-suave">Se muestran los primeros {pendientes.datos.length}.</p>
            )}
          </details>
        )
      )}

      <form role="search" className={`${CAJA} flex flex-wrap items-end gap-3`}>
        <div className="min-w-48 flex-1">
          <label htmlFor="c-q" className="font-medium">
            Calle
          </label>
          <input id="c-q" name="q" defaultValue={q} maxLength={120} autoComplete="off" className={CLASE_CAMPO} />
        </div>
        <button type="submit" className={CLASE_BOTON_PRINCIPAL}>
          Buscar
        </button>
        {opera && (
          <Accion
            accion={guardarCalle}
            ocultos={{ calle: '' }}
            texto="Agregar calle"
            titulo="Agregar una calle"
            textoConfirmar="Agregar"
          >
            <CamposCalle />
          </Accion>
        )}
      </form>

      <section aria-label="Calles" className={CAJA}>
        <p className="mb-3 text-suave">
          {q
            ? `${c.total} ${c.total === 1 ? 'calle coincide' : 'calles coinciden'}`
            : `${c.todas} ${c.todas === 1 ? 'calle' : 'calles'} y ${c.variantes} formas de escribirlas`}
        </p>
        {c.calles.length === 0 ? (
          <Vacio>{q ? 'No hay ninguna que coincida.' : 'Todavía no hay calles cargadas.'}</Vacio>
        ) : (
          <ul className="grid gap-x-8 sm:grid-cols-2">
            {c.calles.map((x) => (
              <li key={x.id} className="flex flex-wrap justify-between gap-x-3 border-b border-borde py-2">
                <Link href={`/comercio/callejero/${x.id}`} prefetch={false} className="font-medium text-marca-700 underline">
                  {x.etiqueta}
                </Link>
                <span className="text-suave">
                  {[
                    x.numero_min !== null && x.numero_max !== null && `del ${x.numero_min} al ${x.numero_max}`,
                    !x.activa && 'Inactiva',
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </li>
            ))}
          </ul>
        )}
        {ultima > 1 && (
          <nav aria-label="Páginas" className="mt-4 flex items-center justify-between gap-3">
            {pagina > 1 ? (
              <Link href={ir(pagina - 1)} className={CLASE_BOTON_SECUNDARIO}>
                Anterior
              </Link>
            ) : (
              <span />
            )}
            <span>
              Página {pagina} de {ultima}
            </span>
            {pagina < ultima ? (
              <Link href={ir(pagina + 1)} className={CLASE_BOTON_SECUNDARIO}>
                Siguiente
              </Link>
            ) : (
              <span />
            )}
          </nav>
        )}
      </section>
    </div>
  );
}
