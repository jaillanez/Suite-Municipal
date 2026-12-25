/** Oficina de Comercio: tipos de la API de padrón, callejero, rutas de inspección e inspectores. */

export const API_COMERCIO = '/api/v1/habilitaciones';

export interface CantidadApi {
  estado: string;
  etiqueta: string;
  cantidad: number;
}

export interface PanelApi {
  solicitudes: CantidadApi[];
  solicitudes_abiertas: number;
  inspecciones_pendientes: number;
  por_vencer: number;
  vencidas: number;
  vigentes: number;
  listas_definitiva: number;
  inspecciones_mes: number;
  padron: number;
  a_investigar: number;
}

export interface ComercioFilaApi {
  id: string;
  inscripcion: string;
  nombre: string;
  titular: string;
  rubro: string;
  domicilio: string;
  localidad: string;
  investigado: boolean;
  revisar_domicilio: boolean;
  posible_nuevo: boolean;
  en_mapa: boolean;
}

export interface PadronApi {
  comercios: ComercioFilaApi[];
  total: number;
  por_pagina: number;
  totales: { todos: number; investigados: number; revisar_domicilio: number; posibles: number };
}

export interface OpcionesPadronApi {
  rubros: string[];
  localidades: string[];
}

export interface HechoApi {
  detalle: string;
  por: string;
  fecha: string;
}

export interface TramiteComercioApi {
  id: string;
  codigo: string;
  estado: string;
  fecha: string;
}

export interface FichaPadronApi {
  fila: ComercioFilaApi;
  version: number;
  campos: { campo: string; etiqueta: string; valor: string; fuente: string }[];
  nomenclatura: string;
  lat: number | null;
  lon: number | null;
  actualizado_en: string;
  notas: HechoApi[];
  fotos: { id: string; por: string; fecha: string }[];
  cambios: HechoApi[];
  solicitudes: TramiteComercioApi[];
  habilitaciones: TramiteComercioApi[];
  visitas: { id: string; fecha: string; inspector: string; firma: string }[];
}

export interface CalleFilaApi {
  id: string;
  nombre: string;
  etiqueta: string;
  cardinal: string;
  tipo_via: string;
  activa: boolean;
  numero_min: number | null;
  numero_max: number | null;
  en_mapa: boolean;
}

export interface CallejeroApi {
  calles: CalleFilaApi[];
  total: number;
  por_pagina: number;
  todas: number;
  variantes: number;
  por_confirmar: number;
}

export interface VarianteApi {
  id: string;
  texto: string;
  calle: string;
  justificacion: string;
  impacto: number;
  confirmada_por: string | null;
  confirmada_en: string | null;
}

export interface CalleFichaApi {
  calle: CalleFilaApi;
  variantes: VarianteApi[];
}

export const CARDINALES: Record<string, string> = {
  SIN: 'Sin cardinal',
  NORTE: 'Norte',
  SUR: 'Sur',
  ESTE: 'Este',
  OESTE: 'Oeste',
};

export interface ParadaApi {
  id: string;
  orden: number;
  nombre: string;
  domicilio: string;
  inscripcion: string;
  lat: number | null;
  lon: number | null;
  precision: string;
  motivo: string;
  padron_id: string | null;
  habilitacion_id: string | null;
  es_reclamo: boolean;
  resultado: string | null;
  resultado_etiqueta: string;
  conforme: boolean | null;
  observaciones: string;
  relevamiento_id: string | null;
  marcada_en: string | null;
}

export interface RutaFilaApi {
  id: string;
  nombre: string;
  fecha: string;
  estado: 'planificada' | 'en_curso' | 'cerrada';
  estado_etiqueta: string;
  inspector_id: string | null;
  inspector: string;
  paradas: number;
  marcadas: number;
}

export interface RutaApi {
  fila: RutaFilaApi;
  creada_por: string;
  creada_en: string;
  cerrada_en: string | null;
  resumen: {
    paradas?: number;
    hechas?: number;
    visitas_en_ruta?: number;
    visitas_fuera_de_ruta?: number;
  } | null;
  paradas: ParadaApi[];
}

