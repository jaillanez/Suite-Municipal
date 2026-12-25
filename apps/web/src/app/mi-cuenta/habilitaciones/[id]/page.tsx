import type { Metadata } from 'next';

import { CompletarPapeles } from '@/components/habilitaciones/CompletarPapeles';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { claseEstado, type SeguimientoHabilitacionApi } from '@/lib/habilitaciones';
import { leerPortal } from '@/lib/portal/api';

import { completarMiSolicitud } from '../../acciones';
import { Etiqueta, NoSePudo, TARJETA, Volver } from '../../Piezas';

export const metadata: Metadata = { title: 'Mi habilitación' };

export default async function MiHabilitacion({ params }: { params: Promise<{ id: string }> }) {
  const id = encodeURIComponent((await params).id);
  const r = await leerPortal<SeguimientoHabilitacionApi>(`/solicitudes/${id}`, `/mi-cuenta/habilitaciones/${id}`);
  if (!r.ok) return <NoSePudo mensaje={r.mensaje} />;
  const s = r.datos;
  return (
    <div className="mx-auto max-w-3xl">
      <Volver />
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-marca-900">{s.nombre}</h1>
        <Etiqueta clase={claseEstado(s.estado)}>{s.estado_etiqueta}</Etiqueta>
      </div>
      <p className="mt-1 text-sm text-suave">
        Solicitud {s.numero} · {s.domicilio} · {s.rubro}
      </p>
      <p className="mt-1 text-sm text-suave">
        Presentada el {fechaHora(s.presentada_en)}. Último cambio: {fechaHora(s.actualizado_en)}.
      </p>
      {s.motivo && (
        <section className="mt-5 rounded-2xl border border-amber-300 bg-amber-50 p-5">
          <h2 className="font-semibold">Mensaje del municipio</h2>
          <p className="mt-1 whitespace-pre-line text-sm">{s.motivo}</p>
        </section>
      )}
      {s.habilitacion && (
        <section className={`mt-5 ${TARJETA}`}>
          <h2 className="font-semibold">Habilitación</h2>
          <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
            <Etiqueta clase={claseEstado(s.habilitacion.estado)}>{s.habilitacion.estado_etiqueta}</Etiqueta>
            {s.habilitacion.vence_el && <span>Vence el {fechaCalendario(s.habilitacion.vence_el)}</span>}
          </p>
          <p className="mt-2 text-sm">
            Código: <span className="font-mono">{s.habilitacion.codigo}</span>
          </p>
        </section>
      )}
      <CompletarPapeles
        enviar={completarMiSolicitud.bind(null, id)}
        documentos={s.documentos}
        maxMb={s.archivo_max_mb}
        puedeCompletar={s.puede_completar}
      />
      <section className={`mt-5 ${TARJETA}`}>
        <h2 className="font-semibold">Papeles presentados</h2>
        {s.archivos.length === 0 ? (
          <p className="mt-2 text-sm text-suave">Todavía no hay papeles presentados.</p>
        ) : (
          <ul className="mt-2 divide-y divide-borde text-sm">
            {s.archivos.map((a) => (
              <li key={a} className="py-2">
                {a}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
