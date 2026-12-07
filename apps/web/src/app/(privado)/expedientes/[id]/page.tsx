import { ArrowRight, FileText, Paperclip } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { folios, nombreOficina, tamanoLegible, type DetalleExpedienteApi, type PaseApi } from '@/lib/expedientes';

import { accesoExpedientes, parametro, type Parametros } from '../datos';
import { EstadoEtiqueta } from '../Lista';
import { AccionesExpediente } from './Acciones';
import { ArmarPedido } from './Pedido';

export const metadata: Metadata = { title: 'Expediente' };

const ID = /^[0-9a-f-]{36}$/i;

export default async function Expediente({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Parametros>;
}) {
  const [resultado, { id }, p] = await Promise.all([accesoExpedientes(), params, searchParams]);
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;

  let detalle: DetalleExpedienteApi | null = null;
  let error = 'El expediente no existe.';
  if (ID.test(id)) {
    try {
      detalle = await llamarApi<DetalleExpedienteApi>(`/api/v1/expedientes/${encodeURIComponent(id)}`);
    } catch (e) {
      error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el expediente.';
    }
  }
  if (!detalle) {
    return (
      <div>
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
        <Link href="/expedientes" className="mt-3 inline-block text-sm text-marca-700 underline">
          Volver a la bandeja
        </Link>
      </div>
    );
  }

  const { expediente: e, pase_pendiente: pendiente } = detalle;
  const of = (codigo: string) => nombreOficina(acceso.oficinas, codigo);
  const pasePorActuacion = new Map<string, PaseApi>(detalle.pases.map((x) => [x.actuacion_id, x]));
  // Pedido de compra del expediente (etapa 7). Si falla la consulta, la sección no se muestra.
  const pedidoId = await llamarApi<{ pedido_id: string | null }>(`/api/v1/compras/expedientes/${e.id}`)
    .then((r) => r.pedido_id)
    .catch(() => undefined);

  return (
    <div className="space-y-6">
      {parametro(p, 'aviso', 20) === 'caratulado' && (
        <p role="status" className="rounded-md border border-exito/30 bg-green-50 px-3 py-2 text-sm text-exito">
          Se registró la carátula {e.identificacion}. El expediente está en {of(e.oficina_actual)}.
        </p>
      )}

      <section aria-labelledby="t-caratula" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="t-caratula" className="text-xl font-semibold">
              Expediente {e.identificacion}
            </h2>
            <p className="mt-1">{e.asunto}</p>
          </div>
          <EstadoEtiqueta estado={e.estado} etiqueta={e.estado_etiqueta} />
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-suave">Iniciador</dt>
            <dd>{of(e.oficina_iniciadora)}</dd>
          </div>
          <div>
            <dt className="text-suave">Fecha de carátula</dt>
            <dd>{fechaCalendario(e.fecha_caratula)}</dd>
          </div>
          <div>
            <dt className="text-suave">{e.estado === 'archivado' ? 'Archivado en' : 'Está en'}</dt>
            <dd className="font-medium">{of(e.oficina_actual)}</dd>
          </div>
          <div>
            <dt className="text-suave">Fojas</dt>
            <dd>
              {e.ultimo_folio}
              {detalle.fojas_iniciales > 0 && (
                <span className="text-suave"> ({detalle.fojas_iniciales} ya en papel al registrarlo)</span>
              )}
            </dd>
          </div>
        </dl>
        <p className="mt-3 text-xs text-suave">
          Registrado por {detalle.creado_por} el {fechaHora(detalle.creado_en)}.
        </p>
        {pendiente && (
          <p className="mt-4 flex flex-wrap items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            En pase de <strong>{of(pendiente.desde_oficina)}</strong>
            <ArrowRight aria-label="a" className="size-4" />
            <strong>{of(pendiente.hacia_oficina)}</strong> desde el {fechaHora(pendiente.enviado_en)}. Falta que lo reciban.
          </p>
        )}
        <div className="mt-4">
          <AccionesExpediente
            detalle={detalle}
            oficinas={acceso.oficinas}
            limites={{
              maxArchivos: acceso.max_adjuntos,
              maxMb: acceso.archivo_max_mb,
              totalMb: acceso.total_max_mb,
              tipos: acceso.tipos_archivo,
            }}
          />
        </div>
      </section>

      {pedidoId !== undefined && (pedidoId || detalle.acciones.actuar) && (
        <section
          aria-labelledby="t-pedido-compra"
          className="flex flex-col gap-2 rounded-lg border border-borde bg-white p-4 sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <h2 id="t-pedido-compra" className="font-semibold">
              Pedido de compra
            </h2>
            <p className="text-sm text-suave">
              {pedidoId
                ? 'Artículos pedidos, presupuestos y cuadro comparativo.'
                : 'Si este expediente es una compra, armá acá el pedido con los artículos y cantidades.'}
            </p>
          </div>
          {pedidoId ? (
            <Link
              href={`/compras/pedidos/${pedidoId}`}
              className="self-start rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo sm:self-center"
            >
              Ver pedido
            </Link>
          ) : (
            <ArmarPedido expediente={e.id} oficinaActual={e.oficina_actual} oficinas={acceso.oficinas} />
          )}
        </section>
      )}

      <section aria-labelledby="t-actuaciones">
        <h2 id="t-actuaciones" className="mb-2 font-semibold">
          Actuaciones <span className="font-normal text-suave">({detalle.actuaciones.length})</span>
        </h2>
        {detalle.actuaciones.length === 0 ? (
          <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
            Todavía no hay actuaciones. La oficina que tiene el expediente agrega la primera (por ejemplo, el pedido).
          </p>
        ) : (
          <ol className="space-y-3">
            {detalle.actuaciones.map((a) => {
              const pase = pasePorActuacion.get(a.id);
              return (
                <li key={a.id} className="rounded-lg border border-borde bg-white p-4">
                  <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                    <p className="font-medium">
                      {a.orden}. {a.tipo_etiqueta}
                      {pase && <> a {of(pase.hacia_oficina)}</>} · {of(a.oficina_codigo)}
                    </p>
                    <p className="text-sm text-suave">
                      {folios(a.folio_desde, a.folio_hasta) || 'Sin foja'} · {fechaHora(a.creada_en)}
                    </p>
                  </div>
                  <p className="mt-2 text-sm whitespace-pre-line">{a.texto}</p>
                  {a.adjuntos.length > 0 && (
                    <ul className="mt-3 flex flex-wrap gap-2">
                      {a.adjuntos.map((x) => (
                        <li key={x.id}>
                          <a
                            href={`/expedientes/${e.id}/adjuntos/${x.id}`}
                            target="_blank"
                            rel="noopener"
                            className="inline-flex items-center gap-1 rounded-md border border-borde px-2 py-1 text-sm hover:bg-fondo"
                          >
                            <Paperclip aria-hidden className="size-3.5" />
                            {x.nombre_archivo}
                            <span className="text-xs text-suave">({tamanoLegible(x.tamano)})</span>
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                  <p className="mt-2 text-xs text-suave">
                    <FileText aria-hidden className="mr-1 inline size-3.5" />
                    {a.autor_nombre}
                    {pase?.recibido_en && ` · Recibido por ${pase.recibido_por} el ${fechaHora(pase.recibido_en)}`}
                    {pase?.anulado_en &&
                      ` · Pase anulado por ${pase.anulado_por} el ${fechaHora(pase.anulado_en)}: ${pase.motivo_anulacion}`}
                    {pase && !pase.recibido_en && !pase.anulado_en && ' · Pendiente de recepción'}
                  </p>
                </li>
              );
            })}
          </ol>
        )}
      </section>

      <Link href="/expedientes" className="inline-block text-sm text-marca-700 underline">
        Volver a la bandeja
      </Link>
    </div>
  );
}
