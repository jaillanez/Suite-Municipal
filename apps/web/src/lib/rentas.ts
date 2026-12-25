import { numeroParaCampo } from './gasto';
import { pesos } from './presupuesto';

/** Rentas: valores de la Ordenanza Tributaria Anual (OTA) y calculadora. Los importes viajan como texto. */

export interface AccesoRentasApi {
  ve: boolean;
  opera: boolean;
  configura: boolean;
  /** Consulta los informes del sistema actual (padrón, cuentas y planes). */
  ve_contribuyentes: boolean;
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

// --- Contribuyentes: informes del sistema actual -----------------------------------------------

export type TipoInforme = 'padron' | 'cuenta' | 'planes';

export const ETIQUETA_INFORME: Record<TipoInforme, string> = {
  padron: 'Padrón de contribuyentes',
  cuenta: 'Cuenta corriente de un inmueble',
  planes: 'Planes de pago',
};

const RENGLON_INFORME: Record<TipoInforme, [string, string]> = {
  padron: ['inmueble', 'inmuebles'],
  cuenta: ['cuota', 'cuotas'],
  planes: ['plan', 'planes'],
};

export const cantidadInforme = (tipo: TipoInforme, n: number) => `${n} ${RENGLON_INFORME[tipo][n === 1 ? 0 : 1]}`;

export interface RevisionInformeApi {
  tipo: TipoInforme;
  /** La que dice el archivo; la cuenta corriente no trae ninguna. */
  fecha: string | null;
  detalle: string;
  cantidad: number;
  sin_leer: number;
}

export interface InformeApi extends RevisionInformeApi {
  id: string;
  fecha: string;
  subido_por: string;
  subido_en: string;
}

export interface ResumenContribuyentesApi {
  inmuebles: number;
  /** Inmuebles con su cuenta corriente subida: los únicos con el detalle de cuotas. */
  cuentas: number;
  planes: number;
  planes_con_impagas: number;
}

export interface PersonasApi {
  /** Personas y empresas con DNI o CUIT. */
  filas: { nombre: string; documento: string }[];
  hay_mas: boolean;
}

export interface BusquedaApi {
  filas: {
    nomenclatura: string;
    titular: string;
    domicilio: string;
    planes: number;
    impagas: number;
    con_cuenta: boolean;
  }[];
  hay_mas: boolean;
}

export interface PlanApi {
  numero: number;
  nomenclatura: string;
  titular: string;
  domicilio: string;
  emitido_el: string | null;
  cuotas: number;
  impagas: number;
  suscriptor: string;
  documento: string;
  telefono: string;
  correo: string;
  /** A qué día es el dato. */
  al: string;
}

export interface PlanesApi {
  total: number;
  por_pagina: number;
  filas: PlanApi[];
}

export interface CuotaApi {
  anio: number;
  cuota: number;
  importe: string;
  bonificacion: string;
  vence_el: string | null;
  pagada_el: string | null;
  plan: string;
}

export interface FichaInmuebleApi {
  nomenclatura: string;
  inmueble: {
    titular: string;
    domicilio: string;
    barrio: string;
    parcela: string;
    alta: string | null;
    baja: string | null;
    al: string;
  } | null;
  planes: PlanApi[];
  cuotas: CuotaApi[];
  cuenta_al: string | null;
}

/** Las cuotas por año, en el orden en que vienen. */
export function porAnio(cuotas: CuotaApi[]): { anio: number; cuotas: CuotaApi[]; sinPago: number }[] {
  const anios = new Map<number, CuotaApi[]>();
  for (const c of cuotas) anios.set(c.anio, [...(anios.get(c.anio) ?? []), c]);
  return [...anios].map(([anio, cs]) => ({ anio, cuotas: cs, sinPago: cs.filter((c) => !c.pagada_el).length }));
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

// --- Ficha de una persona o empresa ------------------------------------------------------------

export interface TramiteApi {
  id: string;
  numero: string;
  fecha: string;
  aranceles: string[];
  contribuyente: string;
  objeto: ObjetoLiquidacion;
  objeto_numero: string;
  importe: string;
  estado: EstadoLiquidacion;
  recibo: string | null;
  pagada_el: string | null;
  medio: string;
}

export interface InmuebleSuyoApi {
  nomenclatura: string;
  titular: string;
  domicilio: string;
  /** Por qué figura en la ficha. */
  relaciones: string[];
  confirmado: boolean;
  planes: number;
  impagas: number;
  /** null: no se subió su cuenta corriente. */
  cuotas: number | null;
  sin_pago: number;
  ultimo_pago: string | null;
}

export interface ComercioApi {
  /** null: está en Habilitaciones y todavía no se cargó en Rentas. */
  id: string | null;
  numero: string | null;
  /** null: no tiene trámite en 1908, o quien mira no ve Habilitaciones. */
  solicitud_id: string | null;
  habilitacion_id: string | null;
  nombre: string;
  rubro: string;
  domicilio: string;
  estado: string;
  desde: string;
  vence_el: string | null;
  baja_el: string | null;
}

export interface FichaPersonaApi {
  id: string;
  nombre: string;
  documento: string;
  telefonos: string[];
  correos: string[];
  inmuebles: InmuebleSuyoApi[];
  /** A un nombre parecido: falta que alguien confirme que son suyos. */
  posibles: InmuebleSuyoApi[];
  planes: PlanApi[];
  tramites: TramiteApi[];
  pagos: {
    fecha: string;
    recibo: string;
    medio: string;
    importe: string;
    lineas: { concepto: string; detalle: string; importe: string }[];
  }[];
  comercios: ComercioApi[];
  proveedor: { id: string; razon_social: string; estado: string; desde: string } | null;
  movimientos: { fecha: string; que: string; detalle: string; importe: string | null }[];
  puede_confirmar: boolean;
}

/** Lo que 1908 sabe de un inmueble, además de los informes. */
export interface DelInmuebleApi {
  titulares: { id: string; nombre: string; documento: string }[];
  tramites: TramiteApi[];
  comercios: ComercioApi[];
  puede_confirmar: boolean;
}

// --- Lo que carga Rentas: contribuyentes, inmuebles, comercios y su documentación ----------------

export interface DocumentoRentasApi {
  id: string;
  descripcion: string;
  nombre_archivo: string;
  tipo: string;
  tamano: number;
  subido_en: string;
  subido_por: string;
}

export interface CambioRentasApi {
  en: string;
  por: string;
  que: string;
  /** Qué cambió: [antes, después]. */
  campos: Record<string, [string, string]>;
}

interface ControlApi {
  observaciones: string;
  baja_el: string | null;
  motivo_baja: string;
  version: number;
  actualizado_en: string | null;
  actualizado_por: string;
}

export interface UbicacionApi {
  latitud: string | null;
  longitud: string | null;
}

export interface DatosContribuyenteApi extends ControlApi {
  documento: string;
  nombre: string;
  domicilio: string;
  celular: string;
  telefono: string;
  correo: string;
  representante: string;
}

export interface DatosInmuebleApi extends ControlApi, UbicacionApi {
  domicilio: string;
  barrio: string;
  tipo: 'edificado' | 'baldio';
  categoria: string;
  propiedad_horizontal: boolean;
  superficie: string | null;
}

export interface DatosComercioApi extends ControlApi, UbicacionApi {
  id: string;
  titular_id: string;
  titular: string;
  titular_documento: string;
  solicitud_id: string | null;
  nombre: string;
  rubro: string;
  domicilio: string;
  nomenclatura: string;
  numero: string;
  condicion: keyof typeof CONDICIONES;
  inicio_el: string;
  celular: string;
  correo: string;
}

/** Un trámite de Habilitaciones que falta unir a un comercio de Rentas. */
export interface PorUnirApi {
  id: string;
  nombre: string;
  domicilio: string;
}

export interface RegistroApi<T> {
  datos: T;
  documentos: DocumentoRentasApi[];
  cambios: CambioRentasApi[];
  puede_editar: boolean;
}

export const CONDICIONES = {
  monotributo: 'Monotributo',
  general: 'Régimen general',
  sin_inscripcion: 'Sin inscripción',
} as const;

export const TIPOS_A_LA_VISTA = ['application/pdf', 'image/jpeg', 'image/png', 'image/webp'];
