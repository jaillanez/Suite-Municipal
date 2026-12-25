import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { CLASE_ESTADO, type ComercioApi, ETIQUETA_ESTADO, type PlanApi, type TramiteApi } from '@/lib/rentas';

import { AbrirFicha } from './AbrirFicha';
import { EnlaceRegistro } from './EnlaceRegistro';
import { Impagas } from './Impagas';

export const CAJA = 'rounded-lg border border-borde bg-white p-4';
const LISTA = 'divide-y divide-borde text-sm';
const RENGLON = 'flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0';

/** Una sección de la ficha. El título se ve en la pestaña; acá queda para lectores de pantalla. */
export function Parte({ id, titulo, children }: { id: string; titulo: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={id} className={CAJA}>
      <h2 id={id} className="sr-only">
        {titulo}
      </h2>
      {children}
    </section>
  );
}

export function Vacio({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-suave">{children}</p>;
}

/** Certificados, sellados y demás aranceles, y cómo se pagó cada uno. */
export function Tramites({
  tramites,
  conNombre = false,
  enlaza,
}: {
  tramites: TramiteApi[];
  conNombre?: boolean;
  /** Si quien mira puede abrir la liquidación, que está en Rentas. */
  enlaza: boolean;
}) {
  if (tramites.length === 0) return <Vacio>No hay ninguno liquidado en 1908.</Vacio>;
  return (
    <ul className={LISTA}>
      {tramites.map((t) => (
        <li key={t.id} className={RENGLON}>
          <div className="min-w-0">
            <p className="font-medium">{t.aranceles.join(', ')}</p>
            <p className="text-suave">
              {enlaza ? (
                <Link href={`/rentas/liquidaciones/${t.id}`} prefetch={false} className="text-marca-700 underline">
                  Liquidación {t.numero}
                </Link>
              ) : (
                `Liquidación ${t.numero}`
              )}{' '}
              del {fechaCalendario(t.fecha)}
              {conNombre && `, a nombre de ${t.contribuyente}`}
            </p>
            {!conNombre && t.objeto !== 'ninguno' && (
              <p className="text-xs text-suave">
                {t.objeto === 'inmueble' ? 'Nomenclatura' : 'Comercio n.º'} {t.objeto_numero}
              </p>
            )}
          </div>
          <div className="space-y-1 sm:text-right">
            <p className="font-medium tabular-nums">{pesos(t.importe)}</p>
            {t.recibo && t.pagada_el ? (
              <p>
                {t.medio}, el {fechaCalendario(t.pagada_el)}
                <span className="block text-xs text-suave">Recibo {t.recibo}</span>
              </p>
            ) : (
              <span className={`inline-block rounded-full border px-2 py-0.5 text-xs ${CLASE_ESTADO[t.estado]}`}>
                {ETIQUETA_ESTADO[t.estado]}
              </span>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

const enHabilitaciones = (c: ComercioApi) =>
  c.habilitacion_id ? `/habilitaciones/${c.habilitacion_id}` : `/habilitaciones/solicitudes/${c.solicitud_id}`;

export function Comercios({ comercios, conTitular = false }: { comercios: ComercioApi[]; conTitular?: boolean }) {
  if (comercios.length === 0) return <Vacio>No hay ninguno cargado.</Vacio>;
  return (
    <ul className={LISTA}>
      {comercios.map((c) => (
        <li key={c.id ?? c.solicitud_id} className={RENGLON}>
          <div className="min-w-0">
            {c.id ? (
              <EnlaceRegistro a={`comercios/${c.id}`} className="font-medium text-marca-700 underline">
                {c.nombre}
              </EnlaceRegistro>
            ) : c.solicitud_id ? (
              <Link href={enHabilitaciones(c)} prefetch={false} className="font-medium text-marca-700 underline">
                {c.nombre}
              </Link>
            ) : (
              <span className="font-medium">{c.nombre}</span>
            )}
            <p className="text-suave">
              {[c.numero && `N.º ${c.numero}`, c.rubro, c.domicilio].filter(Boolean).join(' · ')}
            </p>
            {conTitular && c.titular_documento && (
              <div className="text-suave">
                De <AbrirFicha documento={c.titular_documento} nombre={c.titular} ver="comercios" />
              </div>
            )}
            {c.encuadre && <p className="text-xs text-suave">{c.encuadre}</p>}
          </div>
          <div className="sm:text-right">
            {c.baja_el && <p className="text-error">De baja desde el {fechaCalendario(c.baja_el)}</p>}
            {c.id && c.solicitud_id ? (
              <Link href={enHabilitaciones(c)} prefetch={false} className="text-marca-700 underline">
                {c.estado}
              </Link>
            ) : (
              <p>{c.estado}</p>
            )}
            {c.vence_el && <p className="text-xs text-suave">Vence el {fechaCalendario(c.vence_el)}</p>}
          </div>
        </li>
      ))}
    </ul>
  );
}

/** Desde un inmueble, el nombre de quien firmó abre su ficha. */
export function Planes({ planes, abreFicha = false }: { planes: PlanApi[]; abreFicha?: boolean }) {
  return (
    <ul className={LISTA}>
      {planes.map((p) => (
        <Plan key={p.numero} plan={p} abreFicha={abreFicha} />
      ))}
    </ul>
  );
}

function Plan({ plan: p, abreFicha }: { plan: PlanApi; abreFicha: boolean }) {
  const contacto = [p.documento && `DNI o CUIT ${p.documento}`, p.telefono && `Tel. ${p.telefono}`, p.correo].filter(Boolean);
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">
          Plan {p.numero}, de {p.cuotas} cuotas
        </span>
        <Impagas n={p.impagas} />
      </p>
      <div>
        Lo firmó{' '}
        {abreFicha && p.documento ? (
          <AbrirFicha documento={p.documento} nombre={p.suscriptor} />
        ) : (
          p.suscriptor || 'alguien sin nombre cargado'
        )}
        {p.emitido_el && ` el ${fechaCalendario(p.emitido_el)}`}
      </div>
      {contacto.length > 0 && <p className="break-words text-suave">{contacto.join(' · ')}</p>}
      <p className="text-xs text-suave">Dato al {fechaCalendario(p.al)}</p>
    </li>
  );
}
