'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { cantidadLegible, precioLegible } from '@/lib/compras';
import { fechaCalendario } from '@/lib/fechas';
import {
  numeroParaCampo,
  recibidoEn,
  TIPOS_FACTURA,
  type EntregaApi,
  type EstadoGastoApi,
  type FacturaApi,
  type FilaProveedorApi,
  type OrdenCompraApi,
} from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import {
  anularFactura,
  anularOrdenCompra,
  anularRemito,
  cerrarOrdenCompra,
  emitirCompromiso,
  emitirOrdenCompra,
  registrarFactura,
  registrarRemito,
} from './acciones';
import { ETIQUETA, Fojas } from './Formularios';

const numeroDe = (o: OrdenCompraApi) => `n.º ${o.numero}/${o.anio}`;

function Fecha({ id, hoy }: { id: string; hoy: string }) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        Fecha
      </label>
      <CampoFecha id={id} name="fecha" required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
    </>
  );
}

function Opcional() {
  return <span className="font-normal text-suave">(opcional)</span>;
}

// --- Orden de compra ---------------------------------------------------------------------------

function CamposOrden({ fila, hoy }: { fila: FilaProveedorApi; hoy: string }) {
  const [mensual, setMensual] = useState(false);
  return (
    <>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Cómo se recibe</legend>
        <div className="mt-2 space-y-1 text-sm">
          <label className="flex items-center gap-2">
            <input
              type="radio"
              name="modalidad"
              value="entrega"
              checked={!mensual}
              onChange={() => setMensual(false)}
            />
            Por entregas, en una o varias veces
          </label>
          <label className="flex items-center gap-2">
            <input type="radio" name="modalidad" value="mensual" checked={mensual} onChange={() => setMensual(true)} />
            Servicio mensual, con un vencimiento por mes
          </label>
        </div>
      </fieldset>
      {mensual && (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="oc-meses" className={ETIQUETA}>
                Cuántos meses
              </label>
              <input id="oc-meses" name="meses" type="number" min={2} max={60} required className={CLASE_CAMPO} />
            </div>
            <div>
              <label htmlFor="oc-primero" className={ETIQUETA}>
                Primer vencimiento
              </label>
              <CampoFecha id="oc-primero" name="primer_vencimiento" required className={CLASE_CAMPO} />
            </div>
          </div>
          <p className="mt-1 text-xs text-suave">
            La cantidad de cada renglón se reparte en partes iguales. Por ejemplo, 12 meses de alquiler son 1 por mes.
          </p>
        </>
      )}
      {!mensual && (
        <>
          <label htmlFor="oc-antes" className={ETIQUETA}>
            Entregar antes del <Opcional />
          </label>
          <CampoFecha
            id="oc-antes"
            name="entregar_antes"
            min={hoy}
            aria-describedby="oc-antes-ayuda"
            className={`${CLASE_CAMPO} max-w-48`}
          />
          <p id="oc-antes-ayuda" className="mt-1 text-xs text-suave">
            Con esta fecha la ficha del proveedor dice si entregó a tiempo. Sin ella no se mide.
          </p>
        </>
      )}
      {(
        [
          ['plazo_entrega', 'Plazo de entrega', fila.plazo_entrega],
          ['lugar_entrega', 'Lugar de entrega', fila.lugar_entrega],
          ['forma_pago', 'Forma de pago', fila.forma_pago],
        ] as const
      ).map(([campo, etiqueta, valor]) => (
        <div key={campo}>
          <label htmlFor={`oc-${campo}`} className={ETIQUETA}>
            {etiqueta} <Opcional />
          </label>
          <input id={`oc-${campo}`} name={campo} maxLength={300} defaultValue={valor} className={CLASE_CAMPO} />
        </div>
      ))}
      <label htmlFor="oc-obs" className={ETIQUETA}>
        Observaciones para el proveedor <Opcional />
      </label>
      <textarea id="oc-obs" name="observaciones" rows={2} maxLength={2000} className={CLASE_CAMPO} />
      <Fojas id="oc-fojas" />
    </>
  );
}

export function HacerOrdenCompra({
  estado,
  fila,
  numero,
  hoy,
}: {
  estado: EstadoGastoApi;
  fila: FilaProveedorApi;
  numero: number;
  hoy: string;
}) {
  return (
    <Accion
      accion={emitirOrdenCompra}
      ocultos={{ pedido: estado.pedido_id, proveedor: fila.proveedor_id }}
      texto="Hacer la orden de compra"
      accesible={`de ${fila.nombre}`}
      titulo={`Orden de compra n.º ${numero}`}
      descripcion={`A favor de ${fila.nombre} por ${pesos(fila.total)}, con los renglones y precios que ganó. Se agrega al expediente.`}
      textoConfirmar="Hacer la orden"
      variante="principal"
      ancho="40rem"
    >
      <CamposOrden fila={fila} hoy={hoy} />
    </Accion>
  );
}

