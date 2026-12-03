'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import { centavos, importeParaCampo, TIPOS_FACTURA, type EstadoGastoApi, type FilaProveedorApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import { anularFactura, anularRemito, emitirCompromiso, registrarFactura, registrarRemito } from './acciones';
import { ETIQUETA, Fojas } from './Formularios';

function Proveedor({ id, filas }: { id: string; filas: FilaProveedorApi[] }) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        Proveedor
      </label>
      <select
        id={id}
        name="proveedor"
        required
        defaultValue={filas.length === 1 ? filas[0]?.proveedor_id : ''}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí el proveedor
        </option>
        {filas.map((f) => (
          <option key={f.proveedor_id} value={f.proveedor_id}>
            {f.nombre} ({pesos(f.total)})
          </option>
        ))}
      </select>
    </>
  );
}

function Fecha({ id, hoy }: { id: string; hoy: string }) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        Fecha
      </label>
      <input id={id} name="fecha" type="date" required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
    </>
  );
}

export function RegistrarRemito({ estado, hoy }: { estado: EstadoGastoApi; hoy: string }) {
  const faltan = estado.ejecucion.proveedores.filter((f) => !f.remito);
  return (
    <Accion
      accion={registrarRemito}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Agregar remito conformado"
      titulo="Remito conformado"
      descripcion="El remito del proveedor con la firma de «Recibí conforme». Se agrega al expediente."
      textoConfirmar="Agregar"
      variante="principal"
      ancho="40rem"
    >
      <Proveedor id="re-proveedor" filas={faltan} />
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="re-numero" className={ETIQUETA}>
            Número de remito
          </label>
          <input
            id="re-numero"
            name="numero"
            required
            maxLength={30}
            placeholder="0001-00010287"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <Fecha id="re-fecha" hoy={hoy} />
        </div>
      </div>
      <label htmlFor="re-obs" className={ETIQUETA}>
        Observaciones <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea id="re-obs" name="observaciones" rows={2} maxLength={2000} className={CLASE_CAMPO} />
      <Fojas id="re-fojas" />
    </Accion>
  );
}

export function AnularRemito({ estado, fila }: { estado: EstadoGastoApi; fila: FilaProveedorApi }) {
  if (!fila.remito) return null;
  return (
    <Accion
      accion={anularRemito}
      ocultos={{ pedido: estado.pedido_id, remito: fila.remito.id }}
      texto="Anular remito"
      accesible={`de ${fila.nombre}`}
      titulo={`Anular el remito n.º ${fila.remito.numero}`}
      descripcion={`De ${fila.nombre}. Queda constancia en el expediente y después se puede cargar de nuevo.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function RegistrarFactura({ estado, hoy }: { estado: EstadoGastoApi; hoy: string }) {
  const listas = estado.ejecucion.proveedores.filter((f) => f.remito && !f.factura);
  const unica = listas.length === 1 ? listas[0] : undefined;
  return (
    <Accion
      accion={registrarFactura}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Agregar factura"
      titulo="Factura del proveedor"
      descripcion="El importe tiene que ser el que autoriza el decreto para ese proveedor. Se agrega al expediente."
      textoConfirmar="Agregar"
      variante="principal"
      ancho="44rem"
    >
      <Proveedor id="fa-proveedor" filas={listas} />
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
            defaultValue={unica ? importeParaCampo(unica.total) : ''}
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

export function AnularFactura({ estado, fila }: { estado: EstadoGastoApi; fila: FilaProveedorApi }) {
  if (!fila.factura) return null;
  return (
    <Accion
      accion={anularFactura}
      ocultos={{ pedido: estado.pedido_id, factura: fila.factura.id }}
      texto="Anular factura"
      accesible={`de ${fila.nombre}`}
      titulo={`Anular la ${fila.factura.comprobante}`}
      descripcion={`De ${fila.nombre}. Queda constancia en el expediente y después se puede cargar de nuevo.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function EmitirCompromiso({ estado, numero }: { estado: EstadoGastoApi; numero: number }) {
  const total = estado.ejecucion.proveedores.reduce((acc, f) => acc + (centavos(f.factura?.importe ?? '0') ?? 0), 0);
  return (
    <Accion
      accion={emitirCompromiso}
      ocultos={{ pedido: estado.pedido_id }}
      texto="Emitir compromiso de gastos"
      titulo="Afectación presupuestaria: compromiso de gastos"
      descripcion={`Se emite con el n.º ${numero} e imputa definitivamente lo facturado (${pesos((total / 100).toFixed(2))}). Se agrega al expediente.`}
      textoConfirmar="Emitir"
      variante="exito"
    >
      <Fojas id="co-fojas" />
    </Accion>
  );
}
