/** Tipos de la API de Tesorería (orden de pago, intervención concomitante, pago, retenciones) y
 *  funciones puras (se prueban sin servidor). */

import { centavos } from './gasto';

export type EtapaPago = 'orden' | 'intervencion' | 'pago' | 'recibos' | 'pagada';
export type MedioPago = 'cheque' | 'transferencia';

export interface AccesoTesoreriaApi {
  participa: boolean;
  anio: number;
  hoy: string;
  oficina_tesoreria: string;
  oficina_contaduria: string;
  oficina_auditoria: string;
  es_contaduria: boolean;
  es_auditoria: boolean;
  es_tesoreria: boolean;
  administra: boolean;
  configura: boolean;
  cuit_agente: string;
  inscripcion_agente: string;
}

export interface CuentaApi {
  id: string;
  banco: string;
  numero: string;
  denominacion: string;
  activa: boolean;
}

export interface TipoRetencionApi {
  id: string;
  nombre: string;
  organismo: string;
  alicuota: string;
  minimo_mensual: string;
  activa: boolean;
}

export interface NumeracionTesoreriaApi {
  anio: number;
  orden_pago: number;
  certificado: number;
}

export interface RetencionApi {
  id: string;
  tipo_nombre: string;
  organismo: string;
  alicuota: string;
  base: string;
  calculado: string;
  importe: string;
  motivo_ajuste: string;
  certificado: string | null;
}

export interface PagoApi {
  id: string;
  fecha: string;
  medio: MedioPago;
  medio_etiqueta: string;
  cuenta: string;
  comprobante: string;
  importe: string;
  retenciones: string;
  neto: string;
  recibo_numero: string;
  recibo_fecha: string | null;
  creado_por: string;
  anulado: boolean;
  motivo_anulacion: string;
  anulado_por: string | null;
  proveedor_nombre: string;
  detalle_retenciones: RetencionApi[];
}

export interface SugeridaApi {
  tipo_id: string;
  nombre: string;
  alicuota: string;
  minimo_mensual: string;
  acumulado_previo: string;
  importe: string;
}

export interface FilaPagoApi {
  linea_id: string;
  proveedor_nombre: string;
  cuit: string;
  factura: string;
  medio: MedioPago;
  medio_etiqueta: string;
  importe: string;
  pago: PagoApi | null;
  sugeridas: SugeridaApi[];
}

export interface OrdenApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  vencimiento: string | null;
  importe: string;
  creada_por: string;
  anulada: boolean;
  motivo_anulacion: string;
  anulada_por: string | null;
}

export interface IntervencionConcomitanteApi {
  numero: number;
  anio: number;
  fecha: string;
  resultado: 'favorable' | 'favorable_salvedades' | 'observada';
  resultado_etiqueta: string;
  observaciones: string;
  creada_por: string;
}

export interface CircuitoApi {
  etapa: EtapaPago | null;
  etapa_etiqueta: string | null;
  hoy: string;
  lineas_compromiso: { factura_id: string; proveedor_nombre: string; importe: string }[];
  orden: OrdenApi | null;
  anuladas: OrdenApi[];
  intervenciones: IntervencionConcomitanteApi[];
  filas: FilaPagoApi[];
  pagos_anulados: PagoApi[];
  acciones: {
    orden: boolean;
    anular_orden: boolean;
    intervencion: boolean;
    pagar: boolean;
    anular_pago: boolean;
    recibo: boolean;
  };
  cuentas: { id: string; nombre: string }[];
}

export interface FilaOrdenApi {
  id: string;
  pedido_id: string;
  numero: number;
  anio: number;
  fecha: string;
  expediente: string;
  asunto: string;
  importe: string;
  anulada: boolean;
  etapa: EtapaPago | null;
  etapa_etiqueta: string;
}

export interface DocumentoOrdenApi {
  id: string;
  pedido_id: string;
  numero: number;
  anio: number;
  fecha: string;
  vencimiento: string | null;
  expediente: string;
  asunto: string;
  preventiva: string;
  compromiso: string;
  decreto: string;
  importe: string;
  importe_letras: string;
  anulada: boolean;
  motivo_anulacion: string;
  creada_por: string;
  lineas: { proveedor_nombre: string; cuit: string; factura: string; medio_etiqueta: string; importe: string }[];
}

export interface FilaRetencionApi {
  id: string;
  certificado: string;
  fecha: string;
  tipo_nombre: string;
  organismo: string;
  proveedor_nombre: string;
  cuit: string;
  orden: string;
  expediente: string;
  base: string;
  alicuota: string;
  importe: string;
}

export interface CertificadoApi extends FilaRetencionApi {
  factura: string;
  cuit_agente: string;
  inscripcion_agente: string;
  minimo_mensual: string;
  acumulado_previo: string;
  retenido_previo: string;
  emitido_por: string;
  emitido_en: string;
}

export const MEDIOS: { valor: MedioPago; etiqueta: string }[] = [
  { valor: 'cheque', etiqueta: 'Cheque' },
  { valor: 'transferencia', etiqueta: 'Transferencia' },
];

/** Los tres pasos después del compromiso, con la oficina que los hace. */
export const PASOS_PAGO: { etapa: Exclude<EtapaPago, 'pagada' | 'recibos'>; titulo: string }[] = [
  { etapa: 'orden', titulo: 'Orden de pago' },
  { etapa: 'intervencion', titulo: 'Intervención concomitante' },
  { etapa: 'pago', titulo: 'Pago y recibos' },
];

const ORDEN: EtapaPago[] = ['orden', 'intervencion', 'pago', 'recibos', 'pagada'];

/** Estado de cada paso respecto de la etapa actual (pagos y recibos son el mismo paso). */
export function estadoEtapaPago(etapa: EtapaPago, actual: EtapaPago): 'hecho' | 'actual' | 'pendiente' {
  const a = actual === 'recibos' ? ORDEN.indexOf('pago') : ORDEN.indexOf(actual);
  const p = ORDEN.indexOf(etapa);
  if (p < a) return 'hecho';
  return p === a ? 'actual' : 'pendiente';
}

/** `"2.5000"` → `"2,5 %"`. */
export function porcentaje(valor: string): string {
  const [entero = '0', dec = ''] = valor.split('.');
  const limpio = dec.replace(/0+$/, '');
  return `${entero}${limpio ? `,${limpio}` : ''} %`;
}

/** Neto a pagar en centavos: importe − retenciones escritas. Null si alguna no se entiende. */
export function netoEnCentavos(importe: string, retenciones: string[]): number | null {
  const total = centavos(importe.replace('.', ','));
  if (total === null) return null;
  let suma = 0;
  for (const r of retenciones) {
    const c = r.trim() === '' ? 0 : centavos(r);
    if (c === null) return null;
    suma += c;
  }
  return total - suma;
}

export function claseEtapa(etapa: EtapaPago | null): string {
  if (etapa === null) return 'bg-fondo text-suave';
  return etapa === 'pagada' ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900';
}
