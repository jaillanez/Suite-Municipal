import { claseRespuesta, type CotizacionApi, type InvitadoApi, type PedidoApi } from '@/lib/compras';
import { fechaHora } from '@/lib/fechas';

import { CopiarEnlace, MandarPorCorreo, NoCotiza, PedirPrecios, QuitarInvitado } from './FormulariosCotizacion';

const CLASE_ENLACE = 'rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo';

function detalle(i: InvitadoApi): string {
  if (i.respuesta === 'cotizo' && i.respondio_en) {
    return `${i.con_enlace ? 'Lo cargó con su enlace' : 'Lo cargó Compras'} el ${fechaHora(i.respondio_en)}`;
  }
  if (i.respuesta === 'no_cotiza') return i.motivo;
  if (i.enviada_en) return `Se le mandó por correo el ${fechaHora(i.enviada_en)}`;
  if (i.enlace_en) return `Se generó su enlace el ${fechaHora(i.enlace_en)}`;
  return 'Todavía no se le generó el enlace';
}

/** A quién se le pidió precio, hasta cuándo se recibe y quién contestó. */
export function PedidoDePrecios({ pedido, cotizacion }: { pedido: PedidoApi; cotizacion: CotizacionApi }) {
  const { solicitud, invitados, puede } = cotizacion;
  if (!solicitud && !puede) return null;
  const pdf = `/compras/pedidos/${pedido.id}/cotizacion`;
  const respondieron = invitados.filter((i) => i.respuesta === 'cotizo' || i.respuesta === 'no_cotiza').length;
  const cerrados = solicitud?.abierta && invitados.some((i) => i.respuesta === 'cotizo' && i.con_enlace);
  return (
    <section aria-labelledby="t-precios" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 id="t-precios" className="font-semibold">
            Pedido de precios
          </h2>
          {solicitud ? (
            <p className="mt-1 text-sm">
              {solicitud.abierta ? 'Se reciben presupuestos hasta el ' : 'El plazo venció el '}
              <span className="font-medium">{fechaHora(solicitud.cierre_en)}</span>. Contestaron {respondieron} de{' '}
              {invitados.length}.
            </p>
          ) : (
            <p className="mt-1 text-sm text-suave">
              Elegí a qué proveedores pedirles precio y hasta cuándo. Si ya tenés los presupuestos en papel, podés
              cargarlos directamente.
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <a href={pdf} target="_blank" rel="noreferrer" className={CLASE_ENLACE}>
            Pedido en PDF
          </a>
          {puede && <PedirPrecios pedido={pedido} cotizacion={cotizacion} />}
        </div>
      </div>
      {solicitud?.condiciones && (
        <p className="mt-2 text-sm whitespace-pre-line">
          <span className="text-suave">Condiciones:</span> {solicitud.condiciones}
        </p>
      )}
      {cerrados && (
        <p className="mt-3 rounded-md border border-marca-600/30 bg-fondo px-3 py-2 text-sm">
          Los precios que mandan los proveedores con su enlace quedan cerrados: se ven en el cuadro cuando venza el
          plazo.
        </p>
      )}
      {invitados.length > 0 && (
        <ul className="mt-3 divide-y divide-borde border-t border-borde">
          {invitados.map((i) => (
            <li key={i.id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="font-medium">
                  {i.proveedor_nombre} <span className={claseRespuesta(i.respuesta)}>{i.respuesta_etiqueta}</span>
                </p>
                <p className="text-xs text-suave">{detalle(i)}</p>
              </div>
              {puede && (
                <div className="flex flex-wrap gap-2">
                  <a href={`${pdf}?invitado=${i.id}`} target="_blank" rel="noreferrer" className={CLASE_ENLACE}>
                    PDF<span className="sr-only"> para {i.proveedor_nombre}</span>
                  </a>
                  {solicitud?.abierta && (i.respuesta !== 'cotizo' || i.con_enlace) && (
                    <>
                      <CopiarEnlace pedido={pedido.id} invitado={i} />
                      {cotizacion.por_correo && <MandarPorCorreo pedido={pedido.id} invitado={i} />}
                    </>
                  )}
                  {(i.respuesta === 'esperando' || i.respuesta === 'sin_respuesta') && (
                    <>
                      <NoCotiza pedido={pedido.id} invitado={i} />
                      <QuitarInvitado pedido={pedido.id} invitado={i} />
                    </>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
