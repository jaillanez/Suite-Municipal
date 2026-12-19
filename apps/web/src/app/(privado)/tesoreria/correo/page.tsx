import type { Metadata } from 'next';
import Link from 'next/link';

import { type BandejaCorreoApi, type CorreoConfigApi, type MensajeCorreoApi, tamanio } from '@/lib/bancos';
import { fechaHora } from '@/lib/fechas';

import { LeerCorreo, RevisarCorreo, SubirLiquidacion } from '../FormulariosCorreo';
import { accesoBancos, leer } from '../datos';

export const metadata: Metadata = { title: 'Liquidaciones por correo' };

const FILTROS = [
  { valor: 'pendiente', etiqueta: 'Pendientes' },
  { valor: 'revisado', etiqueta: 'Revisadas' },
  { valor: 'descartado', etiqueta: 'Descartadas' },
  { valor: 'todos', etiqueta: 'Todas' },
] as const;

function Mensaje({ m, opera }: { m: MensajeCorreoApi; opera: boolean }) {
  return (
    <li className={`rounded-lg border border-borde bg-white p-3 text-sm ${m.estado === 'descartado' ? 'text-suave' : ''}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium break-words">{m.asunto || '(sin asunto)'}</p>
          <p className="text-xs break-words text-suave">
            {m.carpeta && <span className="font-medium">{m.carpeta.replace(/^INBOX\./, '')} · </span>}
            {m.carpeta === 'Subida a mano'
              ? `${m.remitente} el ${fechaHora(m.leido_en)}`
              : `De ${m.remitente} · ${m.recibido_en ? `recibido el ${fechaHora(m.recibido_en)}` : `leído el ${fechaHora(m.leido_en)}`}`}
          </p>
          <p className={`mt-1 text-xs ${m.estado === 'pendiente' ? 'text-amber-900' : ''}`}>
            {m.estado_etiqueta}
            {m.revisado_por && m.revisado_en && ` por ${m.revisado_por} el ${fechaHora(m.revisado_en)}`}
            {m.nota && ` · ${m.nota}`}
          </p>
        </div>
        {opera && (
          <div className="flex flex-wrap gap-2">
            <RevisarCorreo mensaje={m} />
          </div>
        )}
      </div>
      {m.adjuntos.length > 0 ? (
        <ul className="mt-2 flex flex-wrap gap-2" aria-label="Adjuntos">
          {m.adjuntos.map((a) => (
            <li key={a.id}>
              <a
                href={`/tesoreria/correo/adjunto?m=${m.id}&a=${a.id}`}
                className="inline-block rounded-md border border-borde px-2 py-1 text-xs underline hover:bg-fondo"
              >
                {a.nombre} ({tamanio(a.tamanio)})
              </a>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-xs text-suave">Sin adjuntos.</p>
      )}
      {m.omitidos.length > 0 && (
        <p className="mt-1 text-xs text-amber-900">No se guardaron: {m.omitidos.join(', ')}. Buscalos en el correo.</p>
      )}
      {m.texto && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-suave">
            {m.carpeta === 'Subida a mano' ? 'Ver el detalle' : 'Ver el texto del correo'}
          </summary>
          <p className="mt-1 max-h-64 overflow-y-auto rounded-md bg-fondo p-2 text-xs whitespace-pre-wrap">{m.texto}</p>
        </details>
      )}
    </li>
  );
}

export default async function LiquidacionesPorCorreo({
  searchParams,
}: {
  searchParams: Promise<{ estado?: string }>;
}) {
  const q = await searchParams;
  const acceso = await accesoBancos();
  if (!acceso.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {acceso.mensaje}
      </p>
    );
  }
  if (!acceso.datos.ve) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4">
        La bandeja de liquidaciones la consultan Tesorería, Contaduría y Auditoría.
      </p>
    );
  }
  const estado = FILTROS.some((f) => f.valor === q.estado) ? (q.estado as string) : 'pendiente';
  const filtro = estado === 'todos' ? '' : `?estado=${estado}`;
  const [config, bandeja] = await Promise.all([
    leer<CorreoConfigApi>('/api/v1/bancos/correo/config', 'No pudimos cargar la configuración del correo.'),
    leer<BandejaCorreoApi>(`/api/v1/bancos/correo/mensajes${filtro}`, 'No pudimos cargar la bandeja.'),
  ]);
  const c = config.ok ? config.datos : null;
  return (
    <div className="space-y-5">
      <section className="rounded-lg border border-borde bg-white p-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="font-semibold">Liquidaciones por correo</h2>
            <p className="mt-1 text-sm text-suave">
              Los correos de liquidaciones que llegan al correo configurado (por ejemplo, Pago Fácil) quedan acá con sus
              adjuntos. Las que se bajan de una página (por ejemplo Pago Fácil o Plus Pago) se suben con «Subir liquidación».
              Revisá cada una, cargá la liquidación en 1908 y marcala como revisada.
            </p>
          </div>
          {bandeja.ok && bandeja.datos.opera && (
            <div className="flex flex-wrap gap-2">
              <SubirLiquidacion />
              {c?.servidor && <LeerCorreo />}
            </div>
          )}
        </div>
        {!c ? (
          <p role="alert" className="mt-3 text-sm text-error">
            {!config.ok && config.mensaje}
          </p>
        ) : !c.servidor ? (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            Todavía no está configurado el correo. Se carga en{' '}
            <Link href="/tesoreria/configuracion#t-correo" className="underline">
              Tesorería → Configuración
            </Link>
            .
          </p>
        ) : (
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-suave">Correo</dt>
              <dd className="break-words">{c.usuario}</dd>
            </div>
            <div>
              <dt className="text-suave">Lectura diaria</dt>
              <dd>
                {c.activo && c.programada
                  ? `Todos los días a las ${c.hora}`
                  : c.activo
                    ? 'Prendida, pero el servidor todavía no tiene activada la lectura programada'
                    : 'Apagada (se puede usar «Leer ahora»)'}
              </dd>
            </div>
            <div>
              <dt className="text-suave">Última lectura</dt>
              <dd className={c.ultimo_ok === false ? 'text-error' : ''}>
                {c.ultima_lectura_en ? `${fechaHora(c.ultima_lectura_en)}: ${c.ultimo_resultado}` : 'Todavía no se leyó.'}
              </dd>
            </div>
          </dl>
        )}
      </section>

      <nav aria-label="Filtrar la bandeja" className="flex flex-wrap gap-2">
        {FILTROS.map((f) => (
          <Link
            key={f.valor}
            href={`/tesoreria/correo?estado=${f.valor}`}
            aria-current={estado === f.valor ? 'page' : undefined}
            className={`rounded-full border px-3 py-1 text-sm ${
              estado === f.valor ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
            }`}
          >
            {f.etiqueta}
            {f.valor === 'pendiente' && bandeja.ok && ` (${bandeja.datos.pendientes})`}
          </Link>
        ))}
      </nav>

      {!bandeja.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {bandeja.mensaje}
        </p>
      ) : bandeja.datos.mensajes.length === 0 ? (
        <p className="rounded-lg border border-borde bg-white p-3 text-sm text-suave">
          {estado === 'pendiente' ? 'No hay liquidaciones pendientes de revisión.' : 'No hay correos en esta lista.'}
        </p>
      ) : (
        <ul className="space-y-2">
          {bandeja.datos.mensajes.map((m) => (
            <Mensaje key={m.id} m={m} opera={bandeja.datos.opera} />
          ))}
        </ul>
      )}
    </div>
  );
}
