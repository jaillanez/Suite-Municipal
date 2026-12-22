/** Tipos de la API de autorización del gasto y funciones puras (se prueban sin servidor). */

export type PasoGasto = 'preventiva' | 'factibilidad' | 'intervencion' | 'dictamen' | 'decreto' | 'autorizado';

export interface AccesoGastoApi {
  participa: boolean;
  anio: number;
  oficina_contaduria: string;
  oficina_hacienda: string;
  oficina_auditoria: string;
  oficina_legal: string;
  oficina_intendencia: string;
  oficina_suministro: string;
  es_contaduria: boolean;
  es_auditoria: boolean;
  es_compras: boolean;
  configura: boolean;
}

export interface FormaApi {
  id: string;
  nombre: string;
  activa: boolean;
}

export interface NumeracionApi {
  anio: number;
  preventiva: number;
  intervencion: number;
  compromiso: number;
  orden_compra: number;
}

export interface SaldoApi {
  partida: string;
  partida_formateada: string;
  descripcion: string;
  credito_vigente: string;
  afectado_previo: string;
  preventivas: string;
  saldo: string;
}

export interface LineaPreventivaApi {
  partida: string;
  partida_formateada: string;
  descripcion: string;
  saldo_previo: string;
  importe: string;
}

export interface PreventivaApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  forma_contratacion: string;
  importe: string;
  creada_por: string;
  factibilidad_por: string | null;
  factibilidad_en: string | null;
  anulada: boolean;
  motivo_anulacion: string;
  anulada_por: string | null;
  lineas: LineaPreventivaApi[];
}

export interface IntervencionApi {
  numero: number;
  anio: number;
  fecha: string;
  resultado: 'favorable' | 'favorable_salvedades' | 'observada';
  resultado_etiqueta: string;
  observaciones: string;
  creada_por: string;
}

export interface DictamenApi {
  fecha: string;
  conforme: boolean;
  texto: string;
  creado_por: string;
}

export interface DecretoApi {
  numero: number;
  anio: number;
  fecha: string;
  texto: string;
  creado_por: string;
}

export type EtapaGasto = 'orden_compra' | 'recepcion' | 'facturas' | 'compromiso' | 'comprometido' | 'sin_entregas';

export interface RemitoApi {
  id: string;
  numero: string;
  fecha: string;
  observaciones: string;
  creado_por: string;
  anulado: boolean;
  motivo_anulacion: string;
  anulado_por: string | null;
  proveedor_nombre: string;
}

export interface FacturaApi {
  id: string;
  comprobante: string;
  tipo: 'A' | 'B' | 'C';
  punto_venta: number;
  numero: number;
  fecha: string;
  importe: string;
  cae: string;
  creada_por: string;
  anulada: boolean;
  motivo_anulacion: string;
  anulada_por: string | null;
  proveedor_nombre: string;
}

export interface EntregaApi extends RemitoApi {
  vencimiento_id: string | null;
  factura_id: string | null;
  lineas: { linea_id: string; cantidad: string; rechazada: string; motivo_rechazo: string }[];
}

export interface RenglonOrdenApi {
  id: string;
  orden: number;
  descripcion: string;
  unidad: string;
  cantidad: string;
  precio_unitario: string;
  importe: string;
  recibida: string;
  rechazada: string;
  pendiente: string;
  facturada: string;
  importe_facturado: string;
}

export interface OrdenCompraApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  importe: string;
  modalidad: 'entrega' | 'mensual';
  modalidad_etiqueta: string;
  estado: 'pendiente' | 'parcial' | 'completa' | 'cerrada';
  estado_etiqueta: string;
  plazo_entrega: string;
  /** Fecha límite; null = no se fijó. */
  entregar_antes: string | null;
  lugar_entrega: string;
  forma_pago: string;
  observaciones: string;
  motivo_cierre: string;
  cerrada_por: string | null;
  creada_por: string;
  renglones: RenglonOrdenApi[];
  vencimientos: { id: string; numero: number; fecha: string; remito_id: string | null }[];
  entregas: EntregaApi[];
  /** `compromiso`: «3300/2026», cuando Contaduría ya la comprometió. */
  facturas: (FacturaApi & { compromiso: string | null })[];
}

