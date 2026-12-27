import type { Metadata } from 'next';
import Link from 'next/link';

import { elegida, Pestanas } from '@/components/Pestanas';
import { PorPaginas } from '@/components/PorPaginas';
import { descripcion, type FichaTitularApi, MARCA_BOLETA, MARCA_PLAN, marcaAntena } from '@/lib/antenas';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Cargos } from '../../Cargos';
import { ANTENAS, leer } from '../../datos';
import { Dato, ErrorDeCarga, Estado, Vacio } from '../../Partes';
import { FormTitular } from '../FormTitular';

export const metadata: Metadata = { title: 'Contribuyente · Antenas' };

const FILA = 'flex flex-wrap items-center justify-between gap-2 px-4 py-2.5';
const LISTA = 'divide-y divide-borde rounded-md border border-borde bg-white text-sm';

export default async function FichaContribuyente({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[]>>;
}) {
  const [{ id }, { ver }] = await Promise.all([params, searchParams]);
  const r = await leer<FichaTitularApi>(
    `${ANTENAS}/titulares/${encodeURIComponent(id)}`,
    'No pudimos cargar el contribuyente.',
  );
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const f = r.datos;
  const t = f.titular;
  const pestanas = [
    { clave: 'cuenta', titulo: 'Cuenta', cantidad: f.cargos.length },
    { clave: 'planes', titulo: 'Planes', cantidad: f.planes.length },
    { clave: 'boletas', titulo: 'Boletas', cantidad: f.boletas.length },
    { clave: 'antenas', titulo: 'Antenas', cantidad: f.antenas.length },
    { clave: 'datos', titulo: 'Datos' },
  ];
  const actual = elegida(pestanas, ver);
  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-borde bg-white p-4">
        <div className="min-w-0">
          <h2 className="text-lg font-semibold">{t.nombre}</h2>
          <p className="text-sm text-suave">CUIT {t.cuit}</p>
        </div>
        <p className="text-sm sm:text-right">
          <span className="block text-xs text-suave">Deuda vencida a hoy</span>
          <span className="text-lg font-semibold tabular-nums">{pesos(f.vencida)}</span>
        </p>
      </header>
      <Pestanas base={`/antenas/contribuyentes/${t.id}`} pestanas={pestanas} actual={actual} />
      {actual === 'cuenta' && (
        <Cargos
          cargos={f.cargos}
          acceso={f.acceso}
          conAntena
          plan={{ soloVencidas: f.solo_vencidas, cuotasMaximas: f.cuotas_maximas, diasPrimera: f.dias_primera_cuota }}
        />
      )}
      {actual === 'planes' &&
        (f.planes.length === 0 ? (
          <Vacio>No tiene planes de pago. Se arman desde Cuenta, marcando la deuda.</Vacio>
        ) : (
          <PorPaginas
            className={LISTA}
            renglones={f.planes.map((p) => (
              <li key={p.id} className={FILA}>
                <div>
                  <Link href={`/antenas/planes/${p.id}`} className="font-medium text-marca-700 underline">
                    Plan {p.numero}
                  </Link>
                  <p className="text-xs text-suave">
                    {fechaCalendario(p.fecha)} · {p.modalidad === 'contado' ? 'Contado' : `${p.pagadas} de ${p.cuotas} cuotas pagas`}
                  </p>
                </div>
                <span className="flex items-center gap-3">
                  <span className="tabular-nums">{pesos(p.total)}</span>
                  <Estado marca={MARCA_PLAN[p.situacion]} />
                </span>
              </li>
            ))}
          />
        ))}
      {actual === 'boletas' &&
        (f.boletas.length === 0 ? (
          <Vacio>Todavía no se emitió ninguna boleta.</Vacio>
        ) : (
          <PorPaginas
            className={LISTA}
            renglones={f.boletas.map((b) => (
              <li key={b.id} className={FILA}>
                <div>
                  <Link href={`/antenas/boletas/${b.id}`} className="font-medium text-marca-700 underline">
                    {b.numero}
                  </Link>
                  <p className="text-xs text-suave">
                    {b.recibo
                      ? `Pagada el ${fechaCalendario(b.cobrada_el)}, recibo ${b.recibo}`
                      : `Emitida el ${fechaCalendario(b.fecha)}, vence el ${fechaCalendario(b.vence_el)}`}
                  </p>
                </div>
                <span className="flex items-center gap-3">
                  <span className="tabular-nums">{pesos(b.importe)}</span>
                  <Estado marca={MARCA_BOLETA[b.estado]} />
                </span>
              </li>
            ))}
          />
        ))}
      {actual === 'antenas' &&
        (f.antenas.length === 0 ? (
          <Vacio>No tiene antenas cargadas.</Vacio>
        ) : (
          <PorPaginas
            className={LISTA}
            renglones={f.antenas.map((a) => (
              <li key={a.id} className={FILA}>
                <div className="min-w-0">
                  <Link href={`/antenas/${a.id}`} className="font-medium text-marca-700 underline">
                    N.º {a.numero}
                    {a.codigo_empresa && ` · ${a.codigo_empresa}`}
                  </Link>
                  <p className="text-xs text-suave">
                    {a.domicilio} · {descripcion(a)}
                  </p>
                </div>
                <Estado marca={marcaAntena(a)} />
              </li>
            ))}
          />
        ))}
      {actual === 'datos' && (
        <div className="space-y-3">
          <dl className="grid gap-x-6 gap-y-3 rounded-md border border-borde bg-white p-4 text-sm sm:grid-cols-2">
            <Dato titulo="Domicilio">{t.domicilio}</Dato>
            <Dato titulo="Correo">{t.correo}</Dato>
            <Dato titulo="Teléfono">{t.telefono}</Dato>
            <Dato titulo="Persona de contacto">{t.contacto}</Dato>
          </dl>
          {f.acceso.carga && <FormTitular titular={t} />}
        </div>
      )}
    </div>
  );
}
