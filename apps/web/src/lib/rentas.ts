import { numeroParaCampo } from './gasto';
import { pesos } from './presupuesto';

/** Rentas: valores de la Ordenanza Tributaria Anual (OTA) y calculadora. Los importes viajan como texto. */

export interface AccesoRentasApi {
  ve: boolean;
  opera: boolean;
  configura: boolean;
  /** Rubros de aranceles que puede liquidar. */
  rubros: string[];
  hoy: string;
}

export interface ConfigRentasApi {
  oficina_rentas: string;
  oficinas_consulta: string[];
  redondeo: 'al_final' | 'antes';
  orden_baldio: 'tope_primero' | 'mitad_primero';
  /** Días para pagar una liquidación de aranceles. */
  dias_vencimiento: number;
  /** Rubro → oficinas que lo liquidan, además de Rentas. */
  rubros: Record<string, string[]>;
  nombres_rubros: Record<string, string>;
  oficinas: Record<string, string>;
  actualizado_en: string;
  actualizado_por: string;
}

export interface NormaApi {
  id: string;
  nombre: string;
  numero: string;
  fecha_sancion: string | null;
  vigente_desde: string;
  confirmada: boolean;
  cantidad: number;
  actualizado_en: string;
  actualizado_por: string;
}

export interface MultiplicadorApi {
  nombre: string;
  modo: 'entera' | 'fraccion' | 'exacta' | 'pesos';
}

export interface ValorApi {
  codigo: string;
  grupo: string;
  nombre: string;
  tipo: 'utm' | 'porcentaje' | 'pesos' | 'cantidad';
  multiplicadores: MultiplicadorApi[];
  nota: string;
  es_arancel: boolean;
  valor: string | null;
  articulo: string;
  norma: string;
  norma_id: string | null;
}

export interface VigentesApi {
  fecha: string;
  grupos: Record<string, string>;
  valores: ValorApi[];
}

export interface NormaValoresApi {
  norma: NormaApi;
  grupos: Record<string, string>;
  valores: ValorApi[];
}

export interface RegimenApi {
  codigo: string;
  nombre: string;
  lleva_zona: boolean;
}

export interface CalculoApi {
  titulo: string;
  total: string;
  pasos: { detalle: string; importe: string | null; articulo: string }[];
  avisos: string[];
  normas: string[];
  sin_confirmar: string[];
}

export type EstadoLiquidacion = 'pendiente' | 'cobrada' | 'vencida' | 'anulada';

/** Sobre qué es el arancel. */
export type ObjetoLiquidacion = 'inmueble' | 'comercio' | 'ninguno';

export const ETIQUETA_OBJETO: Record<ObjetoLiquidacion, string> = {
  inmueble: 'Nomenclatura catastral',
  comercio: 'N.º de comercio',
  ninguno: '',
};

export interface LiquidacionApi {
  id: string;
  numero: string;
  fecha: string;
  vence_el: string;
  contribuyente: string;
  documento: string;
  objeto: ObjetoLiquidacion;
  objeto_numero: string;
  referencia: string;
  importe: string;
  estado: EstadoLiquidacion;
  recibo: string | null;
  creada_por: string;
}

export interface ListaLiquidacionesApi {
  total: number;
  por_pagina: number;
  filas: LiquidacionApi[];
}

/** Lo pagado en la caja de 1908 y las liquidaciones que todavía se pueden pagar. */
export interface HistorialApi {
  /** El último nombre con que se cargó ese documento; vacío si no figura. */
  nombre: string;
  pagos: {
    fecha: string;
    recibo: string;
    importe: string;
    lineas: { concepto: string; detalle: string; importe: string }[];
  }[];
  hay_mas_pagos: boolean;
  pendientes: LiquidacionApi[];
  /** La oficina ve nada más que los aranceles que liquida. */
  solo_propios: boolean;
}

export interface DetalleLiquidacionApi extends LiquidacionApi {
  /** Propio de 1908: lo lee solo nuestra caja. */
  codigo_barras: string;
  normas: string;
  motivo_anulacion: string;
  anulada_por: string | null;
  creada_en: string;
  puede_anular: boolean;
  lineas: { rubro: string; nombre: string; importe: string; pasos: CalculoApi['pasos'] }[];
}

export const ETIQUETA_ESTADO: Record<EstadoLiquidacion, string> = {
  pendiente: 'Pendiente de pago',
  cobrada: 'Cobrada',
  vencida: 'Vencida',
  anulada: 'Anulada',
};

export const CLASE_ESTADO: Record<EstadoLiquidacion, string> = {
  pendiente: 'border-amber-300 bg-amber-50 text-amber-900',
  cobrada: 'border-green-300 bg-green-50 text-green-900',
  vencida: 'border-error/40 bg-white text-error',
  anulada: 'border-borde bg-fondo text-suave',
};

/** Suma de importes de la API (`"1900.00"`), en centavos para no perder precisión. */
export function sumar(importes: string[]): string {
  const centavos = importes.reduce((acc, i) => acc + Math.round(Number(i) * 100), 0);
  return (centavos / 100).toFixed(2);
}

export type EstadoCalculo = { ok: true; calculo: CalculoApi } | { ok: false; mensaje: string };

/** `"1550.00"` → `1.550`; `"82.50"` → `82,5`. */
export function numeroVisible(valor: string): string {
  const [entero = '0', dec] = numeroParaCampo(valor).split(',');
  const miles = entero.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  return dec ? `${miles},${dec}` : miles;
}

/** El valor con su unidad: `110 UTM`, `25 %`, `$ 95,00`. */
export function valorVisible(tipo: ValorApi['tipo'], valor: string): string {
  if (tipo === 'pesos') return pesos(valor);
  const n = numeroVisible(valor);
  return tipo === 'utm' ? `${n} UTM` : tipo === 'porcentaje' ? `${n} %` : n;
}

/** Los valores agrupados y en el orden de los capítulos; sin los grupos vacíos. */
export function porGrupo(grupos: Record<string, string>, valores: ValorApi[]): { titulo: string; valores: ValorApi[] }[] {
  return Object.entries(grupos)
    .map(([grupo, titulo]) => ({ titulo, valores: valores.filter((v) => v.grupo === grupo) }))
    .filter((g) => g.valores.length > 0);
}

/** La fecha con la que abre la calculadora: hoy o, si todavía no rige nada, el primer día con valores. */
export function fechaInicial(normas: NormaApi[], hoy: string): string {
  const desde = normas.map((n) => n.vigente_desde).sort();
  return !desde[0] || desde[0] <= hoy ? hoy : desde[0];
}

export const ETIQUETA_MODO: Record<MultiplicadorApi['modo'], string> = {
  entera: 'número entero',
  fraccion: 'la fracción cuenta como uno más',
  exacta: 'puede llevar decimales',
  pesos: 'importe en pesos',
};