export interface FilaProveedorApi {
  proveedor_id: string;
  nombre: string;
  total: string;
  plazo_entrega: string;
  lugar_entrega: string;
  forma_pago: string;
  orden: OrdenCompraApi | null;
}

export interface CompromisoApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  importe: string;
  creado_por: string;
  lineas: { proveedor_nombre: string; importe: string }[];
}

export interface EjecucionApi {
  etapa: EtapaGasto | null;
  etapa_etiqueta: string | null;
  proveedores: FilaProveedorApi[];
  ordenes_anuladas: {
    id: string;
    numero: number;
    anio: number;
    proveedor_nombre: string;
    motivo_anulacion: string;
    anulada_por: string | null;
  }[];
  remitos_anulados: RemitoApi[];
  facturas_anuladas: FacturaApi[];
  compromisos: CompromisoApi[];
  a_comprometer: string;
  acciones: {
    orden_compra: boolean;
    anular_orden_compra: boolean;
    cerrar_orden_compra: boolean;
    remito: boolean;
    anular_remito: boolean;
    factura: boolean;
    anular_factura: boolean;
    compromiso: boolean;
  };
}

export interface EstadoGastoApi {
  pedido_id: string;
  pedido: string;
  expediente_id: string;
  expediente: string;
  asunto: string;
  oficina_solicitante: string;
  adjudicado: boolean;
  total_adjudicado: string;
  proveedores: { nombre: string; total: string }[];
  paso: PasoGasto;
  paso_etiqueta: string;
  preventiva: PreventivaApi | null;
  anuladas: PreventivaApi[];
  intervenciones: IntervencionApi[];
  dictamenes: DictamenApi[];
  decreto: DecretoApi | null;
  acciones: {
    preventiva: boolean;
    anular: boolean;
    factibilidad: boolean;
    intervencion: boolean;
    dictamen: boolean;
    decreto: boolean;
  };
  ejecucion: EjecucionApi;
}

export interface FilaPreventivaApi {
  pedido_id: string;
  numero: number;
  anio: number;
  fecha: string;
  expediente: string;
  asunto: string;
  importe: string;
  anulada: boolean;
  paso: PasoGasto;
  paso_etiqueta: string;
  etapa: EtapaGasto | null;
}

/** Los cinco pasos, en orden, con la oficina que los hace (para la línea de tiempo). */
export const PASOS: {
  paso: Exclude<PasoGasto, 'autorizado'>;
  titulo: string;
  oficina: keyof AccesoGastoApi;
}[] = [
  {
    paso: 'preventiva',
    titulo: 'Imputación preventiva',
    oficina: 'oficina_contaduria',
  },
  {
    paso: 'factibilidad',
    titulo: 'Factibilidad financiera',
    oficina: 'oficina_hacienda',
  },
  {
    paso: 'intervencion',
    titulo: 'Intervención preventiva',
    oficina: 'oficina_auditoria',
  },
  { paso: 'dictamen', titulo: 'Dictamen', oficina: 'oficina_legal' },
  { paso: 'decreto', titulo: 'Decreto', oficina: 'oficina_intendencia' },
];

const ORDEN: PasoGasto[] = ['preventiva', 'factibilidad', 'intervencion', 'dictamen', 'decreto', 'autorizado'];

/** Estado de cada paso respecto del paso actual. */
export function estadoPaso(paso: PasoGasto, actual: PasoGasto): 'hecho' | 'actual' | 'pendiente' {
  const a = ORDEN.indexOf(actual);
  const p = ORDEN.indexOf(paso);
  if (p < a) return 'hecho';
  return p === a ? 'actual' : 'pendiente';
}

/** Suma de importes escritos en formato argentino («1.234,56»), en centavos, sin coma flotante.
 *  Devuelve null si alguno no se entiende. */
