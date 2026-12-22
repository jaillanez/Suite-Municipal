/** Tipos de la API de compras y funciones puras (se prueban sin servidor). */

import type { EtapaApi } from './asistente';

export type EstadoPedido = 'borrador' | 'confirmado' | 'adjudicado';

export type DatoPedido =
  | 'justificacion'
  | 'rubro'
  | 'valor_estimado'
  | 'fecha_necesaria'
  | 'lugar_entrega'
  | 'partida';

export const DATOS_PEDIDO: { valor: DatoPedido; etiqueta: string }[] = [
  { valor: 'justificacion', etiqueta: 'Para qué se necesita' },
  { valor: 'rubro', etiqueta: 'Rubro' },
  { valor: 'valor_estimado', etiqueta: 'Valor estimado' },
  { valor: 'fecha_necesaria', etiqueta: 'Para cuándo se necesita' },
  { valor: 'lugar_entrega', etiqueta: 'Lugar de entrega' },
  { valor: 'partida', etiqueta: 'Partida sugerida' },
];

export interface AccesoComprasApi {
  participa: boolean;
  oficina_compras: string;
  es_compras: boolean;
  configura: boolean;
  max_presupuestos: number;
  /** Datos que hay que completar antes de confirmar un pedido. */
  datos_obligatorios: DatoPedido[];
  /** Compras puede mandar el pedido de precios por correo (lo prende un administrador). */
  invitar_por_correo: boolean;
  /** Días en los que se avisa si la oficina pidió lo mismo; null = no se avisa. */
  dias_repetidos: number | null;
  /** Se avisa si un precio supera en más de este porcentaje al último pagado; null = no se avisa. */
  aviso_suba_pct: number | null;
}

export interface ArticuloApi {
  id: string;
  codigo: string;
  descripcion: string;
  unidad: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface ProveedorBreveApi {
  id: string;
  razon_social: string;
  nombre_fantasia: string;
  cuit: string;
}

export interface ItemPedidoApi {
  id: string;
  orden: number;
  descripcion: string;
  cantidad: string;
  unidad: string;
  articulo: ArticuloApi | null;
  menor_precio: string | null;
  importe_menor: string | null;
  con_menor_precio: string[];
  adjudicado_a: string | null;
  importe_adjudicado: string | null;
  motivo_adjudicacion: string;
  /** Nadie lo cotizó y quedó afuera de la adjudicación. */
  desierto: boolean;
}

export interface PresupuestoApi {
  id: string;
  columna: number;
  proveedor_id: string;
  proveedor_nombre: string;
  fecha: string;
  valido_hasta: string | null;
  plazo_entrega: string;
  forma_pago: string;
  /** Nombre del presupuesto original, si se adjuntó. */
  archivo: string | null;
  /** Lo cargó el proveedor con su enlace: Compras no lo corrige. */
  del_proveedor: boolean;
  avisos: string[];
  cargado_por: string;
  precios: Record<string, string>;
  total_cotizado: string;
  total_adjudicado: string;
}

export interface PedidoApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  expediente_id: string;
  expediente: string;
  asunto: string;
  expediente_en: string;
  oficina_solicitante: string;
  oficina_destino: string;
  observaciones: string;
  justificacion: string;
  lugar_entrega: string;
  valor_estimado: string | null;
  fecha_necesaria: string | null;
  rubro_id: string | null;
  rubro: string | null;
  partida_codigo: string | null;
  necesidad_id: string | null;
  /** Datos obligatorios que faltan para confirmar (solo en preparación). */
  faltan: string[];
  estado: EstadoPedido;
  estado_etiqueta: string;
  creado_por: string;
  confirmado_por: string | null;
  confirmado_en: string | null;
  adjudicado_por: string | null;
  adjudicado_en: string | null;
  items: ItemPedidoApi[];
  presupuestos: PresupuestoApi[];
  /** Plazo para recibir presupuestos todavía abierto. */
  recepcion_hasta: string | null;
  total_menor_precio: string;
  total_adjudicado: string;
  acciones: { editar: boolean; confirmar: boolean; cotizar: boolean; adjudicar: boolean; reabrir: boolean };
}

