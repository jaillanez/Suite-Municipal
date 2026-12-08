import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaHora } from '@/lib/fechas';
import type { PedidoApi } from '@/lib/flota';
import { ETIQUETA_ESTADO_PEDIDO, ETIQUETA_PRIORIDAD, nombreUnidad } from '@/lib/flota';

import { Accion } from '../../presupuesto/Accion';
import { actualizarPedido } from '../acciones';
import { accesoFlota, leer } from '../datos';

export const metadata: Metadata = { title: 'Pedidos de mantenimiento · Flota' };

const ORIGEN_PEDIDO: Record<string, string> = {
  WEB: 'Cargado en el sistema',
  WHATSAPP: 'WhatsApp (suite-tarjeta)',
  CHECKLIST: 'Control previo (suite-tarjeta)',
};
const CLASE_PRIORIDAD: Record<string, string> = {
  ALTA: 'text-error font-medium',
  MEDIA: 'text-amber-900',
  BAJA: 'text-suave',
};

export default async function Pedidos({ searchParams }: { searchParams: Promise<{ estado?: string }> }) {
  const acceso = await accesoFlota();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { estado = '' } = await searchParams;
  const valido = estado in ETIQUETA_ESTADO_PEDIDO ? estado : '';
  const pedidos = await leer<PedidoApi[]>(
    `/api/v1/flota/pedidos${valido ? `?estado=${valido}` : ''}`,
    'No pudimos cargar los pedidos.',
  );
  const opera = acceso.datos.opera;

  return (
    <div className="space-y-5">
      <p className="text-sm text-suave">
        Fallas y pedidos de arreglo de las unidades. Para cargar uno nuevo, entrá a la ficha de la unidad y usá «Nuevo
        pedido».
      </p>
      <form className="flex flex-wrap items-end gap-3 rounded-lg border border-borde bg-white p-4" role="search">
        <div>
          <label htmlFor="p-estado" className="text-sm font-medium">
            Estado
          </label>
          <select id="p-estado" name="estado" defaultValue={valido} className={CLASE_CAMPO}>
            <option value="">Todos</option>
            {Object.entries(ETIQUETA_ESTADO_PEDIDO).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white">
          Filtrar
        </button>
      </form>

      {!pedidos.ok ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {pedidos.mensaje}
        </p>
      ) : pedidos.datos.length === 0 ? (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
          {valido ? 'No hay pedidos en ese estado.' : 'Todavía no hay pedidos de mantenimiento.'}
        </p>
      ) : (
        <ul className="space-y-3">
          {pedidos.datos.map((p) => (
            <li key={p.id} className="rounded-lg border border-borde bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium">
                    {p.numero} ·{' '}
                    <Link href={`/flota/${p.unidad.id}`} className="text-marca-700 underline">
                      {nombreUnidad(p.unidad)}
                    </Link>
                  </p>
                  <p className="mt-1 whitespace-pre-line text-sm">{p.descripcion}</p>
                  <p className="mt-2 text-xs text-suave">
                    {ETIQUETA_ESTADO_PEDIDO[p.estado] ?? p.estado} · Prioridad{' '}
                    <span className={CLASE_PRIORIDAD[p.prioridad] ?? ''}>{ETIQUETA_PRIORIDAD[p.prioridad] ?? p.prioridad}</span>{' '}
                    · {ORIGEN_PEDIDO[p.origen] ?? p.origen} · {fechaHora(p.creado_en)}
                    {p.reportado_por && ` · Informó: ${p.reportado_por}`}
                    {p.actualizado_en && ` · Último cambio: ${fechaHora(p.actualizado_en)} (${p.actualizado_por})`}
                  </p>
                  {p.evidencias.length > 0 && (
                    <p className="mt-2 flex flex-wrap gap-2 text-sm">
                      {p.evidencias.map((e, i) => (
                        <a key={e} href={`/flota/evidencias/${e}`} target="_blank" rel="noreferrer" className="underline">
                          Foto {i + 1}
                        </a>
                      ))}
                    </p>
                  )}
                </div>
                {opera && (
                  <Accion
                    accion={actualizarPedido}
                    ocultos={{ pedido: p.id }}
                    texto="Actualizar"
                    titulo={`Actualizar el pedido ${p.numero}`}
                    accesible={`pedido ${p.numero}`}
                    textoConfirmar="Guardar"
                  >
                    <label htmlFor={`e-${p.id}`} className="mt-4 block text-sm font-medium">
                      Estado
                    </label>
                    <select id={`e-${p.id}`} name="estado" defaultValue={p.estado} className={CLASE_CAMPO}>
                      {Object.entries(ETIQUETA_ESTADO_PEDIDO).map(([v, t]) => (
                        <option key={v} value={v}>
                          {t}
                        </option>
                      ))}
                    </select>
                    <label htmlFor={`pr-${p.id}`} className="mt-4 block text-sm font-medium">
                      Prioridad
                    </label>
                    <select id={`pr-${p.id}`} name="prioridad" defaultValue={p.prioridad} className={CLASE_CAMPO}>
                      {Object.entries(ETIQUETA_PRIORIDAD).map(([v, t]) => (
                        <option key={v} value={v}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </Accion>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