export function centavos(valor: string): number | null {
  let limpio = valor.trim().replace(/\s|\$/g, '');
  if (!limpio) return null;
  if (limpio.includes(',')) limpio = limpio.replace(/\./g, '').replace(',', '.');
  else if (/^\d{1,3}(\.\d{3})+$/.test(limpio)) limpio = limpio.replace(/\./g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const [entero = '0', dec = ''] = limpio.split('.');
  return Number(entero) * 100 + Number(`${dec}00`.slice(0, 2));
}

/** `"1123303.74"` → `"1123303,74"`, para precargar un campo de importe. */
export function importeParaCampo(valor: string): string {
  return valor.replace('.', ',');
}

export const RESULTADOS: {
  valor: IntervencionApi['resultado'];
  etiqueta: string;
}[] = [
  { valor: 'favorable', etiqueta: 'Favorable' },
  { valor: 'favorable_salvedades', etiqueta: 'Favorable, con salvedades' },
  { valor: 'observada', etiqueta: 'Observada (no favorable)' },
];

/** Qué oficina hace cada paso (configuración). */
export const PASOS_OFICINA: {
  campo:
    | 'oficina_contaduria'
    | 'oficina_hacienda'
    | 'oficina_auditoria'
    | 'oficina_legal'
    | 'oficina_intendencia'
    | 'oficina_suministro';
  etiqueta: string;
}[] = [
  {
    campo: 'oficina_contaduria',
    etiqueta: 'Imputación preventiva (Contaduría)',
  },
  {
    campo: 'oficina_hacienda',
    etiqueta: 'Factibilidad financiera (Secretaría de Hacienda)',
  },
  {
    campo: 'oficina_auditoria',
    etiqueta: 'Intervención preventiva (Auditoría)',
  },
  { campo: 'oficina_legal', etiqueta: 'Dictamen (Asesoría Letrada)' },
  { campo: 'oficina_intendencia', etiqueta: 'Decreto (Intendencia)' },
  { campo: 'oficina_suministro', etiqueta: 'Remito conformado (Suministro)' },
];

/** Después del decreto: qué oficina hace cada paso (Compras sale de la configuración de compras). */
export const PASOS_EJECUCION: { etapa: Exclude<EtapaGasto, 'comprometido' | 'sin_entregas'>; titulo: string }[] = [
  { etapa: 'orden_compra', titulo: 'Orden de compra' },
  { etapa: 'recepcion', titulo: 'Entregas (remitos)' },
  { etapa: 'facturas', titulo: 'Facturas' },
  { etapa: 'compromiso', titulo: 'Compromiso de gastos' },
];

const ORDEN_EJECUCION: EtapaGasto[] = [
  'orden_compra',
  'recepcion',
  'facturas',
  'compromiso',
  'comprometido',
  'sin_entregas',
];

export function estadoEtapa(etapa: EtapaGasto, actual: EtapaGasto): 'hecho' | 'actual' | 'pendiente' {
  const a = ORDEN_EJECUCION.indexOf(actual);
  const p = ORDEN_EJECUCION.indexOf(etapa);
  if (p < a) return 'hecho';
  return p === a ? 'actual' : 'pendiente';
}

/** Suma cantidades de la API (hasta 3 decimales) sin coma flotante: `["20.000", "0.500"]` → `"20.500"`. */
export function sumarCantidades(valores: string[]): string {
  const total = valores.reduce((acc, v) => {
    const [entero = '0', dec = ''] = v.split('.');
    return acc + BigInt(entero) * 1000n + BigInt(`${dec}000`.slice(0, 3));
  }, 0n);
  return `${total / 1000n}.${String(total % 1000n).padStart(3, '0')}`;
}

/** `"20.500"` → `"20,5"`: sin puntos de miles, para precargar un campo de cantidad o de precio. */
export function numeroParaCampo(valor: string): string {
  const [entero = '0', dec = ''] = valor.split('.');
  const decimales = dec.replace(/0+$/, '');
  return decimales ? `${entero},${decimales}` : entero;
}

/** Los renglones de unas entregas juntas: cuánto se recibió bien de cada uno. */
export function recibidoEn(entregas: EntregaApi[], linea: string): string {
  return sumarCantidades(entregas.flatMap((e) => e.lineas.filter((l) => l.linea_id === linea).map((l) => l.cantidad)));
}

export const TIPOS_FACTURA = ['A', 'B', 'C'] as const;
