'use client';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import {
  cantidadLegible,
  columna,
  precioLegible,
  precioParaCampo,
  type ContratacionApi,
  type ItemPedidoApi,
  type NecesidadBreveApi,
  type PedidoApi,
  type PresupuestoApi,
  type ProveedorBreveApi,
  type RubroApi,
  type SeguimientoApi,
  type UltimoPrecioApi,
} from '@/lib/compras';
import type { OficinaApi } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import type { SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../../presupuesto/Accion';
import {
  actualizarItem,
  actualizarPedido,
  adjudicar,
  agregarItem,
  cargarPresupuesto,
  confirmarPedido,
  corregirPresupuesto,
  quitarItem,
  quitarPresupuesto,
  reabrir,
} from '../../acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

function CamposItem({ item, prefijo }: { item?: ItemPedidoApi; prefijo: string }) {
  return (
    <>
      <label htmlFor={`${prefijo}-desc`} className={ETIQUETA}>
        Qué se pide
      </label>
      <input
        id={`${prefijo}-desc`}
        name="descripcion"
        required
        minLength={3}
        maxLength={300}
        defaultValue={item?.descripcion}
        placeholder="Por ejemplo: Azúcar"
        className={CLASE_CAMPO}
      />
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor={`${prefijo}-cant`} className={ETIQUETA}>
            Cantidad
          </label>
          <input
            id={`${prefijo}-cant`}
            name="cantidad"
            inputMode="decimal"
            required
            defaultValue={item ? cantidadLegible(item.cantidad) : ''}
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor={`${prefijo}-unidad`} className={ETIQUETA}>
            Unidad de medida
          </label>
          <input
            id={`${prefijo}-unidad`}
            name="unidad"
            required
            maxLength={40}
            defaultValue={item?.unidad}
            placeholder="Kilogramo, Unidad, Pote de 10 kg…"
            className={CLASE_CAMPO}
          />
        </div>
      </div>
    </>
  );
}

// --- La oficina que pide -----------------------------------------------------------------------

/** Rubro, partida o necesidad que el pedido ya tenía y no está entre las opciones (se dio de baja
 * o es de otro sector): se agrega para no perderla al guardar. */
function conActual<T>(opciones: T[], actual: T | null, clave: (x: T) => string): T[] {
  return actual && !opciones.some((o) => clave(o) === clave(actual)) ? [actual, ...opciones] : opciones;
}

export function EditarPedido({
  pedido,
  oficinas,
  rubros,
  saldos,
  necesidades,
  seguimiento,
}: {
  pedido: PedidoApi;
  oficinas: OficinaApi[];
  rubros: RubroApi[];
  saldos: SaldoApi[];
  necesidades: NecesidadBreveApi[];
  seguimiento: SeguimientoApi | null;
}) {
  const opcionesRubro = conActual(
    rubros,
    pedido.rubro_id ? { id: pedido.rubro_id, nombre: pedido.rubro ?? 'Rubro actual' } : null,
    (r) => r.id,
  );
  const opcionesNecesidad = conActual(
    necesidades,
    pedido.necesidad_id
      ? (seguimiento?.necesidad ?? {
          id: pedido.necesidad_id,
          anio: pedido.anio,
          sector: '',
          descripcion: 'Necesidad actual',
          costo_total: '0',
          partida_codigo: null,
        })
      : null,
    (n) => n.id,
  );
  const partidas = saldos.map((s) => ({
    codigo: s.partida,
    texto: `${s.partida_formateada} ${s.descripcion} · saldo ${pesos(s.saldo)}`,
  }));
  const p = seguimiento?.partida;
  const opcionesPartida = conActual(
    partidas,
    pedido.partida_codigo
      ? {
          codigo: pedido.partida_codigo,
          texto: p ? `${p.codigo_formateado} ${p.descripcion} · sin crédito cargado` : pedido.partida_codigo,
        }
      : null,
    (x) => x.codigo,
  );
  return (
    <Accion
      accion={actualizarPedido}
      ocultos={{ pedido: pedido.id }}
      texto="Editar datos"
      titulo={`Datos del pedido n.º ${pedido.numero}/${pedido.anio}`}
      textoConfirmar="Guardar"
      ancho="44rem"
    >
      <label htmlFor="p-destino" className={ETIQUETA}>
        Destino (para quién es lo que se compra)
      </label>
      <select id="p-destino" name="oficina_destino" defaultValue={pedido.oficina_destino} className={CLASE_CAMPO}>
        {oficinas
          .filter((o) => o.activa)
          .map((o) => (
            <option key={o.codigo} value={o.codigo}>
              {o.nombre}
            </option>
          ))}
      </select>
      <label htmlFor="p-just" className={ETIQUETA}>
        Para qué se necesita
      </label>
      <textarea
        id="p-just"
        name="justificacion"
        maxLength={2000}
        rows={3}
        defaultValue={pedido.justificacion}
        className={CLASE_CAMPO}
      />
      <fieldset className="mt-5 border-t border-borde pt-1">
        <legend className="pr-2 text-sm font-semibold">Presupuesto</legend>
        <label htmlFor="p-nec" className="mt-2 block text-sm font-medium">
          Necesidad aprobada en el presupuesto {pedido.anio}
        </label>
        <select id="p-nec" name="necesidad" defaultValue={pedido.necesidad_id ?? ''} className={CLASE_CAMPO}>
          <option value="">{opcionesNecesidad.length ? 'Ninguna' : 'No hay necesidades aprobadas de tu sector'}</option>
          {opcionesNecesidad.map((n) => (
            <option key={n.id} value={n.id}>
              {n.descripcion.length > 90 ? `${n.descripcion.slice(0, 90)}…` : n.descripcion} ({pesos(n.costo_total)})
            </option>
          ))}
        </select>
        {opcionesNecesidad.length > 0 && (
          <p className="mt-1 text-xs text-suave">
            Si dejás vacíos la partida o el valor estimado, se toman de la necesidad que elijas.
          </p>
        )}
        <label htmlFor="p-partida" className={ETIQUETA}>
          Partida sugerida
        </label>
        <select id="p-partida" name="partida" defaultValue={pedido.partida_codigo ?? ''} className={CLASE_CAMPO}>
          <option value="">{opcionesPartida.length ? 'Sin indicar' : 'No hay partidas con crédito cargado'}</option>
          {opcionesPartida.map((x) => (
            <option key={x.codigo} value={x.codigo}>
              {x.texto}
            </option>
          ))}
        </select>
        <p className="mt-1 text-xs text-suave">
          Es una sugerencia: no reserva dinero. La partida definitiva la pone Contaduría en la imputación preventiva.
        </p>
        <div className="grid gap-x-3 sm:grid-cols-2">
          <div>
            <label htmlFor="p-rubro" className={ETIQUETA}>
              Rubro
            </label>
            <select id="p-rubro" name="rubro" defaultValue={pedido.rubro_id ?? ''} className={CLASE_CAMPO}>
              <option value="">{opcionesRubro.length ? 'Sin indicar' : 'No hay rubros cargados'}</option>
              {opcionesRubro.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.nombre}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="p-valor" className={ETIQUETA}>
              Valor estimado de toda la compra
            </label>
            <input
              id="p-valor"
              name="valor_estimado"
              inputMode="decimal"
              placeholder="$"
              defaultValue={precioParaCampo(pedido.valor_estimado ?? undefined)}
              className={CLASE_CAMPO}
            />
          </div>
        </div>
      </fieldset>
      <fieldset className="mt-5 border-t border-borde pt-1">
        <legend className="pr-2 text-sm font-semibold">Entrega</legend>
        <div className="grid gap-x-3 sm:grid-cols-2">
          <div>
            <label htmlFor="p-fecha" className="mt-2 block text-sm font-medium">
              Para cuándo se necesita
            </label>
            <CampoFecha
              id="p-fecha"
              name="fecha_necesaria"
              min={pedido.fecha}
              defaultValue={pedido.fecha_necesaria ?? ''}
              className={CLASE_CAMPO}
            />
          </div>
          <div>
            <label htmlFor="p-lugar" className="mt-2 block text-sm font-medium">
              Lugar de entrega
            </label>
            <input
              id="p-lugar"
              name="lugar_entrega"
              maxLength={200}
              defaultValue={pedido.lugar_entrega}
              className={CLASE_CAMPO}
            />
          </div>
        </div>
      </fieldset>
      <label htmlFor="p-obs" className={ETIQUETA}>
        Observaciones <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea
        id="p-obs"
        name="observaciones"
        maxLength={2000}
        rows={3}
        defaultValue={pedido.observaciones}
        className={CLASE_CAMPO}
      />
    </Accion>
  );
}

export function AgregarItem({ pedido }: { pedido: PedidoApi }) {
  return (
    <Accion
      accion={agregarItem}
      ocultos={{ pedido: pedido.id }}
      texto="Agregar artículo"
      titulo="Agregar artículo al pedido"
      textoConfirmar="Agregar"
      variante="principal"
    >
      <CamposItem prefijo="n" />
    </Accion>
  );
}

export function EditarItem({ pedido, item }: { pedido: PedidoApi; item: ItemPedidoApi }) {
  return (
    <Accion
      accion={actualizarItem}
      ocultos={{ pedido: pedido.id, item: item.id }}
      texto="Editar"
      accesible={item.descripcion}
      titulo={`Editar el artículo ${item.orden}`}
      textoConfirmar="Guardar"
    >
      <CamposItem prefijo={`e${item.orden}`} item={item} />
    </Accion>
  );
}

export function QuitarItem({ pedido, item }: { pedido: PedidoApi; item: ItemPedidoApi }) {
  return (
    <Accion
      accion={quitarItem}
      ocultos={{ pedido: pedido.id, item: item.id }}
      texto="Quitar"
      accesible={item.descripcion}
      titulo={`Quitar «${item.descripcion}» del pedido`}
      descripcion="El pedido todavía está en preparación: se puede quitar."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}

export function ConfirmarPedido({ pedido, proximaFoja }: { pedido: PedidoApi; proximaFoja: number }) {
  return (
    <Accion
      accion={confirmarPedido}
      ocultos={{ pedido: pedido.id }}
      texto="Confirmar pedido"
      titulo={`Confirmar el pedido n.º ${pedido.numero}/${pedido.anio}`}
      descripcion={`El pedido se agrega al expediente como actuación desde la foja ${proximaFoja} y ya no se puede cambiar. Después dale pase a quien corresponda (por ejemplo, Intendencia).`}
      textoConfirmar="Confirmar"
      variante="exito"
    >
      <label htmlFor="c-fojas" className={ETIQUETA}>
        Fojas que ocupa
      </label>
      <input
        id="c-fojas"
        name="fojas"
        inputMode="numeric"
        pattern="\d{1,3}"
        required
        defaultValue="1"
        className={`${CLASE_CAMPO} max-w-32`}
      />
    </Accion>
  );
}

// --- Compras -----------------------------------------------------------------------------------

/** «Último pagado: $ 1.000,00 el 22/12/2026, a …». Nada si no hay antecedente. */
export function UltimoPagado({ ultimo }: { ultimo?: UltimoPrecioApi }) {
  if (!ultimo) return null;
  return (
    <span className="block text-xs text-suave">
      Último pagado: {precioLegible(ultimo.precio)} el {fechaCalendario(ultimo.fecha)}, a {ultimo.proveedor}
    </span>
  );
}

function CamposPrecios({
  pedido,
  presupuesto,
  ultimos,
}: {
  pedido: PedidoApi;
  presupuesto?: PresupuestoApi;
  ultimos: UltimoPrecioApi[];
}) {
  const ultimo = (id: string) => ultimos.find((u) => u.item_id === id);
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-medium">Precio unitario de cada artículo</legend>
      <p className="text-xs text-suave">Dejá vacío lo que el proveedor no cotizó. Hasta 4 decimales.</p>
      <div className="mt-2 space-y-2">
        {pedido.items.map((i) => (
          <div key={i.id} className="grid items-center gap-1 sm:grid-cols-[1fr_12rem] sm:gap-3">
            <label htmlFor={`pr-${presupuesto?.id ?? 'n'}-${i.id}`} className="text-sm">
              {i.orden}. {i.descripcion}{' '}
              <span className="text-suave">
                ({cantidadLegible(i.cantidad)} {i.unidad})
              </span>
              <UltimoPagado ultimo={ultimo(i.id)} />
            </label>
            <input
              id={`pr-${presupuesto?.id ?? 'n'}-${i.id}`}
              name={`precio_${i.id}`}
              inputMode="decimal"
              defaultValue={precioParaCampo(presupuesto?.precios[i.id])}
              placeholder="$"
              className="w-full rounded-md border border-borde px-3 py-2 text-right"
            />
          </div>
        ))}
      </div>
    </fieldset>
  );
}

function CamposCondiciones({ presupuesto, prefijo }: { presupuesto?: PresupuestoApi; prefijo: string }) {
  return (
    <fieldset className="mt-5 border-t border-borde pt-1">
      <legend className="pr-2 text-sm font-semibold">Condiciones (lo que diga el presupuesto)</legend>
      <div className="grid gap-x-3 sm:grid-cols-3">
        <div>
          <label htmlFor={`${prefijo}-val`} className="mt-2 block text-sm font-medium">
            Válido hasta
          </label>
          <CampoFecha
            id={`${prefijo}-val`}
            name="valido_hasta"
            defaultValue={presupuesto?.valido_hasta ?? ''}
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor={`${prefijo}-plazo`} className="mt-2 block text-sm font-medium">
            Plazo de entrega
          </label>
          <input
            id={`${prefijo}-plazo`}
            name="plazo_entrega"
            maxLength={200}
            defaultValue={presupuesto?.plazo_entrega}
            placeholder="Por ejemplo: 10 días"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor={`${prefijo}-pago`} className="mt-2 block text-sm font-medium">
            Forma de pago
          </label>
          <input
            id={`${prefijo}-pago`}
            name="forma_pago"
            maxLength={200}
            defaultValue={presupuesto?.forma_pago}
            placeholder="Por ejemplo: 30 días"
            className={CLASE_CAMPO}
          />
        </div>
      </div>
      <label htmlFor={`${prefijo}-arch`} className={ETIQUETA}>
        Presupuesto original <span className="font-normal text-suave">(PDF, JPG o PNG)</span>
      </label>
      <CampoArchivo
        id={`${prefijo}-arch`}
        name="archivo"
        accept="application/pdf,image/jpeg,image/png"
      />
      {presupuesto?.archivo && (
        <p className="mt-1 text-xs text-suave">
          Ya está adjunto «{presupuesto.archivo}». Si elegís otro, lo reemplaza.
        </p>
      )}
    </fieldset>
  );
}

export function CargarPresupuesto({
  pedido,
  proveedores,
  ultimos,
  hoy,
  maximo,
}: {
  pedido: PedidoApi;
  ultimos: UltimoPrecioApi[];
  proveedores: ProveedorBreveApi[];
  hoy: string;
  maximo: number;
}) {
  const usados = new Set(pedido.presupuestos.map((p) => p.proveedor_id));
  const disponibles = proveedores.filter((p) => !usados.has(p.id));
  const lleno = pedido.presupuestos.length >= maximo;
  return (
    <Accion
      accion={cargarPresupuesto}
      ocultos={{ pedido: pedido.id }}
      texto="Cargar presupuesto"
      titulo="Cargar presupuesto"
      descripcion={
        lleno
          ? `El cuadro ya tiene ${maximo} presupuestos, el máximo configurado.`
          : 'Solo pueden cotizar proveedores inscriptos en el registro de proveedores.'
      }
      textoConfirmar="Cargar"
      variante="principal"
      ancho="44rem"
    >
      <label htmlFor="pp-prov" className={ETIQUETA}>
        Proveedor
      </label>
      <select id="pp-prov" name="proveedor" required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          {disponibles.length ? 'Elegí un proveedor inscripto' : 'No hay proveedores inscriptos disponibles'}
        </option>
        {disponibles.map((p) => (
          <option key={p.id} value={p.id}>
            {p.razon_social}
            {p.nombre_fantasia ? ` (${p.nombre_fantasia})` : ''}
          </option>
        ))}
      </select>
      <label htmlFor="pp-fecha" className={ETIQUETA}>
        Fecha del presupuesto
      </label>
      <CampoFecha id="pp-fecha" name="fecha" required max={hoy} defaultValue={hoy} className={`${CLASE_CAMPO} max-w-48`} />
      <CamposPrecios pedido={pedido} ultimos={ultimos} />
      <CamposCondiciones prefijo="pp" />
    </Accion>
  );
}

export function CorregirPresupuesto({
  pedido,
  presupuesto,
  ultimos,
  hoy,
}: {
  pedido: PedidoApi;
  ultimos: UltimoPrecioApi[];
  presupuesto: PresupuestoApi;
  hoy: string;
}) {
  return (
    <Accion
      accion={corregirPresupuesto}
      ocultos={{ pedido: pedido.id, presupuesto: presupuesto.id }}
      texto="Corregir"
      accesible={presupuesto.proveedor_nombre}
      titulo={`Corregir ${columna(presupuesto.columna)}: ${presupuesto.proveedor_nombre}`}
      textoConfirmar="Guardar"
      ancho="44rem"
    >
      <label htmlFor={`pf-${presupuesto.id}`} className={ETIQUETA}>
        Fecha del presupuesto
      </label>
      <CampoFecha
        id={`pf-${presupuesto.id}`}
        name="fecha"
        required
        max={hoy}
        defaultValue={presupuesto.fecha}
        className={`${CLASE_CAMPO} max-w-48`}
      />
      <CamposPrecios pedido={pedido} presupuesto={presupuesto} ultimos={ultimos} />
      <CamposCondiciones prefijo={`pc-${presupuesto.id}`} presupuesto={presupuesto} />
    </Accion>
  );
}

export function QuitarPresupuesto({ pedido, presupuesto }: { pedido: PedidoApi; presupuesto: PresupuestoApi }) {
  return (
    <Accion
      accion={quitarPresupuesto}
      ocultos={{ pedido: pedido.id, presupuesto: presupuesto.id }}
      texto="Quitar"
      accesible={presupuesto.proveedor_nombre}
      titulo={`Quitar ${columna(presupuesto.columna)}: ${presupuesto.proveedor_nombre}`}
      descripcion="Se borran sus precios del cuadro comparativo. Queda registrado en la auditoría."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}

export function Adjudicar({
  pedido,
  contratacion,
  proximaFoja,
}: {
  pedido: PedidoApi;
  contratacion: ContratacionApi | null;
  proximaFoja: number;
}) {
  const porId = new Map(pedido.presupuestos.map((p) => [p.id, p]));
  const conAvisos = pedido.presupuestos.filter((p) => p.avisos.length > 0);
  return (
    <Accion
      accion={adjudicar}
      ocultos={{ pedido: pedido.id }}
      texto="Adjudicar"
      titulo={`Adjudicar el pedido n.º ${pedido.numero}/${pedido.anio}`}
      descripcion={`Cada artículo va al menor precio. Si elegís otro presupuesto, escribí el motivo. El cuadro comparativo se agrega al expediente desde la foja ${proximaFoja}.`}
      textoConfirmar="Adjudicar"
      variante="exito"
      ancho="48rem"
    >
      {conAvisos.length > 0 && (
        <div className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <p className="font-medium">Revisá antes de adjudicar:</p>
          <ul className="mt-1 list-disc pl-5">
            {conAvisos.map((p) => (
              <li key={p.id}>
                {columna(p.columna)} {p.proveedor_nombre}: {p.avisos.join(' ')}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-4 space-y-4">
        {pedido.items.map((i) => {
          const ofertas = pedido.presupuestos.filter((p) => i.id in p.precios);
          const menor = i.con_menor_precio.map((id) => porId.get(id)).filter((p) => p !== undefined);
          return (
            <fieldset key={i.id} className="rounded-md border border-borde p-3">
              <legend className="px-1 text-sm font-medium">
                {i.orden}. {i.descripcion} ({cantidadLegible(i.cantidad)} {i.unidad})
              </legend>
              {ofertas.length === 0 ? (
                <>
                  <p className="text-sm text-error">Ningún presupuesto cotizó este artículo.</p>
                  <label className="mt-2 flex items-start gap-2 text-sm">
                    <input type="checkbox" name="desierto" value={i.id} className="mt-1" />
                    Declararlo desierto: queda fuera de esta compra y se adjudica el resto
                  </label>
                </>
              ) : (
                <>
                  <label htmlFor={`el-${i.id}`} className="block text-sm">
                    Adjudicar a
                  </label>
                  <select id={`el-${i.id}`} name={`eleccion_${i.id}`} defaultValue="" className={CLASE_CAMPO}>
                    <option value="">
                      Menor precio: {menor.map((p) => `${columna(p.columna)} ${p.proveedor_nombre}`).join(' o ')} (
                      {precioLegible(i.menor_precio)})
                    </option>
                    {ofertas
                      .filter((p) => !i.con_menor_precio.includes(p.id))
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {columna(p.columna)} {p.proveedor_nombre} ({precioLegible(p.precios[i.id])})
                        </option>
                      ))}
                  </select>
                  <label htmlFor={`mo-${i.id}`} className="mt-2 block text-sm">
                    Motivo <span className="text-suave">(solo si no es el menor precio)</span>
                  </label>
                  <input id={`mo-${i.id}`} name={`motivo_${i.id}`} maxLength={1000} className={CLASE_CAMPO} />
                </>
              )}
            </fieldset>
          );
        })}
      </div>
      {contratacion?.elegida?.regla && (
        <fieldset className="mt-4 rounded-md border border-borde p-3">
          <legend className="px-1 text-sm font-medium">Tipo de contratación: {contratacion.elegida.nombre}</legend>
          {contratacion.observaciones.length > 0 && (
            <ul className="list-disc pl-5 text-sm text-amber-900">
              {contratacion.observaciones.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
          )}
          {contratacion.elegida.regla.impide_adjudicar ? (
            <p className="mt-2 text-sm text-suave">Si falta algo de lo que pide este tipo, no se puede adjudicar.</p>
          ) : (
            <>
              <label htmlFor="ad-tipo" className="mt-2 block text-sm">
                Motivo para adjudicar igual{' '}
                <span className="text-suave">(solo si no se cumple algo de lo que pide)</span>
              </label>
              <input id="ad-tipo" name="motivo_tipo" maxLength={1000} className={CLASE_CAMPO} />
            </>
          )}
        </fieldset>
      )}
      <label htmlFor="ad-fojas" className={ETIQUETA}>
        Fojas que ocupa el cuadro
      </label>
      <input
        id="ad-fojas"
        name="fojas"
        inputMode="numeric"
        pattern="\d{1,3}"
        required
        defaultValue="1"
        className={`${CLASE_CAMPO} max-w-32`}
      />
    </Accion>
  );
}

export function Reabrir({ pedido }: { pedido: PedidoApi }) {
  return (
    <Accion
      accion={reabrir}
      ocultos={{ pedido: pedido.id }}
      texto="Reabrir cuadro"
      titulo="Reabrir el cuadro comparativo"
      descripcion="Para corregir un precio o la adjudicación mientras Compras tiene el expediente. Queda constancia en el expediente con el motivo."
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Reabrir"
      variante="peligro"
    />
  );
}
