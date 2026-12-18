import {
  Archive,
  ArchiveRestore,
  ArrowRight,
  BadgeCheck,
  Download,
  FileText,
  Paperclip,
  Printer,
  Send,
  Undo2,
} from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  haceDias,
  motivoDelPase,
  providenciaSugerida,
  modeloEnHtml,
  rellenarModelo,
  type CircuitoApi,
  type DisponibilidadApi,
  type ModeloTextoApi,
} from '@/lib/asistente';
import { elegirSugerido } from '@/lib/modelosNota';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import {
  folios,
  nombreOficina,
  tamanoLegible,
  type ActuacionApi,
  type DetalleExpedienteApi,
  type PaseApi,
} from '@/lib/expedientes';

import { accesoExpedientes, parametro, type Parametros } from '../datos';
import { EstadoEtiqueta, textoConservacion } from '../Lista';
import { Accion } from '../../presupuesto/Accion';
import {
  agregarExpediente,
  desagregarExpediente,
  marcarReservado,
  quitarVinculo,
  verificarIntegridad,
  vincularExpediente,
} from '../acciones';
import { TextoConFormato } from '@/components/TextoConFormato';

import { CampoFirma } from './CampoFirma';
import { AccionesExpediente } from './Acciones';
import { PanelAsistente } from './Asistente';
import { BarraCircuito } from './Circuito';
import { BarraFlujo, RequisitosDelPase } from './Flujo';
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
  // Circuito y próximo paso. Si falla la consulta, la pantalla sigue con lo del expediente.
  const [circuito, disponibilidad, listaModelos] = await Promise.all([
    llamarApi<CircuitoApi>(`/api/v1/asistente/expedientes/${e.id}/circuito`).catch(() => null),
    llamarApi<DisponibilidadApi>('/api/v1/asistente/disponibilidad').catch(() => null),
    // Textos sugeridos en gris. Si no se pueden leer, el pase usa el texto de siempre.
    detalle.acciones.actuar
      ? llamarApi<ModeloTextoApi[]>('/api/v1/asistente/modelos').catch(() => [] as ModeloTextoApi[])
      : Promise.resolve([] as ModeloTextoApi[]),
  ]);
  // Asistente de IA: solo si está encendido, configurado y habilitado para la oficina de la persona.
  const ia = disponibilidad?.disponible === true && e.estado !== 'archivado' && !e.reservado;
  const compra = circuito?.compra ?? null;
  const proximo = circuito?.proximo ?? null;
  const flujo = detalle.flujo;
  const paseSugerido =
    !flujo && proximo?.te_toca && proximo.pase_sugerido
      ? { oficina: proximo.pase_sugerido, texto: providenciaSugerida(of(proximo.pase_sugerido), proximo.texto) }
      : null;
  // Qué actuación sigue (el botón lo dice) y su texto sugerido.
  const textoActuacion =
    proximo?.te_toca && proximo.destino === 'expediente' && proximo.accion.startsWith('Agregar')
      ? proximo.accion
      : undefined;
  const modelo = (clave: string) => listaModelos.find((m) => m.clave === clave)?.texto;
  const valores = {
    asunto: e.asunto,
    expediente: e.identificacion,
    oficina: of(e.oficina_actual),
    // Con recorrido, la providencia no repite el texto del próximo paso.
    motivo: flujo ? '' : motivoDelPase(proximo?.pase_sugerido ? proximo.texto : null),
  };
  // Biblioteca de modelos de nota (Configuración), para buscar y elegir al escribir.
  const notas = listaModelos
    .filter((m) => m.uso === 'nota')
    .map((m) => ({
      clave: m.clave,
      titulo: m.titulo,
      texto: m.texto,
      palabras: m.palabras,
      inicio: m.inicio,
      tipo_codigo: m.tipo_codigo,
      oficina_codigo: m.oficina_codigo,
      html: modeloEnHtml(m, valores),
    }));
  const tareaActual = flujo?.pasos.find((p) => p.estado === 'actual')?.tarea;
  const sugerido = elegirSugerido(notas, {
    inicial: detalle.actuaciones.length === 0,
    tipo: e.tipo_codigo ?? flujo?.tipo_codigo ?? null,
    tipoNombre: flujo?.tipo_nombre ?? null,
    oficina: e.oficina_actual,
    oficinaNombre: of(e.oficina_actual),
    textos: [e.asunto, tareaActual ?? '', proximo?.te_toca ? `${proximo.accion} ${proximo.texto}` : ''],
  });
  const modelos = {
    actuacion: rellenarModelo(
      (textoActuacion === 'Agregar la nota inicial' ? modelo('nota_inicial') : modelo('actuacion')) ?? '',
      valores,
    ),
    pase: modelo('pase') ?? 'Pasen las presentes actuaciones a {oficina_destino}{motivo}.',
    valores,
    // Biblioteca de modelos de nota (Configuración), para elegir de una lista al escribir.
    notas,
    // El modelo que corresponde al momento: se pone solo al abrir la nota (se puede cambiar).
    sugerido: sugerido ? { clave: sugerido.modelo.clave, motivo: sugerido.motivo } : null,
  };
  const limites = {
    maxArchivos: acceso.max_adjuntos,
    maxMb: acceso.archivo_max_mb,
    totalMb: acceso.total_max_mb,
    tipos: acceso.tipos_archivo,
  };
  // Las últimas actuaciones a la vista; las anteriores, plegadas.
  const VISIBLES = 5;
  const corte = Math.max(0, detalle.actuaciones.length - VISIBLES);
  const anteriores = detalle.actuaciones.slice(0, corte);
  const recientes = detalle.actuaciones.slice(corte);
  const actuacion = (a: ActuacionApi) => {
                  const pase = pasePorActuacion.get(a.id);
                  const Icono =
                    a.tipo === 'pase'
                      ? Send
                      : a.tipo === 'devolucion'
                        ? Undo2
                        : a.tipo === 'aprobacion'
                          ? BadgeCheck
                          : a.tipo === 'archivo'
                            ? Archive
                            : a.tipo === 'desarchivo'
                              ? ArchiveRestore
                              : FileText;
                  return (
                    <li key={a.id} className="relative">
                      <span
                        aria-hidden
                        className="absolute top-3 -left-[2.3rem] flex size-7 items-center justify-center rounded-full border border-borde bg-white text-marca-700"
                      >
                        <Icono className="size-3.5" />
                      </span>
                      <div className="rounded-lg border border-borde bg-white p-4">
                        <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between">
                          <p className="font-medium">
                            {a.orden}. {a.tipo_etiqueta}
                            {pase && <> a {of(pase.hacia_oficina)}</>} · {of(a.oficina_codigo)}
                          </p>
                          <p className="text-sm text-suave">
                            {folios(a.folio_desde, a.folio_hasta) || 'Sin foja'} · {fechaHora(a.creada_en)}
                          </p>
                        </div>
                        {a.bloques && a.bloques.length > 0 ? (
                          <div className="mt-2">
                            <TextoConFormato bloques={a.bloques} />
                          </div>
                        ) : (
                          <p className="mt-2 text-sm whitespace-pre-line">{a.texto}</p>
                        )}
                        <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs">
                          <a
                            href={`/expedientes/${e.id}/actuaciones/${a.id}/nota/pdf?imprimir=1`}
                            target="_blank"
                            rel="noopener"
                            className="inline-flex items-center gap-1 text-marca-700 underline"
                          >
                            <Printer aria-hidden className="size-3.5" />
                            Imprimir<span className="sr-only"> la actuación {a.orden}</span>
                          </a>
                          <a
                            href={`/expedientes/${e.id}/actuaciones/${a.id}/nota/pdf`}
                            className="inline-flex items-center gap-1 text-marca-700 underline"
                          >
                            <Download aria-hidden className="size-3.5" />
                            PDF<span className="sr-only"> de la actuación {a.orden}</span>
                          </a>
                          <a
                            href={`/expedientes/${e.id}/actuaciones/${a.id}/nota/docx`}
                            className="inline-flex items-center gap-1 text-marca-700 underline"
                          >
                            <Download aria-hidden className="size-3.5" />
                            Word<span className="sr-only"> de la actuación {a.orden} (copia para editar)</span>
                          </a>
                        </p>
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
                        {a.firmada && (
                          <p className="mt-2 inline-flex items-center gap-1 rounded-full bg-green-50 px-2 py-0.5 text-xs font-medium text-exito">
                            <BadgeCheck aria-hidden className="size-3.5" />
                            Firmada electrónicamente por {a.autor_nombre}
                          </p>
                        )}
                        <p className="mt-2 text-xs text-suave">
                          {a.autor_nombre}
                          {pase?.recibido_en && ` · Recibido por ${pase.recibido_por} el ${fechaHora(pase.recibido_en)}`}
                          {pase?.anulado_en &&
                            ` · Pase anulado por ${pase.anulado_por} el ${fechaHora(pase.anulado_en)}: ${pase.motivo_anulacion}`}
                          {pase && !pase.recibido_en && !pase.anulado_en && ' · Pendiente de recepción'}
                          {a.huella && (
                            <span title={`Huella de integridad: ${a.huella}`}> · Huella {a.huella.slice(0, 8)}</span>
                          )}
                        </p>
                      </div>
                    </li>
                  );
                };
  const hayMasAcciones =
    detalle.acciones.actuar ||
    detalle.acciones.anular_pase ||
    detalle.acciones.desarchivar ||
    (detalle.acciones.asignar_tipo && acceso.tipos_tramite.length > 0);
  // Sin botones: se explica por qué y qué hacer, en vez de dejar la pantalla sin salida.
  const sinAcciones =
    e.estado !== 'archivado' && e.estado !== 'agregado' && !detalle.acciones.actuar && !detalle.acciones.recibir;
  const principal = detalle.vinculos.find((v) => v.sentido === 'agregado_a') ?? null;
  const oficinaQueActua = pendiente ? pendiente.hacia_oficina : e.oficina_actual;

  return (
    <div className="space-y-6">
      {parametro(p, 'aviso', 20) === 'caratulado' && (
        <p role="status" className="rounded-md border border-exito/30 bg-green-50 px-3 py-2 text-sm text-exito">
          Se registró la carátula {e.identificacion}. El expediente está en {of(e.oficina_actual)}.
        </p>
      )}

      {detalle.reserva && (
        <p role="note" className="rounded-md border border-error/40 bg-white px-3 py-2 text-sm">
          <strong className="text-error">Expediente reservado.</strong> Lo ven solo Mesa de Entradas y las oficinas por las
          que pasó; el asistente de IA no lo procesa. Motivo: {detalle.reserva.motivo} ({detalle.reserva.por},{' '}
          {fechaHora(detalle.reserva.desde)}).
        </p>
      )}

      <section aria-labelledby="t-caratula" className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <h2 id="t-caratula" className="text-xl font-semibold">
              Expediente {e.identificacion}
            </h2>
            <p className="mt-1 text-lg">{e.asunto}</p>
          </div>
          <EstadoEtiqueta estado={e.estado} etiqueta={e.estado_etiqueta} />
        </div>
        <p className="mt-3 text-sm">
          {e.estado === 'archivado' ? 'Archivado en ' : 'Está en '}
          <strong>{of(e.oficina_actual)}</strong>
          {e.estado !== 'archivado' && circuito && <span className="text-suave"> · {haceDias(circuito.dias_en_oficina)}</span>}
          {compra?.importe_adjudicado && (
            <>
              {' '}
              · Compra por <strong>{pesos(compra.importe_adjudicado)}</strong>
            </>
          )}
        </p>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-suave">Tipo de trámite</dt>
            <dd>{flujo ? flujo.tipo_nombre : 'Sin tipo'}</dd>
          </div>
          <div>
            <dt className="text-suave">Iniciador</dt>
            <dd>{of(e.oficina_iniciadora)}</dd>
          </div>
          {e.conservacion && (
            <div>
              <dt className="text-suave">Conservación</dt>
              <dd className={e.conservacion.cumplido ? 'text-error' : ''}>{textoConservacion(e.conservacion)}</dd>
            </div>
          )}
          <div>
            <dt className="text-suave">Fecha de carátula</dt>
            <dd>{fechaCalendario(e.fecha_caratula)}</dd>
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
        {circuito?.parado && e.estado !== 'archivado' && (
          <p role="status" className="mt-4 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            Lleva {circuito.dias_en_oficina} días en <strong>{of(e.oficina_actual)}</strong> sin moverse (se avisa a partir
            de {circuito.dias_parado} días).
          </p>
        )}
        {pendiente && (
          <p className="mt-4 flex flex-wrap items-center gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
            En pase de <strong>{of(pendiente.desde_oficina)}</strong>
            <ArrowRight aria-label="a" className="size-4" />
            <strong>{of(pendiente.hacia_oficina)}</strong> desde el {fechaHora(pendiente.enviado_en)}. Falta que lo reciban.
          </p>
        )}
      </section>

      {flujo ? <BarraFlujo flujo={flujo} nombre={of} oficinas={acceso.oficinas} /> : circuito && <BarraCircuito etapas={circuito.etapas} />}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-6">
          <section
            aria-labelledby="t-proximo"
            className={`rounded-lg border p-4 ${proximo?.te_toca ? 'border-marca-600 bg-marca-50' : 'border-borde bg-white'}`}
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="t-proximo" className="font-semibold">
                Próximo paso
              </h2>
              {proximo?.te_toca && (
                <span className="rounded-full bg-marca-600 px-2 py-0.5 text-xs font-medium text-white">Le toca a tu oficina</span>
              )}
            </div>
            {e.estado === 'archivado' ? (
              <p className="mt-2 text-sm">El expediente está archivado.</p>
            ) : e.estado === 'agregado' ? (
              <p className="mt-2 text-sm">
                Está agregado
                {principal ? (
                  <>
                    {' '}
                    al expediente{' '}
                    <Link href={`/expedientes/${principal.expediente_id}`} className="font-medium underline">
                      {principal.identificacion}
                    </Link>
                  </>
                ) : (
                  ' a otro expediente'
                )}
                : se actúa en el principal.
              </p>
            ) : proximo ? (
              <p className="mt-2">
                {proximo.texto}
                {proximo.oficina && !proximo.te_toca && (
                  <span className="text-suave"> · lo tiene que hacer {of(proximo.oficina)}</span>
                )}
                {proximo.pase_sugerido && (
                  <span className="text-suave"> a {of(proximo.pase_sugerido)}</span>
                )}
                .
              </p>
            ) : (
              <p className="mt-2 text-sm text-suave">No pudimos calcular el próximo paso. Podés seguir con las acciones del expediente.</p>
            )}
            {flujo && e.estado === 'en_oficina' && <RequisitosDelPase flujo={flujo} nombre={of} />}
            <div className="mt-4 flex flex-wrap gap-2">
              {proximo?.te_toca && proximo.destino === 'pedido' && compra && (
                <Link
                  href={`/compras/pedidos/${compra.pedido_id}`}
                  className="rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-marca-700"
                >
                  {proximo.accion || 'Ir al pedido para hacerlo'}
                </Link>
              )}
              {sinAcciones && (
                <div role="note" className="w-full rounded-md border border-borde bg-fondo px-3 py-2 text-sm">
                  <p>
                    {pendiente ? (
                      <>
                        El expediente va en pase a <strong>{of(oficinaQueActua)}</strong>. Cuando esa oficina lo reciba,
                        sus integrantes pueden agregar actuaciones, adjuntar archivos y darle pase.
                      </>
                    ) : (
                      <>
                        Solo los integrantes de <strong>{of(oficinaQueActua)}</strong> pueden agregar actuaciones,
                        adjuntar archivos y darle pase. Vos no figurás como integrante de esa oficina, por eso no ves
                        esos botones.
                      </>
                    )}
                  </p>
                  {acceso.gestiona && (
                    <Link href="/expedientes/oficinas" className="mt-2 inline-block text-marca-700 underline">
                      Sumar integrantes a {of(oficinaQueActua)} en Oficinas e integrantes
                    </Link>
                  )}
                </div>
              )}
              <AccionesExpediente
                detalle={detalle}
                oficinas={acceso.oficinas}
                limites={limites}
                paseSugerido={paseSugerido}
                ia={ia}
                textoActuacion={textoActuacion}
                modelos={modelos}
                tipos={acceso.tipos_tramite}
                firma={acceso.firma}
                destacar={
                  paseSugerido || (flujo?.listo_para_pasar && (flujo.siguiente || flujo.caminos?.length))
                    ? 'pase'
                    : proximo?.accion === 'Registrar la aprobación'
                      ? 'aprobacion'
                      : proximo?.te_toca && proximo.destino === 'pedido' && compra
                        ? null
                        : 'actuacion'
                }
              />
            </div>
          </section>

          <section aria-labelledby="t-actuaciones">
            <h2 id="t-actuaciones" className="mb-3 font-semibold">
              Actuaciones <span className="font-normal text-suave">({detalle.actuaciones.length})</span>
            </h2>
            {detalle.actuaciones.length === 0 ? (
              <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
                Todavía no hay actuaciones. La oficina que tiene el expediente agrega la primera (por ejemplo, el pedido).
              </p>
            ) : (
              <>
                {anteriores.length > 0 && (
                  <details className="mb-4 rounded-md border border-borde bg-white">
                    <summary className="cursor-pointer px-4 py-2 text-sm text-marca-700">
                      Ver {anteriores.length === 1 ? 'la actuación anterior' : `las ${anteriores.length} actuaciones anteriores`}
                    </summary>
                    <ol className="relative space-y-4 border-l-2 border-borde px-4 pt-2 pb-4 pl-6">
                      {anteriores.map(actuacion)}
                    </ol>
                  </details>
                )}
                <ol className="relative space-y-4 border-l-2 border-borde pl-6">{recientes.map(actuacion)}</ol>
              </>
            )}
          </section>
        </div>

        <aside className="space-y-6">
          {ia && <PanelAsistente expediente={e.id} />}
          {compra ? (
            <section aria-labelledby="t-compra" className="rounded-lg border border-borde bg-white p-4">
              <h2 id="t-compra" className="font-semibold">
                Datos de la compra
              </h2>
              <dl className="mt-3 space-y-2 text-sm">
                <div className="flex justify-between gap-2">
                  <dt className="text-suave">Pedido</dt>
                  <dd>{compra.pedido}</dd>
                </div>
                {compra.importe_adjudicado && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-suave">Adjudicado</dt>
                    <dd>{pesos(compra.importe_adjudicado)}</dd>
                  </div>
                )}
                {compra.preventiva && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-suave">Preventiva</dt>
                    <dd>{compra.preventiva}</dd>
                  </div>
                )}
                {compra.decreto && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-suave">Decreto</dt>
                    <dd>{compra.decreto}</dd>
                  </div>
                )}
                {compra.orden_pago && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-suave">Orden de pago</dt>
                    <dd>{compra.orden_pago}</dd>
                  </div>
                )}
              </dl>
              <Link
                href={`/compras/pedidos/${compra.pedido_id}`}
                className="mt-4 inline-block rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo"
              >
                Ver pedido, presupuestos y pagos
              </Link>
            </section>
          ) : (
            circuito &&
            detalle.acciones.actuar &&
            // Con tipo de trámite, solo si el recorrido pide el pedido de compra en este paso.
            (!flujo || flujo.requisitos.some((r) => r.clave === 'pedido_confirmado')) && (
              <section aria-labelledby="t-pedido-compra" className="rounded-lg border border-borde bg-white p-4">
                <h2 id="t-pedido-compra" className="font-semibold">
                  ¿Es una compra?
                </h2>
                <p className="mt-1 text-sm text-suave">
                  Armá el pedido con los artículos y cantidades. El sistema sigue el circuito y te dice qué falta en cada paso.
                </p>
                <div className="mt-3">
                  <ArmarPedido expediente={e.id} oficinaActual={e.oficina_actual} oficinas={acceso.oficinas} />
                </div>
              </section>
            )
          )}

          {(detalle.vinculos.length > 0 || detalle.acciones.vincular || detalle.acciones.agregar) && (
            <section aria-labelledby="t-vinculos" className="rounded-lg border border-borde bg-white p-4">
              <h2 id="t-vinculos" className="text-sm font-semibold">
                Expedientes vinculados
              </h2>
              {detalle.vinculos.length === 0 ? (
                <p className="mt-2 text-sm text-suave">Ninguno.</p>
              ) : (
                <ul className="mt-2 space-y-2 text-sm">
                  {detalle.vinculos.map((v) => (
                    <li key={v.id} className="rounded-md border border-borde p-2">
                      <p>
                        <span className="text-suave">
                          {v.sentido === 'agregado_aqui'
                            ? 'Agregado a este: '
                            : v.sentido === 'agregado_a'
                              ? 'Este está agregado a: '
                              : 'Vinculado con: '}
                        </span>
                        <Link href={`/expedientes/${v.expediente_id}`} className="font-medium underline">
                          {v.identificacion}
                        </Link>
                      </p>
                      <p className="text-suave">{v.asunto}</p>
                      <p className="text-xs text-suave">
                        {v.motivo} · {v.creado_por}, {fechaHora(v.creado_en)}
                      </p>
                      {v.sentido === 'vinculo' && detalle.acciones.vincular && (
                        <div className="mt-1">
                          <Accion
                            accion={quitarVinculo}
                            ocultos={{ id: e.id, vinculo: v.id }}
                            texto="Quitar vínculo"
                            accesible={`con ${v.identificacion}`}
                            titulo={`Quitar el vínculo con ${v.identificacion}`}
                            descripcion="Los dos expedientes siguen igual; solo deja de mostrarse la relación. Queda registrado."
                            observacion="obligatoria"
                            etiquetaObservacion="Motivo"
                            textoConfirmar="Quitar vínculo"
                          />
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                {detalle.acciones.vincular && (
                  <Accion
                    accion={vincularExpediente}
                    ocultos={{ id: e.id }}
                    texto="Vincular expediente"
                    titulo="Vincular con otro expediente"
                    descripcion="Deja anotado que los dos expedientes están relacionados. Cada uno sigue su camino."
                    observacion="obligatoria"
                    etiquetaObservacion="Motivo"
                    textoConfirmar="Vincular"
                  >
                    <CampoOtroExpediente id="v-otro" />
                  </Accion>
                )}
                {detalle.acciones.agregar && (
                  <Accion
                    accion={agregarExpediente}
                    ocultos={{ id: e.id }}
                    texto="Agregar un expediente"
                    titulo="Agregar otro expediente a este"
                    descripcion="El otro expediente tiene que estar en tu oficina. Se une a este: deja de circular solo y sus fojas se cuentan a continuación de las de este. Solo Mesa de Entradas puede separarlo después."
                    observacion="obligatoria"
                    etiquetaObservacion="Motivo"
                    textoConfirmar="Agregar"
                  >
                    <CampoOtroExpediente id="ag-otro" />
                    <CampoFirma firma={acceso.firma} id="ag-firma" />
                  </Accion>
                )}
              </div>
            </section>
          )}

          <section aria-labelledby="t-mas" className="rounded-lg border border-borde bg-white p-4">
            <h2 id="t-mas" className="text-sm font-semibold">
              Otras acciones
            </h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {hayMasAcciones && (
                <AccionesExpediente
                  detalle={detalle}
                  oficinas={acceso.oficinas}
                  limites={limites}
                  parte="secundaria"
                  tipos={acceso.tipos_tramite}
                  firma={acceso.firma}
                />
              )}
              <a
                href={`/expedientes/${e.id}/pdf`}
                className="inline-flex items-center gap-1.5 rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
              >
                <Download aria-hidden className="h-4 w-4" />
                Descargar expediente completo (PDF)
              </a>
              {detalle.acciones.desagregar && (
                <Accion
                  accion={desagregarExpediente}
                  ocultos={{ id: e.id }}
                  texto="Desagregar"
                  titulo={`Desagregar el expediente ${e.identificacion}`}
                  descripcion="Vuelve a circular solo, en la oficina que tiene el expediente principal. Las fojas ya contadas en el principal quedan como están."
                  observacion="obligatoria"
                  etiquetaObservacion="Motivo"
                  textoConfirmar="Desagregar"
                >
                  <CampoFirma firma={acceso.firma} id="des-firma" />
                </Accion>
              )}
              {acceso.gestiona && (
                <Accion
                  accion={marcarReservado}
                  ocultos={{ id: e.id, reservado: e.reservado ? 'no' : 'si' }}
                  texto={e.reservado ? 'Quitar la reserva' : 'Marcar como reservado'}
                  titulo={e.reservado ? 'Quitar la reserva del expediente' : 'Marcar el expediente como reservado'}
                  descripcion={
                    e.reservado
                      ? 'Lo volverán a ver los administradores que consultan todos los expedientes, y el asistente de IA podrá procesarlo.'
                      : 'Solo lo verán Mesa de Entradas y las oficinas por las que pasó (los administradores que consultan todo, no). El asistente de IA no lo procesa. El motivo queda registrado.'
                  }
                  observacion="obligatoria"
                  etiquetaObservacion="Motivo"
                  textoConfirmar={e.reservado ? 'Quitar la reserva' : 'Marcar como reservado'}
                />
              )}
              <Accion
                accion={verificarIntegridad}
                ocultos={{ id: e.id }}
                texto="Verificar integridad"
                titulo="Verificar la integridad del expediente"
                descripcion="El sistema vuelve a calcular la huella de cada actuación y de cada archivo y la compara con la que guardó al agregarlos. Si alguien cambió, borró o reordenó algo por fuera del sistema, lo avisa."
                textoConfirmar="Verificar"
              />
            </div>
          </section>
        </aside>
      </div>

      <Link href="/expedientes" className="inline-block text-sm text-marca-700 underline">
        Volver a la bandeja
      </Link>
    </div>
  );
}

function CampoOtroExpediente({ id }: { id: string }) {
  return (
    <>
      <label htmlFor={id} className="mt-4 block text-sm font-medium">
        Número del otro expediente
      </label>
      <input
        id={id}
        name="otro"
        required
        maxLength={40}
        placeholder="Por ejemplo 12-INT-2026"
        className="mt-1 w-full rounded-md border border-borde px-3 py-2"
      />
    </>
  );
}
