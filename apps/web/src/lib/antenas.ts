/** Tipos y textos de Antenas. */

export interface AccesoAntenasApi {
  ve: boolean;
  empresa: string;
  es_empresa: boolean;
  configura: boolean;
  elige_oficinas: boolean;
  carga: boolean;
  carga_existentes: boolean;
  inspecciona: boolean;
  emite: boolean;
  planes: boolean;
  deuda: boolean;
  habilita: boolean;
  anula: boolean;
  falta_oficina: boolean;
}

export interface PanelAntenasApi {
  acceso: AccesoAntenasApi;
  cantidades: Record<VerAntenas, number>;
  deuda_vencida: string;
  cobrado: string;
  planes_atrasados: number;
}

export interface TitularApi {
  id: string;
  cuit: string;
  nombre: string;
  domicilio: string;
  correo: string;
  telefono: string;
  contacto: string;
}

export interface FilaTitularApi extends TitularApi {
  antenas: number;
  vencida: string;
}

export interface AntenaApi {
  id: string;
  numero: number;
  titular_id: string;
  estado: 'en_tramite' | 'habilitada' | 'baja';
  tipo: string;
  tipo_etiqueta: string;
  lugar: string;
  lugar_etiqueta: string;
  altura: string | null;
  equipos: number | null;
  domicilio: string;
  nomenclatura: string;
  latitud: string | null;
  longitud: string | null;
  codigo_empresa: string;
  presupuesto: string | null;
  observaciones: string;
  existente: boolean;
  habilitada_el: string | null;
  baja_el: string | null;
  motivo_baja: string;
  actualizado_en: string;
  actualizado_por: string;
}

export interface ListaAntenasApi {
  filas: {
    antena: AntenaApi;
    titular: string;
    falta: string[];
    vencida: string;
    ultima_inspeccion: string | null;
    conforme: boolean | null;
    inspeccionada: boolean;
  }[];
  total: number;
  por_pagina: number;
  puntos: { id: string; numero: number; codigo: string; titular: string; domicilio: string; lat: number; lng: number }[];
}

export interface BoletaBreveApi {
  id: string;
  numero: string;
  fecha: string;
  vence_el: string;
  importe: string;
  estado: 'pendiente' | 'cobrada' | 'vencida' | 'anulada';
  recibo: string | null;
  cobrada_el: string | null;
}

export type EstadoCargo = 'anulado' | 'pagado' | 'en_plan' | 'vencido' | 'pendiente';

export interface CargoApi {
  id: string;
  antena_id: string;
  antena: number;
  tipo: 'habilitacion' | 'obra' | 'anual' | 'anterior' | 'saldo_plan';
  anio: number;
  detalle: string;
  importe: string;
  interes: string;
  total: string;
  vence_el: string | null;
  estado: EstadoCargo;
  plan_id: string | null;
  plan: string | null;
  boleta: BoletaBreveApi | null;
  motivo_anulacion: string;
  pasos: { detalle: string; importe: string | null; articulo: string }[];
}

export type SituacionPlan = 'al_dia' | 'atrasado' | 'pagado' | 'baja';

export interface PlanBreveApi {
  id: string;
  numero: string;
  fecha: string;
  modalidad: 'contado' | 'normal';
  situacion: SituacionPlan;
  cuotas: number;
  pagadas: number;
  total: string;
}

export interface FichaTitularApi {
  titular: TitularApi;
  acceso: AccesoAntenasApi;
  antenas: AntenaApi[];
  cargos: CargoApi[];
  planes: PlanBreveApi[];
  boletas: BoletaBreveApi[];
  vencida: string;
  solo_vencidas: boolean;
  cuotas_maximas: number;
  dias_primera_cuota: number;
}

export interface ArchivoAntenaApi {
  id: string;
  nombre: string;
  tipo: string;
  subido_en: string;
  subido_por: string;
}

export interface InspeccionApi {
  id: string;
  fecha: string;
  inspector: string;
  conforme: boolean;
  subsanar_hasta: string | null;
  controles: { texto: string; cumple: boolean }[];
  observaciones: string;
  archivos: ArchivoAntenaApi[];
}

export interface RenglonApi {
  id: string;
  texto: string;
  activo: boolean;
  obligatorio: boolean;
}