export type RespuestaInvitado = 'esperando' | 'cotizo' | 'no_cotiza' | 'sin_respuesta';

export interface InvitadoApi {
  id: string;
  proveedor_id: string;
  proveedor_nombre: string;
  respuesta: RespuestaInvitado;
  respuesta_etiqueta: string;
  respondio_en: string | null;
  con_enlace: boolean;
  motivo: string;
  enlace_en: string | null;
  enviada_en: string | null;
}

export interface InvitableApi {
  id: string;
  razon_social: string;
  nombre_fantasia: string;
  del_rubro: boolean;
  avisos: string[];
}

export interface CotizacionApi {
  solicitud: { cierre_en: string; abierta: boolean; condiciones: string; creada_en: string; creada_por: string } | null;
  invitados: InvitadoApi[];
  invitables: InvitableApi[];
  puede: boolean;
  por_correo: boolean;
}

/** Lo que ve el proveedor con su enlace personal. */
export interface CotizacionPublicaApi {
  numero: string;
  proveedor: string;
  cierre_en: string;
  abierta: boolean;
  condiciones: string;
  lugar_entrega: string;
  fecha_necesaria: string | null;
  items: { id: string; orden: number; descripcion: string; cantidad: string; unidad: string }[];
  presentado_en: string | null;
  cargado_por_compras: boolean;
  no_cotiza: boolean;
  pliegos: { id: string; descripcion: string }[];
  archivo_max_mb: number;
}

const COLOR_RESPUESTA: Record<RespuestaInvitado, string> = {
  esperando: 'border-amber-300 bg-amber-50 text-amber-900',
  cotizo: 'border-green-300 bg-green-50 text-green-900',
  no_cotiza: 'border-borde bg-fondo text-suave',
  sin_respuesta: 'border-red-300 bg-red-50 text-red-900',
};

export function claseRespuesta(r: RespuestaInvitado): string {
  return `inline-block rounded-full border px-2 py-0.5 text-xs font-medium ${COLOR_RESPUESTA[r]}`;
}

/** Precios de un formulario: un campo `precio_<id del ítem>` por artículo; vacío = no cotizó. */
export function preciosDeFormulario(datos: FormData): Record<string, string> {
  const salida: Record<string, string> = {};
  for (const [clave, valor] of datos.entries()) {
    if (clave.startsWith('precio_') && typeof valor === 'string') salida[clave.slice(7)] = valor.trim();
  }
  return salida;
}

/** Condiciones y archivo de un presupuesto, como los espera la API. */
export async function condicionesDeFormulario(datos: FormData) {
  const texto = (c: string) => String(datos.get(c) ?? '').trim();
  const archivo = datos.get('archivo');
  return {
    valido_hasta: texto('valido_hasta') || null,
    plazo_entrega: texto('plazo_entrega'),
    forma_pago: texto('forma_pago'),
    archivo:
      archivo instanceof File && archivo.size > 0
        ? { nombre: archivo.name, contenido_base64: Buffer.from(await archivo.arrayBuffer()).toString('base64') }
        : null,
  };
}

export type GrupoCompra =
  | 'preparacion'
  | 'en_camino'
  | 'para_cotizar'
  | 'cotizando'
  | 'autorizacion'
  | 'orden_compra'
  | 'recepcion'
  | 'facturas'
  | 'pago'
  | 'terminada';

export interface FilaTableroApi {
  id: string;
  numero: number;
  anio: number;
  fecha: string;
  expediente_id: string;
  expediente: string;
  asunto: string;
  oficina_solicitante: string;
  expediente_en: string;
  en_pase_a: string | null;
  rubro: string | null;
  estado: EstadoPedido;
  estado_etiqueta: string;
  grupo: GrupoCompra;
  grupo_etiqueta: string;
  /** Qué falta y quién lo hace. */
  paso: string;
  paso_oficina: string | null;
  te_toca: boolean;
  /** Días que el expediente lleva en la oficina donde está (o esperando que lo reciban). */
  dias: number;
  demorado: boolean;
  fecha_necesaria: string | null;
  valor_estimado: string | null;
  adjudicado: string | null;
  pagado: string;
  proveedores: string[];
}

