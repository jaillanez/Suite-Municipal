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
  /** Ve parámetros, versiones, historial, retenciones practicadas y certificados (sin cambiar). */
  ve_retenciones: boolean;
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

export type BaseCalculo = 'total' | 'sin_iva' | 'iva';

export const BASES: { valor: BaseCalculo; etiqueta: string; ayuda: string }[] = [
  { valor: 'total', etiqueta: 'Total de la factura', ayuda: 'Lo que manda pagar la orden.' },
  {
    valor: 'sin_iva',
    etiqueta: 'Importe sin IVA',
    ayuda: 'Al pagar, Tesorería escribe el importe sin IVA de la factura.',
  },
  { valor: 'iva', etiqueta: 'Solo el IVA', ayuda: 'Total de la factura menos el importe sin IVA.' },
];

/** Parámetros de una retención en un período (versión por vigencia). */
export interface VersionRetencionApi {
  id: string;
  desde: string;
  hasta: string | null;
  alicuota: string;
  minimo_mensual: string;
  base: BaseCalculo;
  base_etiqueta: string;
  norma: string;
  observaciones: string;
  creada_por: string;
  creada_en: string;
  actualizada_por: string;
  actualizada_en: string;
  /** Retenciones practicadas con esta versión: si hay, no cambian alícuota, mínimo, base ni inicio. */
  usos: number;
  primer_pago: string | null;
  ultimo_pago: string | null;
}

export interface TipoRetencionApi {
  id: string;
  nombre: string;
  organismo: string;
  activa: boolean;
  /** La versión que vale hoy (null si no hay ninguna vigente). */
  vigente: VersionRetencionApi | null;
  /** De la más nueva a la más vieja. */
  versiones: VersionRetencionApi[];
}

export interface CambioRetencionApi {
  ocurrido_en: string;
  quien: string;
  accion: string;
  anterior: Record<string, string | null>;
  nueva: Record<string, string | null>;
  motivo: string;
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
  base_calculo: BaseCalculo;
  base_calculo_etiqueta: string;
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
  organismo: string;
  version_id: string;
  vigencia_desde: string;
  vigencia_hasta: string | null;
  norma: string;
  alicuota: string;
  minimo_mensual: string;
  base_calculo: BaseCalculo;
  base_calculo_etiqueta: string;
  base: string;
  acumulado_previo: string;
  importe: string;
}

/** Retenciones de un pago a una fecha, con la versión vigente de cada una. */
export interface CalculoRetencionesApi {
  fecha: string;
  sugeridas: SugeridaApi[];
  /** Retenciones activas sin versión vigente a esa fecha: no se retienen. */
  sin_vigencia: string[];
  pide_sin_iva: boolean;
  importe_sin_iva: string | null;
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
  calculo: CalculoRetencionesApi | null;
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
  base_calculo_etiqueta: string;
  base: string;
  alicuota: string;
  importe: string;
}

export interface CertificadoApi extends FilaRetencionApi {
  factura: string;
  cuit_agente: string;
  inscripcion_agente: string;
  minimo_mensual: string;
  norma: string;
  vigencia: string;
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

/** `"2026-01-01", null` → `"desde el 01/01/2026"`; con fin → `"del 01/01/2026 al 30/06/2026"`. */
export function textoVigencia(desde: string, hasta: string | null): string {
  const f = (iso: string) => iso.split('-').reverse().join('/');
  return hasta ? `del ${f(desde)} al ${f(hasta)}` : `desde el ${f(desde)}`;
}

/** La versión que vale en una fecha (`aaaa-mm-dd`), o null. */
export function versionVigente<T extends { desde: string; hasta: string | null }>(
  versiones: T[],
  fecha: string,
): T | null {
  return versiones.find((v) => v.desde <= fecha && (v.hasta === null || fecha <= v.hasta)) ?? null;
}

/** Cómo se lee cada cambio del historial de una retención. */
export const ACCIONES_HISTORIAL: Record<string, string> = {
  'tesoreria.retencion.tipo': 'Retención (nombre, organismo o estado)',
  'tesoreria.retencion.version.agregar': 'Versión agregada',
  'tesoreria.retencion.version.modificar': 'Versión corregida',
  'tesoreria.retencion.version.cerrar': 'Versión cerrada por una nueva',
  'tesoreria.retencion.version.borrar': 'Versión borrada',
};

export const CAMPOS_HISTORIAL: Record<string, string> = {
  nombre: 'Nombre',
  organismo: 'Organismo',
  activa: 'Activa',
  desde: 'Desde',
  hasta: 'Hasta',
  alicuota: 'Alícuota',
  minimo_mensual: 'Mínimo mensual',
  base: 'Base',
  norma: 'Norma',
  observaciones: 'Observaciones',
};
