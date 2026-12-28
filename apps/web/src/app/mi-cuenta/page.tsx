import { FileText, Store } from 'lucide-react';
import Link from 'next/link';

import { PorPaginas } from '@/components/PorPaginas';
import { elegida, Pestanas } from '@/components/Pestanas';
import { mensajeAviso } from '@/lib/avisos';
import { claseEstadoDdjj, type CuentaApi } from '@/lib/declaraciones';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { claseEstado } from '@/lib/habilitaciones';
import { haySesion, miCuenta } from '@/lib/portal/api';

import { BOTON, BOTON_SECUNDARIO, Etiqueta, NoSePudo, TARJETA } from './Piezas';

type Consulta = { aviso?: string | string[]; ver?: string | string[] };

export default async function MiCuenta({ searchParams }: { searchParams: Promise<Consulta> }) {
  const { aviso, ver } = await searchParams;
  if (!(await haySesion())) return <Entrada aviso={mensajeAviso(aviso)} />;
  const cuenta = await miCuenta();
  return cuenta.ok ? <Tramites cuenta={cuenta.datos} ver={ver} /> : <NoSePudo mensaje={cuenta.mensaje} />;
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

/** Lo que espera algo del comercio, primero. */
function pendientes(cuenta: CuentaApi) {
  return [
    ...cuenta.solicitudes
      .filter((s) => s.estado === 'FALTA_DOCUMENTACION')
      .map((s) => ({ a: `habilitaciones/${s.id}`, que: 'Adjuntar papeles de la habilitación', de: s.nombre })),
    ...cuenta.declaraciones
      .filter((d) => d.estado === 'OBSERVADA')
      .map((d) => ({ a: `declaraciones/${d.id}`, que: `Corregir la declaración ${d.ejercicio}`, de: d.comercio })),
    ...cuenta.declaraciones
      .filter((d) => d.estado === 'BORRADOR')
      .map((d) => ({ a: `declaraciones/${d.id}`, que: `Terminar la declaración ${d.ejercicio}`, de: d.comercio })),
  ];
}

function Tramites({ cuenta, ver }: { cuenta: CuentaApi; ver?: string | string[] }) {
  const pestanas = [
    { clave: 'habilitacion', titulo: 'Habilitación', cantidad: cuenta.solicitudes.length },
    { clave: 'declaracion', titulo: 'Declaración', cantidad: cuenta.declaraciones.length },
    { clave: 'datos', titulo: 'Mis datos' },
  ];
  const actual = elegida(pestanas, ver);
  const porHacer = pendientes(cuenta);
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl font-bold tracking-tight text-marca-900">Mi cuenta</h1>
      {porHacer.length > 0 && (
        <section
          aria-labelledby="t-pend"
          className="mt-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm"
        >
          <h2 id="t-pend" className="font-semibold">
            Para hacer
          </h2>
          <PorPaginas
            porPagina={3}
            renglones={porHacer.map((p) => (
              <li key={p.a} className="py-1">
                <Link href={`/mi-cuenta/${p.a}`} className="font-medium text-marca-700 underline">
                  {p.que}
                </Link>{' '}
                · {p.de}
              </li>
            ))}
          />
        </section>
      )}
      <div className="mt-4">
        <Pestanas base="/mi-cuenta" pestanas={pestanas} actual={actual} />
      </div>
      <div className={`mt-4 ${TARJETA}`}>
        {actual === 'habilitacion' && <Habilitacion cuenta={cuenta} />}
        {actual === 'declaracion' && <Declaracion cuenta={cuenta} />}
        {actual === 'datos' && <MisDatos cuenta={cuenta} />}
      </div>
    </div>
  );
}

const RENGLON = 'flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-3 hover:text-marca-700';

function Habilitacion({ cuenta }: { cuenta: CuentaApi }) {
  return (
    <section aria-label="Habilitación comercial">
      {cuenta.solicitudes.length === 0 && cuenta.solicitudes_por_revisar ? null : cuenta.solicitudes.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-suave">
          <Store aria-hidden className="size-5 shrink-0" />
          No hay solicitudes hechas con {cuenta.correo}.
        </p>
      ) : (
        <PorPaginas
          porPagina={5}
          className="-my-3 divide-y divide-borde"
          renglones={cuenta.solicitudes.map((s) => (
            <li key={s.id}>
              <Link href={`/mi-cuenta/habilitaciones/${s.id}`} className={RENGLON}>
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
        />
      )}
      {cuenta.solicitudes_por_revisar && (
        <p className={`text-sm ${cuenta.solicitudes.length > 0 ? 'mt-6' : ''}`}>
          Hay solicitudes con tu correo y más de un DNI. Comercio tiene que revisarlas para mostrarlas acá. Mientras tanto,
          podés{' '}
          <a href="/seguimiento" className="text-marca-700 underline">
            seguirlas con su código
          </a>
          .
        </p>
      )}
      <a href="/habilitacion" className={`mt-5 ${BOTON_SECUNDARIO}`}>
        Pedir una habilitación
      </a>
    </section>
  );
}

function Declaracion({ cuenta }: { cuenta: CuentaApi }) {
  return (
    <section aria-label="Declaración jurada anual">
      {cuenta.por_abrir.map((e) => (
        <p key={e.anio} className="mb-3 flex items-center gap-2 text-sm">
          <FileText aria-hidden className="size-5 shrink-0" />
          <span>
            La de {e.anio} se presenta desde el <strong>{fechaCalendario(e.abre_el)}</strong> y vence el{' '}
            {fechaCalendario(e.vence_el)}.
          </span>
        </p>
      ))}
      {cuenta.ejercicios.length + cuenta.por_abrir.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-suave">
          <FileText aria-hidden className="size-5 shrink-0" />
          La presentación por internet todavía no está abierta.
        </p>
      )}
      {cuenta.ejercicios.map((e) => {
        const tiene = cuenta.declaraciones.some((d) => d.ejercicio === e.anio);
        return (
          <div key={e.anio} className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm">
              Vence el <strong>{fechaCalendario(e.vence_el)}</strong>.
              <span className="block text-suave">
                La presentan los Responsables Inscriptos, no los monotributistas.
              </span>
            </p>
            <Link href={`/mi-cuenta/declaraciones/nueva?anio=${e.anio}`} className={tiene ? BOTON_SECUNDARIO : BOTON}>
              {tiene ? `Presentar otra ${e.anio}` : `Presentar la declaración ${e.anio}`}
            </Link>
          </div>
        );
      })}
      {cuenta.declaraciones.length > 0 && (
        <PorPaginas
          porPagina={5}
          className="divide-y divide-borde border-t border-borde"
          renglones={cuenta.declaraciones.map((d) => (
            <li key={d.id}>
              <Link href={`/mi-cuenta/declaraciones/${d.id}`} className={RENGLON}>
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
        />
      )}
    </section>
  );
}

function MisDatos({ cuenta }: { cuenta: CuentaApi }) {
  return (
    <section aria-label="Mis datos">
      <dl className="grid gap-4 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-suave">Nombre</dt>
          <dd className="font-medium">{cuenta.nombre}</dd>
        </div>
        <div>
          <dt className="text-suave">Correo</dt>
          <dd className="break-words font-medium">{cuenta.correo}</dd>
        </div>
      </dl>
      <a
        href={`/mi-cuenta/ingresar?clave&volver=${encodeURIComponent('/mi-cuenta?ver=datos')}`}
        className={`mt-5 ${BOTON_SECUNDARIO}`}
      >
        Cambiar la contraseña
      </a>
    </section>
  );
}
