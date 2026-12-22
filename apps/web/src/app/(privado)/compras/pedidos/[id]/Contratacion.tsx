import Link from 'next/link';

import { resumenRegla, type ContratacionApi, type PedidoApi } from '@/lib/compras';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import {
  AgregarPliego,
  DevolverGarantia,
  ElegirTipo,
  QuitarGarantia,
  QuitarPliego,
  RecibirGarantia,
} from './FormulariosContratacion';

const AVISO = 'mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900';

function Repetidos({ datos }: { datos: ContratacionApi }) {
  const { repetidos } = datos;
  if (repetidos.length === 0) return null;
  return (
    <div className={AVISO}>
      <p className="font-medium">
        La misma oficina pidió algo parecido con {datos.dias_repetidos} días o menos de diferencia:
      </p>
      <ul className="mt-1 list-disc pl-5">
        {repetidos.map((r) => (
          <li key={r.id}>
            <Link href={`/compras/pedidos/${r.id}`} className="underline">
              Pedido n.º {r.numero}
            </Link>{' '}
            del {fechaCalendario(r.fecha)}, {r.asunto}
            {r.importe && ` (${pesos(r.importe)})`}.{' '}
            {r.articulos.length > 0 ? `Se repite: ${r.articulos.join(', ')}.` : 'Es del mismo rubro.'}
          </li>
        ))}
      </ul>
      {datos.pasan_juntos && datos.total_repetidos && (
        <p className="mt-1 font-medium">
          Juntos suman {pesos(datos.total_repetidos)} y pasan el tope de «{(datos.elegida ?? datos.sugerido)?.nombre}».
        </p>
      )}
      <p className="mt-1">Es solo un aviso: revisá si conviene comprarlo todo junto.</p>
    </div>
  );
}

/** El tipo de contratación, lo que pide, el pliego, las garantías y los pedidos parecidos. */
export function Contratacion({ pedido, datos, hoy }: { pedido: PedidoApi; datos: ContratacionApi; hoy: string }) {
  const { elegida, sugerido, pliegos, garantias } = datos;
  if (pedido.estado === 'borrador') return <Repetidos datos={datos} />;
  const regla = elegida?.regla;
  const conPliego = regla?.lleva_pliego || pliegos.length > 0;
  const conGarantias = regla?.garantia_oferta || regla?.garantia_cumplimiento || garantias.length > 0;
  const nada = !elegida && !datos.puede_elegir && !conGarantias && !conPliego && datos.repetidos.length === 0;
  if (nada) return null;
  return (
    <section aria-labelledby="t-contratacion" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-contratacion" className="font-semibold">
            Tipo de contratación
          </h2>
          {elegida ? (
            <>
              <p className="mt-1 font-medium">{elegida.nombre}</p>
              {regla && <p className="text-sm text-suave">{resumenRegla(regla).join(' · ')}</p>}
              <p className="text-xs text-suave">
                Lo eligió {elegida.elegida_por} el {fechaCalendario(elegida.fecha)}. Valen los valores de ese día.
              </p>
            </>
          ) : (
            <p className="mt-1 text-sm text-suave">
              {datos.control
                ? 'Todavía no se eligió. Hace falta para adjudicar.'
                : 'Todavía no se eligió. Si Compras no lo elige, lo pone Contaduría en la preventiva.'}
            </p>
          )}
          {datos.puede_elegir && sugerido && datos.importe && sugerido.id !== elegida?.id && (
            <p className="mt-1 text-sm">
              Por {pesos(datos.importe)} corresponde <strong>{sugerido.nombre}</strong>.
            </p>
          )}
          {datos.puede_elegir && datos.control && !datos.importe && (
            <p className="mt-1 text-sm">
              El pedido no tiene valor estimado: el tipo se sugiere cuando haya precios cargados.
            </p>
          )}
        </div>
        {datos.puede_elegir && <ElegirTipo key={`${elegida?.id}-${sugerido?.id}`} pedido={pedido} datos={datos} />}
      </div>
      {elegida?.motivo && (
        <p className="mt-2 text-sm">
          <span className="text-suave">Por qué este tipo:</span> {elegida.motivo}
        </p>
      )}
      {pedido.estado === 'adjudicado' && elegida?.motivo_adjudicacion && (
        <p className="mt-2 text-sm">
          <span className="text-suave">Se adjudicó sin cumplir todo. Motivo:</span> {elegida.motivo_adjudicacion}
        </p>
      )}
      {datos.observaciones.length > 0 && (
        <div className={AVISO}>
          <p className="font-medium">Todavía no cumple lo que pide este tipo:</p>
          <ul className="mt-1 list-disc pl-5">
            {datos.observaciones.map((o) => (
              <li key={o}>{o}</li>
            ))}
          </ul>
        </div>
      )}
      {datos.avisos.map((a) => (
        <p key={a} className={AVISO}>
          {a}
        </p>
      ))}
      <Repetidos datos={datos} />

      {conPliego && (
        <div className="mt-4 border-t border-borde pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Pliego</h3>
            {datos.puede_elegir && <AgregarPliego pedido={pedido.id} primero={pliegos.length === 0} />}
          </div>
          {pliegos.length === 0 && <p className="mt-1 text-sm text-suave">Todavía no se cargó.</p>}
          <ul className="divide-y divide-borde">
            {pliegos.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <div>
                  <a
                    href={`/compras/pedidos/${pedido.id}/pliegos/${p.id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="text-marca-700 underline"
                  >
                    {p.descripcion}
                  </a>
                  <p className="text-xs text-suave">
                    {p.nombre} · lo cargó {p.subido_por} el {fechaHora(p.subido_en)}
                  </p>
                </div>
                {datos.puede_quitar_pliego && <QuitarPliego pedido={pedido.id} pliego={p} />}
              </li>
            ))}
          </ul>
        </div>
      )}

      {conGarantias && (
        <div className="mt-4 border-t border-borde pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">Garantías</h3>
            {datos.puede_garantias && datos.proveedores.length > 0 && (
              <RecibirGarantia pedido={pedido.id} datos={datos} hoy={hoy} />
            )}
          </div>
          {garantias.length === 0 && <p className="mt-1 text-sm text-suave">Todavía no se registró ninguna.</p>}
          <ul className="divide-y divide-borde">
            {garantias.map((g) => (
              <li key={g.id} className="flex flex-col gap-2 py-2 text-sm sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p>
                    <span className="font-medium">{g.proveedor_nombre}</span>: {pesos(g.importe)}
                  </p>
                  <p className="text-xs text-suave">
                    {g.clase_etiqueta} · {g.instrumento} · recibida el {fechaCalendario(g.recibida_el)}
                    {g.vence_el && ` · vence el ${fechaCalendario(g.vence_el)}`}
                    {g.devuelta_el && ` · devuelta el ${fechaCalendario(g.devuelta_el)}`}
                  </p>
                </div>
                {datos.puede_garantias && !g.devuelta_el && (
                  <div className="flex gap-2">
                    <DevolverGarantia pedido={pedido.id} garantia={g} hoy={hoy} />
                    <QuitarGarantia pedido={pedido.id} garantia={g} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
