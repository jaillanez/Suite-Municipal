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
  {
    valor: 'total',
    etiqueta: 'Total de la factura',
    ayuda: 'Lo que manda pagar la orden.',
  },
  {
    valor: 'sin_iva',
    etiqueta: 'Importe sin IVA',
    ayuda: 'Al pagar, Tesorería escribe el importe sin IVA de la factura.',
  },
  {
    valor: 'iva',
    etiqueta: 'Solo el IVA',
    ayuda: 'Total de la factura menos el importe sin IVA.',
  },
];

export type ModoRetencion = 'alicuota' | 'escala' | 'no_retiene';

export const MODOS: {
  valor: ModoRetencion;
  etiqueta: string;
  ayuda: string;
}[] = [
  {
    valor: 'alicuota',
    etiqueta: 'Alícuota',
    ayuda: 'Un porcentaje sobre lo sujeto a retención.',
  },
  {
    valor: 'escala',
    etiqueta: 'Escala por tramos',
    ayuda: 'Un importe fijo más un porcentaje sobre lo que excede el inicio de cada tramo.',
  },
  {
    valor: 'no_retiene',
    etiqueta: 'No se retiene',
    ayuda: 'Por ejemplo, exentos, si la norma lo dice.',
  },
];

export interface TramoApi {
  desde: string;
  hasta: string | null;
  fijo: string;
  porcentaje: string;
}

/** Cómo se calcula, en una versión, para un concepto y una condición del proveedor. */
export interface ReglaRetencionApi {
  id: string;
  concepto_id: string;
  condicion_id: string;
  modo: ModoRetencion;
  modo_etiqueta: string;
  base: BaseCalculo;
  base_etiqueta: string;
  alicuota: string | null;
  tramos: TramoApi[];
  /** Monto no sujeto mensual. */
  minimo_no_sujeto: string;
  /** Si la retención calculada no lo alcanza, no se retiene. */
  minimo_retencion: string;
  /** Retención máxima por pago. */
  tope: string | null;
  /** true: sobre lo pagado en el mes (Ganancias); false: pago por pago (Ingresos Brutos San Juan). */
  acumula: boolean;
  /** Por pago: si la base del pago no la alcanza, no se retiene. */
  base_minima: string;
  /** Si lo pagado en el mes no lo supera, no se retiene. */
  umbral_mensual: string;
}

/** Una retención en un período (versión por vigencia), con sus reglas. */
export interface VersionRetencionApi {
  id: string;
  desde: string;
  hasta: string | null;
  norma: string;
  observaciones: string;
  creada_por: string;
  creada_en: string;
  actualizada_por: string;
  actualizada_en: string;
  /** Retenciones practicadas con esta versión: si hay, no cambian sus reglas ni su inicio. */
  usos: number;
  primer_pago: string | null;
  ultimo_pago: string | null;
  reglas: ReglaRetencionApi[];
}

/** Concepto (con código, en Ganancias) o condición del proveedor. */
export interface ItemRetencionApi {
  id: string;
  codigo: string;
  nombre: string;
  activo: boolean;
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
  conceptos: ItemRetencionApi[];
  condiciones: ItemRetencionApi[];
}

export interface ExclusionApi {
  id: string;
  tipo_id: string;
  numero: string;
  porcentaje: string;
  desde: string;
  hasta: string | null;
  observaciones: string;
  vigente: boolean;
  creada_por: string;
}

/** Un proveedor con su ficha de retenciones (condición y concepto habitual) y certificados. */
export interface ProveedorRetencionesApi {
  id: string;
  razon_social: string;
  cuit: string;
  condicion_iva: string;
  ingresos_brutos: string;
  fichas: {
    tipo_id: string;
    condicion_id: string;
    concepto_id: string | null;
  }[];
  exclusiones: ExclusionApi[];
}

