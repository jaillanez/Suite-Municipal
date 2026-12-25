import type { Metadata } from 'next';

import { EnPaginas } from '@/components/EnPaginas';
import { elegida, Pestanas } from '@/components/Pestanas';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { claseEstado, type SeguimientoHabilitacionApi } from '@/lib/habilitaciones';
import { leerPortal } from '@/lib/portal/api';

import { Etiqueta, NoSePudo, TARJETA, Volver } from '../../Piezas';
import { AdjuntarPapeles } from './AdjuntarPapeles';

export const metadata: Metadata = { title: 'Mi habilitación' };

export default async function MiHabilitacion({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string }>;
}) {
  const id = encodeURIComponent((await params).id);
  const aca = `/mi-cuenta/habilitaciones/${id}`;
  const r = await leerPortal<SeguimientoHabilitacionApi>(`/solicitudes/${id}`, aca);
  if (!r.ok) return <NoSePudo mensaje={r.mensaje} />;
  const s = r.datos;
  const pestanas = [
    ...(s.habilitacion ? [{ clave: 'habilitacion', titulo: 'Habilitación' }] : []),
    { clave: 'solicitud', titulo: 'Solicitud' },
    { clave: 'papeles', titulo: 'Papeles presentados', cantidad: s.archivos.length },
  ];
  const actual = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="mx-auto max-w-3xl">
      <Volver href="/mi-cuenta?ver=habilitacion" />
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        <h1 className="text-2xl font-bold tracking-tight text-marca-900">{s.nombre}</h1>
        <Etiqueta clase={claseEstado(s.estado)}>{s.estado_etiqueta}</Etiqueta>
      </div>
      <p className="mt-1 text-sm text-suave">Solicitud {s.numero}</p>
      {s.motivo && (
        <section className="mt-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm">
          <h2 className="font-semibold">Mensaje del municipio</h2>
          <p className="mt-1 max-h-40 overflow-y-auto whitespace-pre-line">{s.motivo}</p>
        </section>
      )}
      <AdjuntarPapeles id={id} documentos={s.documentos} maxMb={s.archivo_max_mb} puedeCompletar={s.puede_completar} />
      <div className="mt-4">
        <Pestanas base={aca} pestanas={pestanas} actual={actual} />
      </div>
      <section aria-label={pestanas.find((p) => p.clave === actual)?.titulo} className={`mt-4 text-sm ${TARJETA}`}>
        {actual === 'habilitacion' && s.habilitacion && (
          <>
            <p className="flex flex-wrap items-center gap-2">
              <Etiqueta clase={claseEstado(s.habilitacion.estado)}>{s.habilitacion.estado_etiqueta}</Etiqueta>
              {s.habilitacion.vence_el && <span>Vence el {fechaCalendario(s.habilitacion.vence_el)}</span>}
            </p>
            <p className="mt-2">
              Código: <span className="font-mono">{s.habilitacion.codigo}</span>
            </p>
          </>
        )}
        {actual === 'solicitud' && (
          <dl className="grid grid-cols-2 gap-4">
            {[
              ['Domicilio', s.domicilio],
              ['Rubro', s.rubro],
              ['Presentada', fechaHora(s.presentada_en)],
              ['Último cambio', fechaHora(s.actualizado_en)],
            ].map(([etiqueta, valor]) => (
              <div key={etiqueta}>
                <dt className="text-suave">{etiqueta}</dt>
                <dd className="font-medium">{valor}</dd>
              </div>
            ))}
          </dl>
        )}
        {actual === 'papeles' &&
          (s.archivos.length === 0 ? (
            <p className="text-suave">Todavía no hay papeles presentados.</p>
          ) : (
            <EnPaginas porPagina={6} className="-my-2 divide-y divide-borde">
              {s.archivos.map((a, n) => (
                <li key={n} className="py-2">
                  {a}
                </li>
              ))}
            </EnPaginas>
          ))}
      </section>
    </div>
  );
}
