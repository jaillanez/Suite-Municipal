import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { cantidadLegible, diasLegibles, type Cumplimiento, type FichaProveedorApi } from '@/lib/compras';
import { nombreOficina } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { accesoCompras, oficinas } from '../../../datos';
import { Problema, Vacio } from '../../Partes';

export const metadata: Metadata = { title: 'Ficha del proveedor' };

const COLOR: Record<Cumplimiento, string> = {
  a_tiempo: 'text-exito',
  tarde: 'text-amber-900',
  atrasada: 'text-error',
  incompleta: 'text-error',
  pendiente: '',
  sin_fecha: 'text-suave',
};

type Ganada = FichaProveedorApi['ganadas'][number];

export default async function FichaProveedor({ params }: { params: Promise<{ id: string }> }) {
  const [resultado, { id }] = await Promise.all([accesoCompras(), params]);
  if (!resultado.ok || !resultado.acceso.participa) return null;
  let f: FichaProveedorApi;
  try {
    f = await llamarApi<FichaProveedorApi>(`/api/v1/compras/informes/proveedores/${encodeURIComponent(id)}`);
  } catch (e) {
    return <Problema mensaje={e instanceof ErrorApi ? e.message : 'No pudimos cargar la ficha del proveedor.'} />;
  }
  const todas = await oficinas();
  const entregas = f.entregas.filter((e) => e.cantidad > 0);
  const etiqueta = (c: Cumplimiento) => f.entregas.find((e) => e.cumplimiento === c)?.etiqueta ?? '';

  return (
    <div className="space-y-5">
      <section aria-labelledby="t-ficha" className="rounded-lg border border-borde bg-white p-4">
        <h2 id="t-ficha" className="text-xl font-semibold">
          {f.razon_social}
        </h2>
        <p className="text-sm text-suave">Registro de proveedores: {f.estado_etiqueta}</p>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-suave">Compras que ganó</dt>
            <dd className="text-lg font-semibold">{f.ganadas.length}</dd>
          </div>
          <div>
            <dt className="text-suave">Total adjudicado</dt>
            <dd className="text-lg font-semibold">{pesos(f.adjudicado)}</dd>
          </div>
          <div>
            <dt className="text-suave">Entregas</dt>
            {entregas.length === 0 ? (
              <dd>Sin órdenes para medir</dd>
            ) : (
              entregas.map((e) => (
                <dd key={e.cumplimiento} className={COLOR[e.cumplimiento]}>
                  {e.etiqueta}: {e.cantidad}
                </dd>
              ))
            )}
          </div>
        </dl>
      </section>

      <section aria-labelledby="t-gano">
        <h2 id="t-gano" className="mb-2 font-semibold">
          Qué ganó
        </h2>
        {f.ganadas.length === 0 ? (
          <Vacio>Todavía no ganó ninguna compra de las que podés ver.</Vacio>
        ) : (
          <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
            {f.ganadas.map((g) => (
              <li key={g.pedido_id} className="flex flex-col gap-1 px-4 py-3 text-sm sm:flex-row sm:justify-between">
                <div className="min-w-0">
                  <p>
                    <Link href={`/compras/pedidos/${g.pedido_id}`} className="font-medium text-marca-700 underline">
                      Pedido n.º {g.pedido}
                    </Link>{' '}
                    · {nombreOficina(todas, g.oficina)}
                  </p>
                  <p>{g.articulos.join(', ')}</p>
                  <p className="text-xs text-suave">
                    Adjudicado el {fechaCalendario(g.adjudicado_el)}
                    {g.orden && ` · orden de compra n.º ${g.orden}`}
                  </p>
                </div>
                <div className="shrink-0 sm:text-right">
                  <p className="font-medium">{pesos(g.importe)}</p>
                  <Entrega g={g} etiqueta={g.cumplimiento ? etiqueta(g.cumplimiento) : ''} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="t-rechazos">
        <h2 id="t-rechazos" className="mb-2 font-semibold">
          Qué se le rechazó
        </h2>
        {f.rechazos.length === 0 ? (
          <Vacio>No se le rechazó nada.</Vacio>
        ) : (
          <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
            {f.rechazos.map((r, i) => (
              <li key={i} className="px-4 py-3 text-sm">
                <p>
                  <span className="font-medium">
                    {cantidadLegible(r.cantidad)} {r.unidad} de {r.articulo}
                  </span>
                  : {r.motivo}
                </p>
                <p className="text-xs text-suave">
                  {fechaCalendario(r.fecha)} · remito {r.remito} ·{' '}
                  <Link href={`/compras/pedidos/${r.pedido_id}`} className="text-marca-700 underline">
                    Pedido n.º {r.pedido}
                  </Link>
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="text-xs text-suave">
        Si entregó a tiempo se sabe solo cuando la orden de compra tiene la fecha «Entregar antes del». Cuenta el día en
        que llegó lo último. Ves las compras de los expedientes que pasaron por tu oficina.
      </p>
      <Link href="/compras/informes" className="inline-block text-sm text-marca-700 underline">
        Volver a Informes
      </Link>
    </div>
  );
}

function Entrega({ g, etiqueta }: { g: Ganada; etiqueta: string }) {
  if (!g.orden) return <p className="text-suave">Todavía sin orden de compra</p>;
  if (g.mensual) return <p className="text-suave">Servicio mensual</p>;
  if (!g.cumplimiento) return null;
  return (
    <>
      <p className={COLOR[g.cumplimiento]}>
        {etiqueta}
        {g.atraso > 0 && `, ${diasLegibles(g.atraso)} de atraso`}
      </p>
      {(g.limite || g.completa_el) && (
        <p className="text-xs text-suave">
          {[
            g.limite && `límite ${fechaCalendario(g.limite)}`,
            g.completa_el && `completó el ${fechaCalendario(g.completa_el)}`,
          ]
            .filter(Boolean)
            .join(' · ')}
        </p>
      )}
    </>
  );
}