/** `"78", "Enajenación de bienes muebles"` → `"78 · Enajenación de bienes muebles"`. */
export function nombreConcepto(c: { codigo: string; nombre: string }): string {
  return c.codigo ? `${c.codigo} · ${c.nombre}` : c.nombre;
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
  concepto_nombre: string;
  condicion_nombre: string;
  /** Null si se calculó por escala. */
  alicuota: string | null;
  exclusion: string;
  /** La cuenta, en palabras. */
  detalle: string;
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
  /** Los que tienen regla en la versión vigente. */
  conceptos: ItemRetencionApi[];
  condiciones: ItemRetencionApi[];
  /** El elegido, el de la ficha del proveedor o el único. */
  concepto_id: string | null;
  condicion_id: string | null;
  /** Qué falta para calcularla; vacío si se calculó. */
  falta: string;
  modo: ModoRetencion | null;
  modo_etiqueta: string | null;
  alicuota: string | null;
  minimo_no_sujeto: string | null;
  minimo_retencion: string | null;
  tope: string | null;
  base_calculo: BaseCalculo | null;
  base_calculo_etiqueta: string | null;
  base: string | null;
  acumulado_previo: string | null;
  retenido_previo: string | null;
  exclusion: string | null;
  exclusion_numero: string | null;
  detalle: string;
  importe: string;
}

/** Retenciones de un pago a una fecha, con la versión vigente de cada una. */
export interface CalculoRetencionesApi {
  fecha: string;
  sugeridas: SugeridaApi[];
  /** Retenciones activas sin versión vigente (o sin reglas) a esa fecha: no se retienen. */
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
  /** El compromiso que se está mostrando y todos los de la compra (uno por cada tanda de facturas). */
  compromiso_id: string | null;
  compromisos: {
    id: string;
    numero: number;
    anio: number;
    importe: string;
    etapa: EtapaPago;
    etapa_etiqueta: string;
  }[];
  etapa: EtapaPago | null;
  etapa_etiqueta: string | null;
  hoy: string;
  lineas_compromiso: {
    factura_id: string;
    proveedor_nombre: string;
    importe: string;
  }[];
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
  lineas: {
    proveedor_nombre: string;
    cuit: string;
    factura: string;
    medio_etiqueta: string;
    importe: string;
  }[];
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
  concepto_nombre: string;
  condicion_nombre: string;
  base: string;
  alicuota: string | null;
  importe: string;
}

export interface CertificadoApi extends FilaRetencionApi {
  factura: string;
  cuit_agente: string;
  inscripcion_agente: string;
  /** Monto no sujeto mensual. */
  minimo_mensual: string;
  minimo_retencion: string;
  tope: string | null;
  exclusion: string;
  modo_etiqueta: string;
  detalle: string;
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
export const PASOS_PAGO: {
  etapa: Exclude<EtapaPago, 'pagada' | 'recibos'>;
  titulo: string;
}[] = [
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
  'tesoreria.retencion.regla': 'Regla cargada o cambiada',
  'tesoreria.retencion.regla.borrar': 'Regla borrada',
  'tesoreria.retencion.condicion': 'Condición del proveedor',
  'tesoreria.retencion.concepto': 'Concepto',
  'tesoreria.retencion.ficha': 'Ficha de un proveedor',
  'tesoreria.retencion.exclusion': 'Certificado de exclusión agregado',
  'tesoreria.retencion.exclusion.borrar': 'Certificado de exclusión borrado',
};

export const CAMPOS_HISTORIAL: Record<string, string> = {
  nombre: 'Nombre',
  organismo: 'Organismo',
  activa: 'Activa',
  desde: 'Desde',
  hasta: 'Hasta',
  alicuota: 'Alícuota',
  minimo_mensual: 'Mínimo mensual',
  minimo_no_sujeto: 'Monto no sujeto mensual',
  minimo_retencion: 'Mínimo de retención',
  tope: 'Tope por pago',
  acumula: 'Acumula el mes',
  base_minima: 'Base mínima por pago',
  umbral_mensual: 'Umbral mensual',
  modo: 'Cálculo',
  tramos: 'Tramos',
  codigo: 'Código',
  activo: 'Activo',
  numero: 'Número',
  porcentaje: 'Porcentaje',
  concepto_id: 'Concepto',
  condicion_id: 'Condición',
  reglas: 'Reglas',
  base: 'Base',
  norma: 'Norma',
  observaciones: 'Observaciones',
};
