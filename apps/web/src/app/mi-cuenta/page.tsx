import { FileText, Store } from 'lucide-react';
import Link from 'next/link';

import { mensajeAviso } from '@/lib/avisos';
import { claseEstadoDdjj, type CuentaApi } from '@/lib/declaraciones';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { claseEstado } from '@/lib/habilitaciones';
import { haySesion, miCuenta } from '@/lib/portal/api';

import { BOTON, BOTON_SECUNDARIO, Etiqueta, NoSePudo, TARJETA } from './Piezas';

export default async function MiCuenta({ searchParams }: { searchParams: Promise<{ aviso?: string | string[] }> }) {
  const aviso = mensajeAviso((await searchParams).aviso);
  if (!(await haySesion())) return <Entrada aviso={aviso} />;
  const cuenta = await miCuenta();
  return cuenta.ok ? <Tramites cuenta={cuenta.datos} /> : <NoSePudo mensaje={cuenta.mensaje} />;
}

function Entrada({ aviso }: { aviso: string | null }) {
  return (
    <div className="mx-auto max-w-xl">
      <h1 className="text-3xl font-bold tracking-tight text-marca-900">La cuenta de tu comercio</h1>
      <p className="mt-2 text-suave">Seguí tu habilitación y presentá la declaración jurada anual.</p>
      {aviso && (
        <p role="alert" className="mt-5 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm">
          {aviso}
        </p>
      )}
      {/* Rutas del servidor que mandan al ingreso: con <Link> se precargarían. */}
      <div className="mt-6 flex flex-col gap-3 sm:flex-row">
        <a href="/mi-cuenta/ingresar" className={BOTON}>
          Ingresar
        </a>
        <a href="/mi-cuenta/ingresar?crear" className={BOTON_SECUNDARIO}>
          Crear una cuenta
        </a>
      </div>
    </div>
  );
}

function Tramites({ cuenta }: { cuenta: CuentaApi }) {
  return (
    <>
      <h1 className="text-3xl font-bold tracking-tight text-marca-900">Mis trámites</h1>
      <p className="mt-1 break-words text-sm text-suave">
        {cuenta.nombre} · {cuenta.correo}
      </p>
      <div className="mt-6 grid gap-5 lg:grid-cols-2">
        <section aria-labelledby="t-hab" className={TARJETA}>
          <h2 id="t-hab" className="flex items-center gap-2 text-lg font-semibold text-marca-900">
            <Store aria-hidden className="size-5 text-marca-600" />
            Habilitación comercial
          </h2>
          {cuenta.solicitudes.length === 0 ? (
            <p className="mt-3 text-sm text-suave">No hay solicitudes hechas con {cuenta.correo}.</p>
          ) : (
            <ul className="mt-3 divide-y divide-borde">
              {cuenta.solicitudes.map((s) => (
                <li key={s.id}>
                  <Link
                    href={`/mi-cuenta/habilitaciones/${s.id}`}
                    className="flex flex-wrap items-center justify-between gap-2 py-3 hover:text-marca-700"
                  >
                    <span className="min-w-0">
                      <span className="block font-medium">{s.nombre}</span>
                      <span className="block text-sm text-suave">
                        {s.numero} · {fechaHora(s.presentada_en)}
                      </span>
                    </span>
                    <Etiqueta clase={claseEstado(s.estado)}>{s.estado_etiqueta}</Etiqueta>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <a href="/habilitacion" className={`mt-4 ${BOTON_SECUNDARIO}`}>
            Pedir una habilitación
          </a>
        </section>

        <section aria-labelledby="t-ddjj" className={TARJETA}>
          <h2 id="t-ddjj" className="flex items-center gap-2 text-lg font-semibold text-marca-900">
            <FileText aria-hidden className="size-5 text-marca-600" />
            Declaración jurada anual
          </h2>
          {cuenta.declaraciones.length > 0 && (
            <ul className="mt-3 divide-y divide-borde">
              {cuenta.declaraciones.map((d) => (
                <li key={d.id}>
                  <Link
                    href={`/mi-cuenta/declaraciones/${d.id}`}
                    className="flex flex-wrap items-center justify-between gap-2 py-3 hover:text-marca-700"
                  >
                    <span className="min-w-0">
                      <span className="block font-medium">{d.comercio}</span>
                      <span className="block text-sm text-suave">
                        {d.ejercicio}
                        {d.numero && ` · n.º ${d.numero}`}
                        {d.presentada_el && ` · ${fechaCalendario(d.presentada_el)}`}
                      </span>
                    </span>
                    <Etiqueta clase={claseEstadoDdjj(d.estado)}>{d.estado_etiqueta}</Etiqueta>
                  </Link>
                </li>
              ))}
            </ul>
          )}
          {cuenta.ejercicios.length === 0 ? (
            <p className="mt-3 text-sm text-suave">La presentación por internet todavía no está abierta.</p>
          ) : (
            cuenta.ejercicios.map((e) => (
              <div key={e.anio} className="mt-4">
                <p className="text-sm">
                  La presentan los Responsables Inscriptos. Los monotributistas, no. Vence el{' '}
                  <strong>{fechaCalendario(e.vence_el)}</strong>.
                </p>
                {cuenta.declaraciones.some((d) => d.ejercicio === e.anio) ? (
                  <Link href={`/mi-cuenta/declaraciones/nueva?anio=${e.anio}`} className={`mt-3 ${BOTON_SECUNDARIO}`}>
                    Presentar otra {e.anio}
                  </Link>
                ) : (
                  <Link href={`/mi-cuenta/declaraciones/nueva?anio=${e.anio}`} className={`mt-3 ${BOTON}`}>
                    Presentar la declaración {e.anio}
                  </Link>
                )}
              </div>
            ))
          )}
        </section>
      </div>
    </>
  );
}
