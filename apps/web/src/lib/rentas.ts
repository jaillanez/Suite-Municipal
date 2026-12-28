import { numeroParaCampo } from './gasto';
import { pesos } from './presupuesto';

/** Rentas: valores de la Ordenanza Tributaria Anual (OTA) y calculadora. Los importes viajan como texto. */

export interface AccesoRentasApi {
  ve: boolean;
  opera: boolean;
  configura: boolean;
  /** Consulta los informes del sistema actual (padrón, cuentas y planes). */
  ve_contribuyentes: boolean;
  /** El registro de contribuyentes, inmuebles y comercios, que comparten Rentas y Comercio. */
  ve_registro: boolean;
  edita_contribuyentes: boolean;
  edita_inmuebles: boolean;
  edita_comercios: boolean;
  /** Cuotas, planes, liquidaciones y pagos. */
  ve_deuda: boolean;
  /** Rubros de aranceles que puede liquidar. */
  rubros: string[];
  hoy: string;
}

export interface ConfigRentasApi {
  oficina_rentas: string;
  oficinas_consulta: string[];
  redondeo: 'al_final' | 'antes';
  orden_baldio: 'tope_primero' | 'mitad_primero';
  aplica_tope: boolean;
  /** Días para pagar una liquidación de aranceles. */
  dias_vencimiento: number;
  /** Rubro → oficinas que lo liquidan, además de Rentas. */
  rubros: Record<string, string[]>;
  /** Si la oficina de Comercio carga y modifica contribuyentes y comercios, y si ve su deuda. */
  comercio_carga: boolean;
  comercio_ve_deuda: boolean;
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
  pregunta_vivienda: boolean;
  valor: string | null;
  articulo: string;
  norma: string;
  norma_id: string | null;
}

/** Un arancel con lo que se escribió en `CamposArancel`. */
export interface RenglonArancel {
  codigo: string;
  cantidades: string[];
  vivienda_unica: boolean | null;
  metros_construidos: string;
}

export function renglonArancel(datos: FormData): RenglonArancel {
  const texto = (campo: string) => String(datos.get(campo) ?? '').trim();
  const vivienda = texto('vivienda_unica');
  return {
    codigo: texto('codigo'),
    cantidades: datos.getAll('cantidad').map((c) => String(c).trim()),
    vivienda_unica: vivienda ? vivienda === 'si' : null,
    metros_construidos: texto('metros_construidos'),
  };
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
  /** «C», «C PH»; vacía si no se cargó. */
  categoria: string;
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
  encuadre: string;
  desde: string | null;
  vence_el: string | null;
  baja_el: string | null;
  titular: string;
  titular_documento: string;
}

export interface ComerciosApi {
  filas: ComercioApi[];
  hay_mas: boolean;
}

export interface PropietariosApi {
  filas: { nombre: string; documento: string; comercios: number; inmuebles: number }[];
  hay_mas: boolean;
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
  ve_deuda: boolean;
}