export interface TableroApi {
  grupos: { grupo: GrupoCompra; etiqueta: string; cantidad: number }[];
  te_toca: number;
  demorados: number;
  dias_parado: number | null;
  total: number;
  pagina: number;
  paginas: number;
  filas: FilaTableroApi[];
}

export interface RubroApi {
  id: string;
  nombre: string;
}

export interface NecesidadBreveApi {
  id: string;
  anio: number;
  sector: string;
  descripcion: string;
  costo_total: string;
  partida_codigo: string | null;
}

export interface SeguimientoApi {
  fila: FilaTableroApi;
  etapas: EtapaApi[];
  preventiva: string | null;
  facturado: string;
  ordenado: string | null;
  retenido: string;
  necesidad: NecesidadBreveApi | null;
  partida: {
    codigo: string;
    codigo_formateado: string;
    descripcion: string;
    credito_vigente: string | null;
    saldo: string | null;
  } | null;
}

/** Filtros del buscador, con el nombre que usan la dirección de la página y la API. */
export const FILTROS_TABLERO = [
  'q',
  'oficina',
  'rubro',
  'desde',
  'hasta',
  'importe_desde',
  'importe_hasta',
] as const;
export type FiltrosTablero = Partial<Record<(typeof FILTROS_TABLERO)[number], string>>;

/** `?ver=…&q=…` con lo que tenga valor; la página 1 no se escribe. */
export function consultaTablero(ver: string, filtros: FiltrosTablero, pagina = 1): string {
  const p = new URLSearchParams();
  if (ver) p.set('ver', ver);
  for (const f of FILTROS_TABLERO) {
    const v = filtros[f];
    if (v) p.set(f, v);
  }
  if (pagina > 1) p.set('pagina', String(pagina));
  const texto = p.toString();
  return texto ? `?${texto}` : '';
}

/** Cuánto hace que espera: «desde hoy», «1 día», «12 días». */
export function espera(dias: number): string {
  if (dias <= 0) return 'desde hoy';
  return dias === 1 ? '1 día' : `${dias} días`;
}