export interface CandidataApi {
  id: string;
  codigo: string;
  nombre: string;
  domicilio: string;
  detalle: string;
  desde: string;
}

export interface CandidatasApi {
  habilitaciones: CandidataApi[];
  reclamos: CandidataApi[];
}

export interface TramoApi {
  comercios: { comercio: ComercioFilaApi; sobre_la_calle: boolean; distancia_m: number | null }[];
  aviso: string;
}

export interface ResultadosApi {
  rutas: RutaFilaApi[];
  paradas: number;
  marcadas: number;
  por_resultado: CantidadApi[];
  inspectores: {
    nombre: string;
    rutas: number;
    cerradas: number;
    paradas: number;
    marcadas: number;
    visitadas: number;
  }[];
  repetidas: { comercio: string; fecha: string; inspectores: number }[];
}

export interface VisitaApi {
  id: string;
  padron_id: string | null;
  inscripcion: string;
  inspector: string;
  fecha: string;
  recibida_en: string;
  lat: number | null;
  lon: number | null;
  datos: {
    identidad?: Record<string, string>;
    domicilio?: Record<string, string>;
    control?: { texto: string; respuesta: string; nota: string }[];
  };
  firma: string;
  firma_texto: string;
  firmante_nombre: string;
  firmante_dni: string;
  firma_motivo: string;
  firmado_en: string | null;
  fotos: string[];
}

export interface InspectorApi {
  id: string;
  nombre: string;
  email: string;
  activo: boolean;
  credencial_vence_en: string | null;
  tiene_foto: boolean;
}

export interface ItemControlApi {
  id: string;
  texto: string;
  orden: number;
  activo: boolean;
}

export interface DescargoApi {
  oficina: string;
  horario: string;
  contacto: string;
  sin_senal_horas: number;
}

export const ETIQUETA_PRECISION: Record<string, string> = {
  coordenada: 'Ubicación exacta',
  calle: 'Ubicada por la calle',
  sin_resolver: 'Sin ubicar',
};

export function claseRuta(estado: string): string {
  if (estado === 'cerrada') return 'bg-green-50 text-exito border-exito/30';
  if (estado === 'en_curso') return 'bg-amber-50 text-amber-900 border-amber-300';
  return 'bg-marca-50 text-marca-700 border-marca-100';
}

/** Una fecha que llegó por la dirección de la página, o la de reemplazo si no es válida. */
export function fechaDeConsulta(valor: string | string[] | undefined, reemplazo: string): string {
  if (typeof valor !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(valor)) return reemplazo;
  const f = new Date(`${valor}T00:00:00Z`);
  return !Number.isNaN(f.getTime()) && f.toISOString().startsWith(valor) ? valor : reemplazo;
}

/** El número escrito con coma o con punto; null si está vacío y NaN si no se entiende. */
export function coordenada(texto: string): number | null {
  const limpio = texto.trim().replace(',', '.');
  return limpio ? Number(limpio) : null;
}

/** La lista con un elemento movido un lugar (−1 sube, 1 baja). */
export function mover<T>(lista: readonly T[], desde: number, paso: -1 | 1): T[] {
  const hasta = desde + paso;
  const salida = [...lista];
  if (hasta < 0 || hasta >= salida.length) return salida;
  [salida[desde], salida[hasta]] = [salida[hasta]!, salida[desde]!];
  return salida;
}

/** Los datos de un comercio en texto, para pegar en una nota o un mensaje. Solo los que están cargados. */
export function textoDeFicha(f: Pick<FichaPadronApi, 'fila' | 'campos'>): string {
  return [
    ...(f.fila.inscripcion ? [`Inscripción: ${f.fila.inscripcion}`] : []),
    ...f.campos.filter((c) => c.valor).map((c) => `${c.etiqueta}: ${c.valor}`),
  ].join('\n');
}