export interface FichaAntenaApi {
  antena: AntenaApi;
  titular: TitularApi;
  acceso: AccesoAntenasApi;
  falta: string[];
  papeles: { id: string; nombre: string; obligatorio: boolean; archivo: ArchivoAntenaApi | null }[];
  inspecciones: InspeccionApi[];
  controles: RenglonApi[];
  cargos: CargoApi[];
  faltan_para_habilitar: string[];
  aviso_anual: string;
  anual_cargada: boolean;
  habilitacion_liquidada: boolean;
  dias_subsanar: number;
  archivo_max_mb: number;
}

export interface AnualApi {
  anio: number;
  vence_el: string;
  total: string;
  ya_liquidadas: number;
  renglones: { id: string; antena: number; titular: string; domicilio: string; importe: string | null; problema: string }[];
}

export interface CuotaCalculadaApi {
  numero: number;
  vence_el: string;
  capital: string;
  interes: string;
  importe: string;
}

export interface PropuestaApi {
  capital: string;
  interes_mora: string;
  quita: string;
  tasa: string;
  total: string;
  cuotas: CuotaCalculadaApi[];
  boletas: string[];
}

export interface PlanApi {
  plan: PlanBreveApi;
  titular: TitularApi;
  capital: string;
  interes_mora: string;
  quita: string;
  tasa: string;
  sistema_interes: string;
  motivo_baja: string;
  baja_el: string | null;
  creado_por: string;
  deuda: string[];
  cuotas: (CuotaCalculadaApi & { id: string; pagada: boolean; vencida: boolean; boleta: BoletaBreveApi | null })[];
  puede_emitir: boolean;
  puede_baja: boolean;
}

export interface BoletaApi extends BoletaBreveApi {
  titular: TitularApi;
  referencia: string;
  nomenclatura: string;
  normas: string;
  motivo_anulacion: string;
  creada_por: string;
  creada_en: string;
  codigo_barras: string;
  lineas: { nombre: string; importe: string; pasos: { detalle: string; importe: string | null; articulo: string }[] }[];
  puede_anular: boolean;
}

export interface FilaPlanillaApi {
  renglon: number;
  titular: string;
  codigo: string;
  domicilio: string;
  tipo: string;
  altura: string | null;
  problemas: string[];
}

export interface ImportacionApi {
  nuevas: FilaPlanillaApi[];
  repetidas: number;
  con_problemas: FilaPlanillaApi[];
  contribuyentes_nuevos: number;
}

export interface AjustesAntenasApi {
  oficina: string;
  oficinas_consulta: string[];
  empresa: string;
  empresa_carga: boolean;
  empresa_carga_existentes: boolean;
  empresa_inspecciona: boolean;
  empresa_emite: boolean;
  empresa_planes: boolean;
  empresa_deuda: boolean;
  empresa_habilita: boolean;
  empresa_anula: boolean;
  vence_mes: number;
  vence_dia: number;
  dias_boleta: number;
  dias_boleta_vencida: number;
  alta_paga_anual: boolean;
  altura_corte: string;
  torre_azotea: string;
  azotea_vivienda: string;
  cuotas_maximas: number;
  dias_primera_cuota: number;
  sistema_interes: 'sobre_saldo' | 'directo';
  plan_solo_vencidas: boolean;
  exige_inspeccion: boolean;
  dias_subsanar: number;
}

