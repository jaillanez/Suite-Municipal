import Link from 'next/link';

import { fechaCalendario, fechaHora } from '@/lib/fechas';
import {
  nombreOficina,
  type ExpedienteResumenApi,
  type OficinaApi,
  type PaseApi,
  type PlazoApi,
  type ConservacionApi,
} from '@/lib/expedientes';

const COLOR_ESTADO: Record<string, string> = {
  en_oficina: 'border-marca-600/30 bg-marca-50 text-marca-700',
  en_pase: 'border-amber-300 bg-amber-50 text-amber-800',
  archivado: 'border-borde bg-fondo text-suave',
  agregado: 'border-borde bg-fondo text-suave',
};

export function EstadoEtiqueta({ estado, etiqueta }: { estado: string; etiqueta: string }) {
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${COLOR_ESTADO[estado] ?? ''}`}>
      {etiqueta}
    </span>
  );
}

/** Texto del plazo del paso: cuándo vence y cuánto falta, o hace cuánto venció. */
export function textoPlazo(p: PlazoApi): string {
  const dias = (n: number) => `${n} ${n === 1 ? 'día hábil' : 'días hábiles'}`;
  if (p.vencido) return `Plazo vencido el ${fechaCalendario(p.vence)} (${dias(p.restantes)} de atraso)`;
  if (p.restantes === 0) return `El plazo vence hoy (${fechaCalendario(p.vence)})`;
  return `Vence el ${fechaCalendario(p.vence)} (${p.restantes === 1 ? 'falta' : 'faltan'} ${dias(p.restantes)})`;
}

/** Hasta cuándo conservar un archivado (o que falta definir el plazo de su tipo). */
export function textoConservacion(c: ConservacionApi): string {
  if (c.anios === null || c.hasta === null) return 'Plazo de conservación sin definir para su tipo';
  const anios = `${c.anios} ${c.anios === 1 ? 'año' : 'años'}`;
  return c.cumplido
    ? `Cumplió el plazo de conservación (${anios}) el ${fechaCalendario(c.hasta)}`
    : `Conservar hasta el ${fechaCalendario(c.hasta)} (${anios})`;
}

export function PlazoEtiqueta({ plazo }: { plazo: PlazoApi }) {
  const color = plazo.vencido
    ? 'border-error/40 bg-white text-error'
    : plazo.restantes <= 1
      ? 'border-amber-300 bg-amber-50 text-amber-800'
      : 'border-borde bg-fondo text-suave';
  return (
    <span className={`inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${color}`}>
      {textoPlazo(plazo)}
    </span>
  );
}

/** Lista de expedientes; con `pase`, muestra de dónde viene o a dónde va. */
export function ListaExpedientes({
  filas,
  oficinas,
  vacio,
  sentido,
}: {
  filas: { expediente: ExpedienteResumenApi; pase?: PaseApi }[];
  oficinas: OficinaApi[];
  vacio: string;
  sentido?: 'desde' | 'hacia';
}) {
  if (filas.length === 0) {
    return <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">{vacio}</p>;
  }
  return (
    <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
      {filas.map(({ expediente: e, pase }) => (
        <li key={e.id}>
          <Link
            href={`/expedientes/${e.id}`}
            className="flex flex-col gap-1 px-4 py-3 hover:bg-fondo sm:flex-row sm:items-center sm:justify-between"
          >
            <span className="min-w-0">
              <span className="block font-medium">Expediente {e.identificacion}</span>
              <span className="block text-sm">{e.asunto}</span>
              <span className="block text-xs text-suave">
                Iniciador: {nombreOficina(oficinas, e.oficina_iniciadora)} · Carátula {fechaCalendario(e.fecha_caratula)}
                {' · '}
                {e.ultimo_folio} {e.ultimo_folio === 1 ? 'foja' : 'fojas'}
              </span>
            </span>
            <span className="flex shrink-0 flex-col items-start gap-1 sm:items-end">
              <span className="flex flex-wrap gap-1">
                {e.reservado && (
                  <span className="inline-block rounded-full border border-error/40 bg-white px-2 py-0.5 text-xs font-medium text-error">
                    Reservado
                  </span>
                )}
                <EstadoEtiqueta estado={e.estado} etiqueta={e.estado_etiqueta} />
              </span>
              {e.plazo && <PlazoEtiqueta plazo={e.plazo} />}
              {e.conservacion && (
                <span className={`text-xs ${e.conservacion.cumplido ? 'font-medium text-error' : 'text-suave'}`}>
                  {textoConservacion(e.conservacion)}
                </span>
              )}
              {pase && sentido === 'desde' && (
                <span className="text-xs text-suave">
                  De {nombreOficina(oficinas, pase.desde_oficina)} · {fechaHora(pase.enviado_en)}
                </span>
              )}
              {pase && sentido === 'hacia' && (
                <span className="text-xs text-suave">
                  A {nombreOficina(oficinas, pase.hacia_oficina)} · {fechaHora(pase.enviado_en)}
                </span>
              )}
              {!pase && (
                <span className="text-xs text-suave">
                  En {nombreOficina(oficinas, e.oficina_actual)} · {fechaHora(e.actualizado_en)}
                </span>
              )}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