export function AnularOrdenCompra({ estado, orden }: { estado: EstadoGastoApi; orden: OrdenCompraApi }) {
  return (
    <Accion
      accion={anularOrdenCompra}
      ocultos={{ pedido: estado.pedido_id, orden: orden.id }}
      texto="Anular orden"
      accesible={numeroDe(orden)}
      titulo={`Anular la orden de compra ${numeroDe(orden)}`}
      descripcion="Queda constancia en el expediente y después se puede hacer otra. Si ya se la mandaste al proveedor, avisale."
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

/** Cerrar con lo entregado, o volver a esperar lo que falta. */
export function CerrarOrdenCompra({ estado, orden }: { estado: EstadoGastoApi; orden: OrdenCompraApi }) {
  const cerrada = orden.estado === 'cerrada';
  return (
    <Accion
      accion={cerrarOrdenCompra}
      ocultos={{ pedido: estado.pedido_id, orden: orden.id, cerrar: cerrada ? 'no' : 'si' }}
      texto={cerrada ? 'Volver a abrir' : 'Cerrar con lo entregado'}
      accesible={`la orden ${numeroDe(orden)}`}
      titulo={cerrada ? `Volver a abrir la orden ${numeroDe(orden)}` : `Cerrar la orden ${numeroDe(orden)}`}
      descripcion={
        cerrada
          ? 'Se vuelve a esperar lo que falta entregar.'
          : 'Para cuando el proveedor no va a entregar el resto. Lo ya entregado se factura y se paga igual.'
      }
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar={cerrada ? 'Volver a abrir' : 'Cerrar la orden'}
    />
  );
}

// --- Entregas ----------------------------------------------------------------------------------

function CamposEntrega({ orden }: { orden: OrdenCompraApi }) {
  const [rechazados, setRechazados] = useState<Record<string, boolean>>({});
  const faltan = orden.renglones.filter((r) => Number(r.pendiente) > 0);
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-medium">Qué llegó</legend>
      <p className="text-xs text-suave">
        Escribí solo lo que llegó bien en esta entrega. Lo que no vino o se rechaza queda pendiente.
      </p>
      <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
        {faltan.map((r) => (
          <li key={r.id} className="p-3">
            <p className="text-sm font-medium">{r.descripcion}</p>
            <p className="text-xs text-suave">
              Falta recibir {cantidadLegible(r.pendiente)} {r.unidad} de {cantidadLegible(r.cantidad)}
            </p>
            <div className="mt-2 grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor={`en-si-${r.id}`} className="block text-xs text-suave">
                  Recibido bien<span className="sr-only"> de {r.descripcion}</span>
                </label>
                <input
                  id={`en-si-${r.id}`}
                  name={`recibido_${r.id}`}
                  inputMode="decimal"
                  className={`${CLASE_CAMPO} mt-0 text-right`}
                />
              </div>
              <div>
                <label htmlFor={`en-no-${r.id}`} className="block text-xs text-suave">
                  Rechazado, si hay<span className="sr-only"> de {r.descripcion}</span>
                </label>
                <input
                  id={`en-no-${r.id}`}
                  name={`rechazado_${r.id}`}
                  inputMode="decimal"
                  onChange={(e) => setRechazados({ ...rechazados, [r.id]: e.target.value.trim() !== '' })}
                  className={`${CLASE_CAMPO} mt-0 text-right`}
                />
              </div>
            </div>
            {rechazados[r.id] && (
              <>
                <label htmlFor={`en-mo-${r.id}`} className="mt-2 block text-xs text-suave">
                  Por qué se rechaza<span className="sr-only"> {r.descripcion}</span>
                </label>
                <input
                  id={`en-mo-${r.id}`}
                  name={`motivo_${r.id}`}
                  maxLength={300}
                  placeholder="Bolsas rotas"
                  className={`${CLASE_CAMPO} mt-0`}
                />
              </>
            )}
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

export function RegistrarEntrega({
  estado,
  orden,
  proveedor,
  hoy,
}: {
  estado: EstadoGastoApi;
  orden: OrdenCompraApi;
  proveedor: string;
  hoy: string;
}) {
  const mensual = orden.modalidad === 'mensual';
  const meses = orden.vencimientos.filter((v) => v.remito_id === null);
  return (
    <Accion
      accion={registrarRemito}
      ocultos={{ pedido: estado.pedido_id, orden: orden.id }}
      texto={mensual ? 'Conformar un mes' : 'Registrar entrega'}
      accesible={`de ${proveedor}`}
      titulo={mensual ? `Conformar un mes de ${proveedor}` : `Entrega de ${proveedor}`}
      descripcion={
        mensual
          ? `Orden de compra ${numeroDe(orden)}. Deja constancia de que el servicio de ese mes se prestó. Se agrega al expediente.`
          : `Orden de compra ${numeroDe(orden)}. El remito firmado con «Recibí conforme» se agrega al expediente.`
      }
      textoConfirmar={mensual ? 'Conformar' : 'Registrar'}
      variante="principal"
      ancho="40rem"
    >
      {mensual && (
        <>
          <label htmlFor="en-mes" className={ETIQUETA}>
            Mes
          </label>
          <select id="en-mes" name="vencimiento" required defaultValue={meses[0]?.id} className={CLASE_CAMPO}>
            {meses.map((v) => (
              <option key={v.id} value={v.id}>
                Mes {v.numero} de {orden.vencimientos.length}, vence el {fechaCalendario(v.fecha)}
              </option>
            ))}
          </select>
        </>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="en-numero" className={ETIQUETA}>
            Número de remito {mensual && <Opcional />}
          </label>
          <input
            id="en-numero"
            name="numero"
            required={!mensual}
            maxLength={30}
            placeholder="0001-00010287"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <Fecha id="en-fecha" hoy={hoy} />
        </div>
      </div>
      {!mensual && <CamposEntrega orden={orden} />}
      <label htmlFor="en-obs" className={ETIQUETA}>
        Observaciones <Opcional />
      </label>
      <textarea id="en-obs" name="observaciones" rows={2} maxLength={2000} className={CLASE_CAMPO} />
      <Fojas id="en-fojas" />
    </Accion>
  );
}

export function AnularRemito({ estado, entrega }: { estado: EstadoGastoApi; entrega: EntregaApi }) {
  return (
    <Accion
      accion={anularRemito}
      ocultos={{ pedido: estado.pedido_id, remito: entrega.id }}
      texto="Anular"
      accesible={`el remito n.º ${entrega.numero}`}
      titulo={`Anular el remito n.º ${entrega.numero}`}
      descripcion={`De ${entrega.proveedor_nombre}. Lo recibido vuelve a quedar pendiente y hay constancia en el expediente.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

// --- Facturas ----------------------------------------------------------------------------------

/** Qué entregas cubre la factura y qué dice en cada renglón. Se propone lo recibido, con el precio
 *  de la orden; quien la carga escribe lo que dice la factura y el sistema marca lo que no coincide. */
function CamposFactura({ orden }: { orden: OrdenCompraApi }) {
  const libres = orden.entregas.filter((e) => e.factura_id === null);
  const [elegidas, setElegidas] = useState<string[]>(libres.map((e) => e.id));
  const cubiertas = libres.filter((e) => elegidas.includes(e.id));
  const renglones = orden.renglones
    .map((r) => ({ ...r, recibido: recibidoEn(cubiertas, r.id) }))
    .filter((r) => Number(r.recibido) > 0);
  return (
    <>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Entregas que cubre</legend>
        <div className="mt-2 space-y-1 text-sm">
          {libres.map((e) => (
            <label key={e.id} className="flex items-center gap-2">
              <input
                type="checkbox"
                name="remito"
                value={e.id}
                checked={elegidas.includes(e.id)}
                onChange={(x) =>
                  setElegidas(x.target.checked ? [...elegidas, e.id] : elegidas.filter((id) => id !== e.id))
                }
              />
              Remito n.º {e.numero} del {fechaCalendario(e.fecha)}
            </label>
          ))}
        </div>
      </fieldset>
      {renglones.length > 0 && (
        <fieldset className="mt-4">
          <legend className="text-sm font-medium">Qué dice la factura</legend>
          <p className="text-xs text-suave">
            Viene cargado lo que se recibió y el precio de la orden. Si la factura dice otra cosa, escribilo: el sistema
            te marca el renglón que no coincide.
          </p>
          <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
            {renglones.map((r) => (
              // La clave incluye lo recibido: al marcar otra entrega, el campo toma la cantidad nueva.
              <li key={`${r.id}-${r.recibido}`} className="grid gap-2 p-3 sm:grid-cols-[1fr_8rem_9rem] sm:items-end">
                <div>
                  <p className="text-sm font-medium">{r.descripcion}</p>
                  <p className="text-xs text-suave">
                    Recibido {cantidadLegible(r.recibido)} {r.unidad} a {precioLegible(r.precio_unitario)}
                  </p>
                </div>
                <div>
                  <label htmlFor={`fa-ca-${r.id}`} className="block text-xs text-suave">
                    Cantidad<span className="sr-only"> facturada de {r.descripcion}</span>
                  </label>
                  <input
                    id={`fa-ca-${r.id}`}
                    name={`cantidad_${r.id}`}
                    inputMode="decimal"
                    required
                    defaultValue={numeroParaCampo(r.recibido)}
                    className={`${CLASE_CAMPO} mt-0 text-right`}
                  />
                </div>
                <div>
                  <label htmlFor={`fa-pr-${r.id}`} className="block text-xs text-suave">
                    Precio unitario<span className="sr-only"> facturado de {r.descripcion}</span>
                  </label>
                  <input
                    id={`fa-pr-${r.id}`}
                    name={`precio_${r.id}`}
                    inputMode="decimal"
                    required
                    defaultValue={numeroParaCampo(r.precio_unitario)}
                    className={`${CLASE_CAMPO} mt-0 text-right`}
                  />
                </div>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
    </>
  );
}

export function RegistrarFactura({
  estado,
  orden,
  proveedor,
  hoy,
}: {
  estado: EstadoGastoApi;
  orden: OrdenCompraApi;
  proveedor: string;
  hoy: string;
}) {
  return (
    <Accion
      accion={registrarFactura}
      ocultos={{ pedido: estado.pedido_id, orden: orden.id }}
      texto="Agregar factura"
      accesible={`de ${proveedor}`}
      titulo={`Factura de ${proveedor}`}
      descripcion={`Se compara con la orden de compra ${numeroDe(orden)} y con lo recibido. Se agrega al expediente.`}
      textoConfirmar="Agregar"
      variante="principal"
      ancho="46rem"
    >
      <CamposFactura orden={orden} />
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label htmlFor="fa-tipo" className={ETIQUETA}>
            Tipo
          </label>
          <select id="fa-tipo" name="tipo" required defaultValue="" className={CLASE_CAMPO}>
            <option value="" disabled>
              Elegí
            </option>
            {TIPOS_FACTURA.map((t) => (
              <option key={t} value={t}>
                Factura {t}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="fa-pv" className={ETIQUETA}>
            Punto de venta
          </label>
          <input
            id="fa-pv"
            name="punto_venta"
            inputMode="numeric"
            pattern="\d{1,5}"
            required
            placeholder="00003"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor="fa-numero" className={ETIQUETA}>
            Número
          </label>
          <input
            id="fa-numero"
            name="numero"
            inputMode="numeric"
            pattern="\d{1,8}"
            required
            placeholder="00001509"
            className={CLASE_CAMPO}
          />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <Fecha id="fa-fecha" hoy={hoy} />
        </div>
        <div>
          <label htmlFor="fa-importe" className={ETIQUETA}>
            Importe total
          </label>
          <input
            id="fa-importe"
            name="importe"
            inputMode="decimal"
            required
            className={`${CLASE_CAMPO} text-right`}
          />
        </div>
        <div>
          <label htmlFor="fa-cae" className={ETIQUETA}>
            CAE <span className="font-normal text-suave">(si tiene)</span>
          </label>
          <input
            id="fa-cae"
            name="cae"
            inputMode="numeric"
            pattern="\d{14}"
            placeholder="14 números"
            className={CLASE_CAMPO}
          />
        </div>
      </div>
      <Fojas id="fa-fojas" />
    </Accion>
  );
}

export function AnularFactura({ estado, factura }: { estado: EstadoGastoApi; factura: FacturaApi }) {
  return (
    <Accion
      accion={anularFactura}
      ocultos={{ pedido: estado.pedido_id, factura: factura.id }}
      texto="Anular"
      accesible={`la ${factura.comprobante}`}
      titulo={`Anular la ${factura.comprobante}`}
      descripcion={`De ${factura.proveedor_nombre}. Queda constancia en el expediente y sus entregas vuelven a estar sin facturar.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function EmitirCompromiso({ estado, numero }: { estado: EstadoGastoApi; numero: number }) {
  return (
    <Accion
      accion={emitirCompromiso}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Emitir compromiso de gastos"
      titulo="Afectación presupuestaria: compromiso de gastos"
      descripcion={`Se emite con el n.º ${numero} e imputa definitivamente lo facturado que todavía no tiene compromiso (${pesos(estado.ejecucion.a_comprometer)}). Se agrega al expediente.`}
      textoConfirmar="Emitir"
      variante="exito"
    >
      <Fojas id="co-fojas" />
    </Accion>
  );
}