/** Lo que 1908 sabe de un inmueble, además de los informes. */
export interface DelInmuebleApi {
  titulares: { id: string; nombre: string; documento: string }[];
  tramites: TramiteApi[];
  comercios: ComercioApi[];
  puede_confirmar: boolean;
  ve_deuda: boolean;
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

export interface DomicilioApi {
  calle: string;
  numero: string;
  cardinal: string;
  piso: string;
  depto: string;
  barrio: string;
  manzana: string;
  casa: string;
  localidad: string;
  provincia: string;
  codigo_postal: string;
  /** Todo en un renglón. */
  linea: string;
}

export interface DatosContribuyenteApi extends ControlApi {
  documento: string;
  empresa: boolean;
  nombre: string;
  apellido: string;
  nombres: string;
  razon_social: string;
  naturaleza: string;
  condicion_iva: string;
  categoria_monotributo: string;
  ingresos_brutos: string;
  riva: boolean;
  real: DomicilioApi;
  /** null: el mismo que el real. */
  fiscal: DomicilioApi | null;
  avisos: DomicilioApi | null;
  celular: string;
  telefono: string;
  correo: string;
  representante: string;
  representante_documento: string;
  representante_cargo: string;
  representante_celular: string;
  representante_correo: string;
}

export interface DatosInmuebleApi extends ControlApi, UbicacionApi {
  partes: DomicilioApi;
  distrito: string;
  tipo: string;
  categoria: string;
  propiedad_horizontal: boolean;
  unidades_excedentes: number;
  subdivision: string;
  unidades_resultantes: number | null;
  consorcio: string;
  cloaca: boolean | null;
  superficie: string | null;
  superficie_cubierta: string | null;
  vivienda_unica: boolean;
}

export interface AnuncioApi {
  tipo: string;
  m2: string;
  cantidad: number;
  linea: string;
}

export interface DatosComercioApi extends ControlApi, UbicacionApi {
  id: string;
  titular_id: string;
  titular: string;
  titular_documento: string;
  titular_condicion_iva: string;
  solicitud_id: string | null;
  nombre: string;
  rubro: string;
  partes: DomicilioApi;
  nomenclatura: string;
  numero: string;
  modalidad: string;
  regimen: string;
  zona: string;
  inicio_el: string | null;
  inscripto_el: string | null;
  superficie: string | null;
  tenencia: string;
  galeria: string;
  ingresos: string | null;
  ingresos_mes: string | null;
  declarado_el: string | null;
  estacional: boolean;
  alumnos: number | null;
  libreta_vence_el: string | null;
  manipulacion_vence_el: string | null;
  concesion_hasta: string | null;
  mesas_m2: string | null;
  boxes: number;
  anuncios: AnuncioApi[];
  celular: string;
  correo: string;
}

/** Lo que lleva Habilitaciones de un comercio. */
export interface HabilitacionDelComercioApi {
  id: string;
  estado: string;
  provisoria_en: string;
  definitiva_en: string | null;
  vence_el: string | null;
  observaciones: string;
  subsanar_hasta: string | null;
  inspecciones: { fecha: string; inspector: string; conforme: boolean; observaciones: string }[];
  decretos: { tipo: string; numero: number; anio: number; fecha: string }[];
}

export interface RegistroComercioApi extends RegistroApi<DatosComercioApi> {
  por_unir: PorUnirApi[];
  /** Cómo paga la Tasa Comercial. */
  encuadre: string;
  habilitacion: HabilitacionDelComercioApi | null;
  estado_solicitud: string;
  papeles: { nombre: string; obligatorio: boolean; presentado: boolean }[];
  requisitos: string[];
}

/** Para elegir al cargar; se puede escribir otro. */
export interface ListasApi {
  calles: string[];
  barrios: string[];
  rubros: string[];
  papeles: string[];
}

/** Un trámite de Habilitaciones que falta unir a un comercio de Rentas. */
export interface PorUnirApi {
  id: string;
  nombre: string;
  domicilio: string;
}

export interface RegistroApi<T> {
  datos: T;
  /** Lo que todavía no se cargó. */
  falta: string[];
  documentos: DocumentoRentasApi[];
  cambios: CambioRentasApi[];
  puede_editar: boolean;
}

type Etiquetas = Record<string, string>;

export const CONDICIONES_IVA: Etiquetas = {
  responsable_inscripto: 'Responsable Inscripto',
  monotributo: 'Monotributo',
  exento: 'Exento',
  no_alcanzado: 'No alcanzado',
  sin_inscripcion: 'Sin inscripción en ARCA',
};

export const NATURALEZAS: Etiquetas = {
  sa: 'Sociedad anónima (SA)',
  srl: 'Sociedad de responsabilidad limitada (SRL)',
  sas: 'Sociedad por acciones simplificada (SAS)',
  simple: 'Sociedad simple o de hecho',
  cooperativa: 'Cooperativa',
  mutual: 'Mutual',
  asociacion: 'Asociación civil o club',
  fundacion: 'Fundación',
  sindicato: 'Sindicato',
  consorcio: 'Consorcio de propietarios',
  union_vecinal: 'Unión vecinal',
  religiosa: 'Institución religiosa',
  organismo: 'Organismo público',
  otra: 'Otra',
};

/** Resumen del artículo 12 de la OTA 2027. */
export const CATEGORIAS_INMUEBLE: Etiquetas = {
  A: 'Viviendas sociales',
  B: 'Barrios del IPV, villas, Marquesado y La Bebida',
  C: 'Loteos y barrios privados, mixtos con el IPV y frentistas',
  D: 'Barrios semiprivados, consorcios abiertos y complejos',
  E: 'Barrios cerrados y countries',
  F: 'Centros comerciales, shoppings e hipermercados',
};

export const DISTRITOS: Etiquetas = { marquesado: 'Marquesado', la_bebida: 'La Bebida', otro: 'Otro' };
export const TIPOS_INMUEBLE: Etiquetas = { edificado: 'Edificado', baldio: 'Baldío' };
export const SUBDIVISIONES: Etiquetas = { de_hecho: 'Subdividido de hecho', mensura: 'Con mensura en trámite' };

export const MODALIDADES: Etiquetas = {
  local: 'Local',
  ambulante: 'Venta ambulante sin vehículo motorizado',
  ambulante_motor: 'Venta ambulante con vehículo motorizado',
  kiosco: 'Kiosco o proveeduría en concesión',
  diarios: 'Puesto de diarios y revistas',
};

export const REGIMENES_ESPECIALES: Etiquetas = {
  seguros: 'Seguros, riesgos del trabajo y cobranzas no bancarias',
  bancos: 'Bancos y entidades financieras',
  bebidas: 'Distribución mayorista exclusiva de bebidas o cigarrillos',
  combustibles: 'Venta minorista de combustibles y GNC',
  educativo: 'Establecimiento educativo privado con fines de lucro',
  agropecuaria: 'Industria agropecuaria',
  frutas: 'Procesadora de frutas, hortalizas o legumbres',
  minas: 'Minas, canteras e industria manufacturera',
};

export const TENENCIAS: Etiquetas = { propio: 'Propio', alquilado: 'Alquilado', comodato: 'En comodato' };

export const ANUNCIOS: Etiquetas = {
  avisos: 'Aviso, marquesina, toldo o letrero con sponsor',
  totem: 'Tótem',
  rutas: 'Aviso en ruta, terminal o baldío',
  led: 'Pantalla LED',
  edificio: 'Cartel sobre edificio o cerramiento',
  otra: 'Otra publicidad',
};

export const TIPOS_A_LA_VISTA = ['application/pdf', 'image/jpeg', 'image/png', 'image/webp'];