function miles(entero: string): string {
  return entero.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/** `"50.000"` → `50`; `"2.500"` → `2,5`; `"1500.000"` → `1.500`. Sin cuentas en coma flotante. */
export function cantidadLegible(valor: string): string {
  const [entero = '0', dec = ''] = valor.trim().split('.');
  const decimales = dec.replace(/0+$/, '');
  return decimales ? `${miles(entero)},${decimales}` : miles(entero);
}

/** Precio unitario con 2 a 4 decimales: `"1772.0000"` → `$ 1.772,00`; `"38532.2596"` → `$ 38.532,2596`. */
export function precioLegible(valor: string | null | undefined): string {
  if (!valor) return '';
  const [entero = '0', dec = ''] = valor.trim().split('.');
  const decimales = `${dec}00`.slice(0, Math.max(2, dec.replace(/0+$/, '').length));
  return `$ ${miles(entero)},${decimales}`;
}

/** `"1772.0000"` → `1772,00` (o con los decimales que tenga), para precargar un campo. */
export function precioParaCampo(valor: string | undefined): string {
  if (!valor) return '';
  return precioLegible(valor).replace('$ ', '').replace(/\./g, '');
}

/** Columna del presupuesto: «Pres. 1». */
export function columna(n: number): string {
  return `Pres. ${n}`;
}

/** Ítems adjudicados por presupuesto, en el orden de las columnas (el pie del cuadro). */
export function adjudicadosPorPresupuesto(pedido: PedidoApi): { presupuesto: PresupuestoApi; items: number }[] {
  return pedido.presupuestos
    .map((p) => ({ presupuesto: p, items: pedido.items.filter((i) => i.adjudicado_a === p.id).length }))
    .filter((x) => x.items > 0);
}

const COLOR_ESTADO: Record<EstadoPedido, string> = {
  borrador: 'bg-fondo text-suave',
  confirmado: 'bg-amber-50 text-amber-900',
  adjudicado: 'bg-green-50 text-exito',
};

export function claseEstadoPedido(estado: EstadoPedido): string {
  return `rounded px-2 py-0.5 text-xs font-medium ${COLOR_ESTADO[estado] ?? 'bg-fondo'}`;
}

// --- Tipos de contratación, pliego y garantías ---------------------------------------------------

/** Lo que exige un tipo de contratación desde una fecha. */
export interface ReglaTipoApi {
  vigente_desde: string;
  tope: string | null;
  /** Vale para cualquier importe: es el que se sugiere cuando se pasan todos los topes. */
  sin_tope: boolean;
  minimo_presupuestos: number | null;
  lleva_pliego: boolean;
  garantia_oferta: boolean;
  garantia_oferta_pct: string | null;
  garantia_cumplimiento: boolean;
  garantia_cumplimiento_pct: string | null;
  /** De dónde salen los valores. */
  norma: string;
  /** Si no se cumple algo no deja adjudicar; si es falso, pide un motivo. */
  impide_adjudicar: boolean;
}

export interface TipoCargadoApi {
  id: string;
  nombre: string;
  activa: boolean;
  /** Lo que rige hoy. */
  vigente: ReglaTipoApi | null;
  /** De la más nueva a la más vieja. */
  reglas: ReglaTipoApi[];
}

export interface TipoContratacionApi {
  id: string;
  nombre: string;
  regla: ReglaTipoApi | null;
}

export type ClaseGarantia = 'oferta' | 'cumplimiento';

export interface GarantiaApi {
  id: string;
  clase: ClaseGarantia;
  clase_etiqueta: string;
  proveedor_nombre: string;
  instrumento: string;
  importe: string;
  recibida_el: string;
  vence_el: string | null;
  devuelta_el: string | null;
}

export interface PliegoApi {
  id: string;
  descripcion: string;
  nombre: string;
  subido_en: string;
  subido_por: string;
}

export interface ContratacionApi {
  elegida:
    | (TipoContratacionApi & { motivo: string; motivo_adjudicacion: string; fecha: string; elegida_por: string })
    | null;
  /** Con el que se sugiere el tipo: adjudicado, estimado o suma de los menores precios. */
  importe: string | null;
  sugerido: TipoContratacionApi | null;
  /** Hay topes vigentes: el tipo hace falta para adjudicar. */
  control: boolean;
  opciones: TipoContratacionApi[];
  /** Lo que la compra todavía no cumple; para adjudicar igual se pide un motivo. */
  observaciones: string[];
  avisos: string[];
  repetidos: {
    id: string;
    numero: string;
    fecha: string;
    asunto: string;
    mismo_rubro: boolean;
    articulos: string[];
    importe: string | null;
  }[];
  dias_repetidos: number | null;
  total_repetidos: string | null;
  /** Juntos pasan el tope y este pedido solo, no. */
  pasan_juntos: boolean;
  pliegos: PliegoApi[];
  garantias: GarantiaApi[];
  /** Quiénes pueden dejar cada garantía. */
  proveedores: { clase: ClaseGarantia; proveedor_id: string; nombre: string }[];
  puede_elegir: boolean;
  puede_quitar_pliego: boolean;
  puede_garantias: boolean;
}

/** `"5.00"` → `5 %`; `"2.50"` → `2,5 %`. */
export function porcentajeLegible(valor: string): string {
  return `${cantidadLegible(valor)} %`;
}

/** Lo que pide un tipo, en frases cortas para mostrar en una lista. */
export function resumenRegla(r: ReglaTipoApi): string[] {
  const salida: string[] = [];
  if (r.tope) salida.push(`Hasta ${precioLegible(r.tope)}`);
  if (r.sin_tope) salida.push('Para cualquier importe');
  if (r.minimo_presupuestos !== null) {
    salida.push(r.minimo_presupuestos === 1 ? 'Al menos 1 presupuesto' : `Al menos ${r.minimo_presupuestos} presupuestos`);
  }
  if (r.lleva_pliego) salida.push('Lleva pliego');
  const garantia = (que: string, pct: string | null) => `Garantía de ${que}${pct ? ` del ${porcentajeLegible(pct)}` : ''}`;
  if (r.garantia_oferta) salida.push(garantia('oferta', r.garantia_oferta_pct));
  if (r.garantia_cumplimiento) salida.push(garantia('cumplimiento', r.garantia_cumplimiento_pct));
  if (r.impide_adjudicar) salida.push('Si falta algo, no deja adjudicar');
  if (r.norma) salida.push(r.norma);
  return salida;
}

// --- Informes ----------------------------------------------------------------------------------

export interface UltimoPrecioApi {
  item_id: string;
  precio: string;
  /** Del pago. */
  fecha: string;
  proveedor: string;
  pedido_id: string;
  pedido: string;
  cambios: { presupuesto_id: string; variacion_pct: string; alto: boolean }[];
}

export interface UltimosPreciosApi {
  aviso_suba_pct: number | null;
  precios: UltimoPrecioApi[];
}

export interface RenglonGastoApi {
  clave: string;
  nombre: string;
  compras: number;
  ordenado: string;
  facturado: string;
  pagado: string;
}

export interface InformeGastoApi {
  desde: string;
  hasta: string;
  total: RenglonGastoApi;
  por_proveedor: RenglonGastoApi[];
  por_rubro: RenglonGastoApi[];
  por_oficina: RenglonGastoApi[];
  por_mes: RenglonGastoApi[];
}

interface CasoApi {
  pedido_id: string;
  pedido: string;
  dias: number;
}

interface DemoraApi {
  cantidad: number;
  promedio: string;
  maximo: number;
}

export interface InformeDemorasApi {
  desde: string;
  hasta: string;
  compras: number;
  total: DemoraApi | null;
  pasos: {
    paso: string;
    etiqueta: string;
    oficina: string;
    demora: DemoraApi | null;
    peor: CasoApi | null;
    esperando: number;
    espera_mayor: CasoApi | null;
  }[];
}

export type Cumplimiento = 'a_tiempo' | 'tarde' | 'atrasada' | 'incompleta' | 'pendiente' | 'sin_fecha';

export interface FichaProveedorApi {
  id: string;
  razon_social: string;
  estado_etiqueta: string;
  adjudicado: string;
  entregas: { cumplimiento: Cumplimiento; etiqueta: string; cantidad: number }[];
  ganadas: {
    pedido_id: string;
    pedido: string;
    adjudicado_el: string;
    oficina: string;
    articulos: string[];
    importe: string;
    orden: string | null;
    limite: string | null;
    completa_el: string | null;
    /** null: todavía sin orden de compra, o servicio mensual. */
    cumplimiento: Cumplimiento | null;
    atraso: number;
    mensual: boolean;
  }[];
  rechazos: {
    pedido_id: string;
    pedido: string;
    fecha: string;
    remito: string;
    articulo: string;
    cantidad: string;
    unidad: string;
    motivo: string;
  }[];
}

export const FILTROS_INFORME = ['desde', 'hasta', 'oficina', 'rubro'] as const;
export type FiltrosInforme = Partial<Record<(typeof FILTROS_INFORME)[number], string>>;

/** `?desde=…&oficina=…` con lo que tenga valor, más lo que se agregue. */
export function consultaInforme(filtros: FiltrosInforme, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams(extra);
  for (const f of FILTROS_INFORME) {
    const v = filtros[f];
    if (v) p.set(f, v);
  }
  const texto = p.toString();
  return texto ? `?${texto}` : '';
}

/** `"25.0"` → `25 % más`; `"-33.3"` → `33,3 % menos`; `"0.0"` → `igual`. */
export function cambioLegible(pct: string): string {
  const texto = cantidadLegible(pct.replace('-', ''));
  if (texto === '0') return 'igual';
  return `${texto} % ${pct.startsWith('-') ? 'menos' : 'más'}`;
}

/** Cantidad de días con su palabra: `"6.0"` → `6 días`; `"1.0"` → `1 día`; `"1.7"` → `1,7 días`. */
export function diasLegibles(dias: string | number): string {
  const texto = cantidadLegible(String(dias));
  return texto === '1' ? '1 día' : `${texto} días`;
}