export interface ConfiguracionAntenasApi {
  ajustes: AjustesAntenasApi;
  documentos: RenglonApi[];
  controles: RenglonApi[];
  oficinas: { codigo: string; nombre: string }[];
  importes: { valor: string; etiqueta: string }[];
  elige_oficinas: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export const VER = [
  { valor: 'activas', etiqueta: 'Todas las activas' },
  { valor: 'faltan', etiqueta: 'Con datos por completar' },
  { valor: 'sin_inspeccion', etiqueta: 'Sin inspección este año' },
  { valor: 'observadas', etiqueta: 'Con observaciones' },
  { valor: 'con_deuda', etiqueta: 'Con deuda vencida' },
  { valor: 'en_tramite', etiqueta: 'En trámite' },
  { valor: 'baja', etiqueta: 'Dadas de baja' },
] as const;
export type VerAntenas = (typeof VER)[number]['valor'];

export const verElegido = (pedido: unknown): VerAntenas => VER.find((v) => v.valor === pedido)?.valor ?? 'activas';

export const TIPOS = [
  { valor: 'torre', etiqueta: 'Torre' },
  { valor: 'monoposte', etiqueta: 'Monoposte' },
  { valor: 'mastil', etiqueta: 'Mástil' },
  { valor: 'vinculo', etiqueta: 'Vínculo o celda de pedestales' },
  { valor: 'micro', etiqueta: 'Microtransceptores (WICAP o similares)' },
];
export const LUGARES = [
  { valor: 'terreno', etiqueta: 'Sobre terreno' },
  { valor: 'azotea', etiqueta: 'En azotea (no vivienda)' },
  { valor: 'azotea_vivienda', etiqueta: 'En azotea de una vivienda' },
];

const GRIS = 'border-borde bg-fondo text-suave';
const VERDE = 'border-green-300 bg-green-50 text-green-900';
const AMARILLO = 'border-amber-300 bg-amber-50 text-amber-900';
const ROJO = 'border-red-300 bg-red-50 text-red-900';

export interface Marca {
  etiqueta: string;
  clase: string;
}

/** «Ya instalada»: venía de antes de 1908, no consta que la haya habilitado este sistema. */
export function marcaAntena(a: Pick<AntenaApi, 'estado' | 'existente'>): Marca {
  if (a.estado === 'baja') return { etiqueta: 'Dada de baja', clase: GRIS };
  if (a.estado === 'en_tramite') return { etiqueta: 'En trámite', clase: AMARILLO };
  return { etiqueta: a.existente ? 'Ya instalada' : 'Habilitada', clase: VERDE };
}

export const MARCA_CARGO: Record<EstadoCargo, Marca> = {
  pendiente: { etiqueta: 'A pagar', clase: AMARILLO },
  vencido: { etiqueta: 'Vencido', clase: ROJO },
  pagado: { etiqueta: 'Pagado', clase: VERDE },
  en_plan: { etiqueta: 'En un plan', clase: 'border-borde bg-marca-50 text-marca-700' },
  anulado: { etiqueta: 'Anulado', clase: GRIS },
};
export const MARCA_BOLETA: Record<BoletaBreveApi['estado'], Marca> = {
  pendiente: { etiqueta: 'A pagar', clase: AMARILLO },
  cobrada: { etiqueta: 'Pagada', clase: VERDE },
  vencida: { etiqueta: 'Vencida', clase: ROJO },
  anulada: { etiqueta: 'Anulada', clase: GRIS },
};
export const MARCA_PLAN: Record<SituacionPlan, Marca> = {
  al_dia: { etiqueta: 'Al día', clase: VERDE },
  atrasado: { etiqueta: 'Atrasado', clase: ROJO },
  pagado: { etiqueta: 'Pagado', clase: VERDE },
  baja: { etiqueta: 'Dado de baja', clase: GRIS },
};

/** `"32.00"` → `32`; `"4.50"` → `4,5`. */
export function medida(valor: string | null): string {
  return valor === null ? '' : valor.replace(/\.?0+$/, '').replace('.', ',');
}

/** «Torre de 45 m, sobre terreno», con lo que se sepa. */
export function descripcion(a: Pick<AntenaApi, 'tipo_etiqueta' | 'lugar_etiqueta' | 'altura' | 'equipos'>): string {
  const partes = [
    a.tipo_etiqueta || 'Tipo sin cargar',
    a.altura && `${medida(a.altura)} m`,
    a.equipos && `${a.equipos} equipos`,
    a.lugar_etiqueta,
  ];
  return partes.filter(Boolean).join(' · ');
}

const centavos = (t: string) => {
  const [entero = '0', dec = ''] = t.split('.');
  return BigInt(entero) * 100n + BigInt(`${dec}00`.slice(0, 2));
};

/** Suma importes de la API sin pasar por coma flotante. */
export function sumar(importes: string[]): string {
  const total = importes.reduce((a, t) => a + centavos(t), 0n);
  return `${total / 100n}.${String(total % 100n).padStart(2, '0')}`;
}

/** Un número escrito a mano, con coma o punto; '' si está vacío, null si no es un número. */
export function leerDecimal(texto: string): string | '' | null {
  const t = texto.trim().replace(',', '.');
  if (!t) return '';
  return /^-?\d+(\.\d+)?$/.test(t) ? t : null;
}

export const debe = (c: CargoApi) => c.estado === 'vencido' || c.estado === 'pendiente';
export const vaEnPlan = (c: CargoApi, soloVencidas: boolean) =>
  c.tipo !== 'habilitacion' && c.tipo !== 'obra' && (c.estado === 'vencido' || (!soloVencidas && c.estado === 'pendiente'));
