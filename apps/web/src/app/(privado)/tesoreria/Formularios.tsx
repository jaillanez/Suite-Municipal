'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { centavos, importeParaCampo, RESULTADOS } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';
import {
  MEDIOS,
  netoEnCentavos,
  nombreConcepto,
  porcentaje,
  textoVigencia,
  type CalculoRetencionesApi,
  type CircuitoApi,
  type FilaPagoApi,
  type PagoApi,
} from '@/lib/tesoreria';

import { Fojas } from '../gasto/Formularios';
import { Accion } from '../presupuesto/Accion';
import {
  anularOrden,
  anularPago,
  emitirOrden,
  intervenir,
  pagar,
  recalcularRetenciones,
  registrarRecibo,
} from './acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

function Fecha({ id, hoy, nombre = 'fecha', etiqueta = 'Fecha' }: { id: string; hoy: string; nombre?: string; etiqueta?: string }) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        {etiqueta}
      </label>
      <CampoFecha id={id} name={nombre} required max={hoy} defaultValue={hoy} className={CLASE_CAMPO} />
    </>
  );
}

export function EmitirOrden({
  pedido,
  compromiso,
  circuito,
  numero,
}: {
  pedido: string;
  compromiso: string;
  circuito: CircuitoApi;
  numero: number;
}) {
  const total = circuito.lineas_compromiso.reduce((acc, l) => acc + (centavos(importeParaCampo(l.importe)) ?? 0), 0);
  return (
    <Accion
      accion={emitirOrden}
      ocultos={{ pedido, compromiso }}
      texto="Emitir orden de pago"
      titulo="Afectación presupuestaria: orden de pago"
      descripcion={`Se emite con el n.º ${numero} por ${pesos((total / 100).toFixed(2))}, un renglón por cada factura del compromiso. Se agrega al expediente; después se imprime para las firmas.`}
      textoConfirmar="Emitir"
      variante="exito"
      ancho="44rem"
    >
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Medio de pago de cada beneficiario</legend>
        <div className="mt-2 space-y-2">
          {circuito.lineas_compromiso.map((l) => (
            <div key={l.factura_id} className="grid gap-2 sm:grid-cols-[1fr_12rem] sm:items-center">
              <label htmlFor={`op-medio-${l.factura_id}`} className="text-sm">
                {l.proveedor_nombre} <span className="text-suave">({pesos(l.importe)})</span>
              </label>
              <select
                id={`op-medio-${l.factura_id}`}
                name={`medio_${l.factura_id}`}
                required
                defaultValue=""
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí
                </option>
                {MEDIOS.map((m) => (
                  <option key={m.valor} value={m.valor}>
                    {m.etiqueta}
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
      </fieldset>
      <label htmlFor="op-vence" className={ETIQUETA}>
        Fecha de vencimiento de la obligación <span className="font-normal text-suave">(opcional)</span>
      </label>
      <CampoFecha id="op-vence" name="vencimiento" min={circuito.hoy} className={`${CLASE_CAMPO} max-w-56`} />
      <Fojas id="op-fojas" />
    </Accion>
  );
}

export function AnularOrden({ pedido, compromiso, numero }: { pedido: string; compromiso: string; numero: string }) {
  return (
    <Accion
      accion={anularOrden}
      ocultos={{ pedido, compromiso }}
      texto="Anular orden de pago"
      titulo={`Anular la orden de pago n.º ${numero}`}
      descripcion="Solo si Tesorería todavía no pagó. Queda constancia en el expediente y después se puede emitir otra."
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function Intervenir({ pedido, compromiso, numero }: { pedido: string; compromiso: string; numero: string }) {
  return (
    <Accion
      accion={intervenir}
      ocultos={{ pedido, compromiso }}
      texto="Registrar intervención concomitante"
      titulo={`Intervención concomitante sobre la orden n.º ${numero}`}
      descripcion="Lleva el número que sigue en la numeración de Auditoría (la misma de la preventiva)."
      textoConfirmar="Registrar"
      variante="principal"
      ancho="40rem"
    >
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Dictamen</legend>
        <div className="mt-2 space-y-1">
          {RESULTADOS.map((r) => (
            <label key={r.valor} className="flex items-center gap-2 text-sm">
              <input type="radio" name="resultado" value={r.valor} required />
              {r.etiqueta}
            </label>
          ))}
        </div>
      </fieldset>
      <label htmlFor="ic-obs" className={ETIQUETA}>
        Observaciones <span className="font-normal text-suave">(obligatorias si no es favorable)</span>
      </label>
      <textarea
        id="ic-obs"
        name="observaciones"
        rows={4}
        maxLength={4000}
        placeholder="Tesorería procederá al pago con los medios habilitados y rendirá dentro de las 48 h…"
        className={CLASE_CAMPO}
      />
      <Fojas id="ic-fojas" />
    </Accion>
  );
}

function CamposRetenciones({ pedido, fila, hoy }: { pedido: string; fila: FilaPagoApi; hoy: string }) {
  const [fecha, setFecha] = useState(hoy);
  const [sinIva, setSinIva] = useState('');
  const [calculo, setCalculo] = useState<CalculoRetencionesApi | null>(fila.calculo);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const sugeridas = calculo?.sugeridas ?? [];
  const inicial = (c: CalculoRetencionesApi | null) =>
    Object.fromEntries((c?.sugeridas ?? []).map((s) => [s.tipo_id, importeParaCampo(s.importe)]));
  const [valores, setValores] = useState<Record<string, string>>(inicial(fila.calculo));
  const [elecciones, setElecciones] = useState<Record<string, { concepto: string; condicion: string }>>({});
  const faltaSinIva = calculo !== null && calculo.pide_sin_iva && calculo.importe_sin_iva === null;
  const neto = netoEnCentavos(fila.importe, faltaSinIva ? [] : Object.values(valores));
  const cambiada =
    !faltaSinIva &&
    sugeridas.some((s) => (centavos(valores[s.tipo_id] || '0') ?? -1) !== centavos(importeParaCampo(s.importe)));

  async function recalcular(
    nuevaFecha: string,
    nuevoSinIva: string,
    nuevasElecciones: Record<string, { concepto: string; condicion: string }> = elecciones,
  ) {
    if (!nuevaFecha) return;
    setCargando(true);
    const r = await recalcularRetenciones(pedido, fila.linea_id, nuevaFecha, nuevoSinIva, nuevasElecciones);
    setCargando(false);
    if (!r.ok) {
      setError(r.mensaje);
      return;
    }
    setError(null);
    setCalculo(r.calculo);
    setValores(inicial(r.calculo));
  }

  return (
    <>
      <label htmlFor={`pa-fecha-${fila.linea_id}`} className={ETIQUETA}>
        Fecha del pago
      </label>
      <CampoFecha
        id={`pa-fecha-${fila.linea_id}`}
        name="fecha"
        required
        max={hoy}
        value={fecha}
        alCambiar={(iso) => {
          setFecha(iso);
          void recalcular(iso, sinIva);
        }}
        aria-describedby={`pa-fecha-${fila.linea_id}-ayuda`}
        className={`${CLASE_CAMPO} max-w-56`}
      />
      <p id={`pa-fecha-${fila.linea_id}-ayuda`} className="mt-1 text-xs text-suave">
        Las retenciones usan los parámetros vigentes a esta fecha.
      </p>
      {calculo?.pide_sin_iva && (
        <>
          <label htmlFor={`pa-siniva-${fila.linea_id}`} className={ETIQUETA}>
            Importe sin IVA de la factura
          </label>
          <input
            id={`pa-siniva-${fila.linea_id}`}
            name="importe_sin_iva"
            inputMode="decimal"
            required
            value={sinIva}
            onChange={(e) => setSinIva(e.target.value)}
            onBlur={() => void recalcular(fecha, sinIva)}
            aria-describedby={`pa-siniva-${fila.linea_id}-ayuda`}
            className={`${CLASE_CAMPO} max-w-56 text-right`}
          />
          <p id={`pa-siniva-${fila.linea_id}-ayuda`} className="mt-1 text-xs text-suave">
            Alguna retención vigente se calcula sin IVA o sobre el IVA. Total de la factura: {pesos(fila.importe)}.
          </p>
        </>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}
      {cargando && (
        <p className="mt-2 text-sm text-suave" role="status">
          Calculando las retenciones…
        </p>
      )}
      {calculo && calculo.sin_vigencia.length > 0 && (
        <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          Sin parámetros vigentes a esa fecha (no se retienen): {calculo.sin_vigencia.join(', ')}. Se cargan en
          Tesorería → Retenciones → Parámetros y versiones.
        </p>
      )}
      {sugeridas.length === 0 ? (
        <p className="mt-4 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          No hay retenciones vigentes a esa fecha: el pago se registra sin retener.
        </p>
      ) : faltaSinIva ? (
        <p className="mt-4 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          Escribí el importe sin IVA de la factura para calcular las retenciones.
        </p>
      ) : (
        <fieldset className="mt-4">
          <legend className="text-sm font-medium">Retenciones</legend>
          <p className="text-xs text-suave">
            Calculadas sobre lo que el proveedor cobró en el mes por el mismo concepto, con la regla vigente a la fecha
            del pago para su concepto y condición (los de su ficha, si los tiene). Si cambiás un importe, escribí el
            motivo.
          </p>
          <div className="mt-2 space-y-3">
            {sugeridas.map((s) => (
              <div key={s.tipo_id} className="grid gap-2 sm:grid-cols-[1fr_10rem] sm:items-start">
                <div className="text-sm">
                  <label htmlFor={`pa-ret-${s.tipo_id}`} className="font-medium">
                    {s.nombre}
                    {s.alicuota && <span className="font-normal text-suave"> ({porcentaje(s.alicuota)})</span>}
                  </label>
                  {(s.conceptos.length > 1 || s.condiciones.length > 1 || s.falta) && (
                    <div className="mt-1 grid gap-2 sm:grid-cols-2">
                      {(
                        [
                          ['concepto', 'Concepto', s.conceptos, s.concepto_id],
                          ['condicion', 'Condición del proveedor', s.condiciones, s.condicion_id],
                        ] as const
                      ).map(([campo, etiqueta, opciones, elegido]) => (
                        <div key={campo}>
                          <label htmlFor={`pa-${campo}-${s.tipo_id}`} className="block text-xs text-suave">
                            {etiqueta}
                          </label>
                          <select
                            id={`pa-${campo}-${s.tipo_id}`}
                            value={elegido ?? ''}
                            onChange={(e) => {
                              const actual = elecciones[s.tipo_id] ?? {
                                concepto: s.concepto_id ?? '',
                                condicion: s.condicion_id ?? '',
                              };
                              const nuevas = {
                                ...elecciones,
                                [s.tipo_id]: {
                                  ...actual,
                                  [campo]: e.target.value,
                                },
                              };
                              setElecciones(nuevas);
                              void recalcular(fecha, sinIva, nuevas);
                            }}
                            className={`${CLASE_CAMPO} mt-0 py-1 text-sm`}
                          >
                            <option value="">Elegí…</option>
                            {opciones.map((o) => (
                              <option key={o.id} value={o.id}>
                                {campo === 'concepto' ? nombreConcepto(o) : o.nombre}
                              </option>
                            ))}
                          </select>
                        </div>
                      ))}
                    </div>
                  )}
                  {s.concepto_id && <input type="hidden" name={`concepto_${s.tipo_id}`} value={s.concepto_id} />}
                  {s.condicion_id && <input type="hidden" name={`condicion_${s.tipo_id}`} value={s.condicion_id} />}
                  {s.falta ? (
                    <span role="alert" className="mt-1 block text-xs text-amber-900">
                      {s.falta}
                    </span>
                  ) : (
                    <span className="mt-1 block text-xs text-suave">
                      {s.base_calculo_etiqueta}: {s.base && pesos(s.base)} · {s.detalle}
                      {s.exclusion_numero && ` (certificado n.º ${s.exclusion_numero})`}
                    </span>
                  )}
                  <span className="block text-xs text-suave">
                    Versión {textoVigencia(s.vigencia_desde, s.vigencia_hasta)}
                    {s.norma && ` · ${s.norma}`}
                  </span>
                </div>
                <input
                  id={`pa-ret-${s.tipo_id}`}
                  name={`retencion_${s.tipo_id}`}
                  inputMode="decimal"
                  value={valores[s.tipo_id] ?? ''}
                  onChange={(e) => setValores({ ...valores, [s.tipo_id]: e.target.value })}
                  className={`${CLASE_CAMPO} text-right`}
                />
              </div>
            ))}
          </div>
          {cambiada && (
            <>
              <label htmlFor="pa-motivo" className={ETIQUETA}>
                Motivo del cambio
              </label>
              <textarea
                id="pa-motivo"
                name="motivo_ajuste"
                required
                minLength={10}
                rows={2}
                maxLength={1000}
                placeholder="Certificado de exclusión de Rentas n.º …"
                className={CLASE_CAMPO}
              />
            </>
          )}
        </fieldset>
      )}
      <p className="mt-3 text-right text-sm" role="status">
        Neto a pagar: <strong>{neto === null ? '—' : pesos((neto / 100).toFixed(2))}</strong>
      </p>
    </>
  );
}

export function Pagar({
  pedido,
  compromiso,
  fila,
  circuito,
}: {
  pedido: string;
  compromiso: string;
  fila: FilaPagoApi;
  circuito: CircuitoApi;
}) {
  const sinCuentas = circuito.cuentas.length === 0;
  return (
    <Accion
      accion={pagar}
      ocultos={{ pedido, compromiso, linea: fila.linea_id }}
      texto="Registrar pago"
      accesible={`a ${fila.proveedor_nombre}`}
      titulo={`Pago a ${fila.proveedor_nombre}`}
      descripcion={`${fila.factura} · ${pesos(fila.importe)}. Se agrega al expediente con las retenciones y sus certificados.`}
      textoConfirmar="Registrar pago"
      variante="exito"
      ancho="46rem"
    >
      {sinCuentas ? (
        <p role="alert" className="mt-4 text-sm text-error">
          No hay cuentas del municipio cargadas. Agregalas en Tesorería → Configuración.
        </p>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor={`pa-medio-${fila.linea_id}`} className={ETIQUETA}>
                Medio
              </label>
              <select
                id={`pa-medio-${fila.linea_id}`}
                name="medio"
                required
                defaultValue={fila.medio}
                className={CLASE_CAMPO}
              >
                {MEDIOS.map((m) => (
                  <option key={m.valor} value={m.valor}>
                    {m.etiqueta}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor={`pa-cuenta-${fila.linea_id}`} className={ETIQUETA}>
                Cuenta del municipio
              </label>
              <select
                id={`pa-cuenta-${fila.linea_id}`}
                name="cuenta"
                required
                defaultValue={circuito.cuentas.length === 1 ? circuito.cuentas[0]?.id : ''}
                className={CLASE_CAMPO}
              >
                <option value="" disabled>
                  Elegí la cuenta
                </option>
                {circuito.cuentas.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.nombre}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor={`pa-comp-${fila.linea_id}`} className={ETIQUETA}>
                N.º de cheque o de transferencia
              </label>
              <input
                id={`pa-comp-${fila.linea_id}`}
                name="comprobante"
                required
                maxLength={40}
                className={CLASE_CAMPO}
              />
            </div>
          </div>
          <CamposRetenciones pedido={pedido} fila={fila} hoy={circuito.hoy} />
          <Fojas id={`pa-fojas-${fila.linea_id}`} />
        </>
      )}
    </Accion>
  );
}

export function AnularPago({ pedido, compromiso, pago }: { pedido: string; compromiso: string; pago: PagoApi }) {
  return (
    <Accion
      accion={anularPago}
      ocultos={{ pedido, compromiso, pago: pago.id }}
      texto="Anular pago"
      accesible={`a ${pago.proveedor_nombre}`}
      titulo={`Anular el pago a ${pago.proveedor_nombre}`}
      descripcion={`${pago.medio_etiqueta} n.º ${pago.comprobante}. Se anulan también sus certificados de retención. Queda constancia en el expediente.`}
      observacion="obligatoria"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anular"
      variante="peligro"
    />
  );
}

export function Recibo({
  pedido,
  compromiso,
  pago,
  hoy,
}: {
  pedido: string;
  compromiso: string;
  pago: PagoApi;
  hoy: string;
}) {
  return (
    <Accion
      accion={registrarRecibo}
      ocultos={{ pedido, compromiso, pago: pago.id }}
      texto="Agregar recibo"
      accesible={`de ${pago.proveedor_nombre}`}
      titulo={`Recibo de ${pago.proveedor_nombre}`}
      descripcion={`Por el pago de ${pesos(pago.importe)} del ${pago.fecha.split('-').reverse().join('/')}.`}
      textoConfirmar="Agregar"
      variante="principal"
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`rc-num-${pago.id}`} className={ETIQUETA}>
            Número del recibo
          </label>
          <input
            id={`rc-num-${pago.id}`}
            name="numero"
            required
            maxLength={40}
            placeholder="0001-00000123"
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <Fecha id={`rc-fecha-${pago.id}`} hoy={hoy} />
        </div>
      </div>
      <Fojas id={`rc-fojas-${pago.id}`} />
    </Accion>
  );
}
