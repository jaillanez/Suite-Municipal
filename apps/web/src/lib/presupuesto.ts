/** Tipos y utilidades de la preparación del presupuesto. Los importes llegan como texto (Decimal). */

export interface SectorBreve {
  codigo: string;
  nombre: string;
}

export interface EjercicioApi {
  anio: number;
  estado: 'preparacion' | 'cerrado';
  estado_etiqueta: string;
  pauta_porcentaje: string;
  version: number;
  actualizado_en: string;
  actualizado_por: string;
}

export interface AccesoApi {
  hacienda: boolean;
  sectores: SectorBreve[];
  ejercicios: EjercicioApi[];
}

export interface ResponsableApi {
  id: string;
  email: string;
  nombre: string;
  sector_codigo: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export type Categoria = 'tipo' | 'rubro' | 'unidad' | 'frecuencia';

export interface ItemCatalogoApi {
  id: string;
  categoria: Categoria;
  valor: string;
  tipo_padre: string | null;
  multiplicador: string | null;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface CatalogoApi {
  categorias: Record<Categoria, string>;
  items: ItemCatalogoApi[];
}

export interface CompartidaApi {
  codigo: string;
  codigo_formateado: string;
  descripcion: string;
  sectores: string[];
}

export interface PartidaBreveApi {
  codigo: string;
  codigo_formateado: string;
  descripcion: string;
  asignacion: string;
}

export type EstadoNecesidad = 'borrador' | 'enviada' | 'aprobada' | 'devuelta' | 'anulada';

export interface NecesidadApi {
  id: string;
  anio: number;
  sector_codigo: string;
  dependencia: string;
  programa: string;
  tipo: string;
  rubro: string;
  descripcion: string;
  fundamentacion: string;
  unidad: string;
  cantidad: string;
  frecuencia: string;
  multiplicador: string;
  cantidad_anual: string;
  prioridad: 'alta' | 'media' | 'baja';
  prioridad_etiqueta: string;
  costo_unitario: string;
  costo_total: string;
  costo_total_manual: boolean;
  motivo_costo_manual: string;
  fuente_costo: string;
  ubicacion: string;
  observaciones: string;
  partida_codigo: string | null;
  partida_formateada: string | null;
  estado: EstadoNecesidad;
  estado_etiqueta: string;
  observacion_hacienda: string;
  editable: boolean;
  creado_en: string;
  creado_por: string;
  actualizado_en: string;
  actualizado_por: string;
}

export interface LineaApi {
  partida_codigo: string;
  codigo_formateado: string;
  descripcion: string;
  asignacion: string;
  objeto_prefijo: string | null;
  base_anterior: string;
  base_previa: string;
  sugerido: string;
  metodo: 'historico' | 'propio';
  metodo_etiqueta: string;
  monto_base: string;
  justificacion: string;
  necesidades: string;
  cantidad_necesidades: number;
  total: string;
  variacion: string | null;
  guardada: boolean;
  actualizado_en: string | null;
  actualizado_por: string | null;
}

export type EstadoSector = 'sin_carga' | 'borrador' | 'enviada' | 'aprobada' | 'devuelta';

export interface ProyeccionApi {
  anio: number;
  pauta: string;
  sector_codigo: string;
  sector_nombre: string;
  estado: EstadoSector;
  estado_etiqueta: string;
  observacion_hacienda: string;
  editable: boolean;
  puede_enviar: boolean;
  puede_revisar: boolean;
  lineas: LineaApi[];
  total: string;
  total_necesidades: string;
  base_directas: string;
  total_directas: string;
  variacion_directas: string | null;
  lineas_propias: number;
}

export interface ConsolidadoApi {
  anio: number;
  estado: 'preparacion' | 'cerrado';
  version: number;
  pauta: string;
  total_previa: string;
  total_anterior: string;
  total_proyectado: string;
  variacion: string | null;
  partidas: {
    codigo: string;
    codigo_formateado: string;
    descripcion: string;
    asignacion: string;
    objeto_prefijo: string | null;
    base_previa: string;
    base_anterior: string;
    proyectado: string;
    variacion: string | null;
    sectores: { codigo: string; nombre: string; total: string }[];
  }[];
  sectores: {
    codigo: string;
    nombre: string;
    estado: EstadoSector;
    estado_etiqueta: string;
    observacion_hacienda: string;
    base_directas: string;
    proyectado: string;
    necesidades_aprobadas: string;
    necesidades_pendientes: number;
    variacion_directas: string | null;
  }[];
  objetos: { prefijo: string; nombre: string; base_anterior: string; proyectado: string; variacion: string | null }[];
  sin_sector: string[];
  pendientes_revision: string[];
}

export interface HistorialApi {
  accion: 'cerrar' | 'reabrir';
  version: number;
  total: string;
  motivo: string;
  ocurrido_en: string;
  actor_nombre: string;
}

export interface EstadoAccion {
  ok: boolean;
  mensaje: string;
}

const FORMATO_PESOS = new Intl.NumberFormat('es-AR', {
  style: 'currency',
  currency: 'ARS',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** `"1234567.8"` → `$ 1.234.567,80`. Formatea el texto sin pasar por cuentas en coma flotante. */
export function pesos(valor: string | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '';
  const negativo = valor.trim().startsWith('-');
  const [entero = '0', decimales = ''] = valor.replace('-', '').trim().split('.');
  const miles = entero.replace(/^0+(?=\d)/, '').replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const centavos = `${decimales}00`.slice(0, 2);
  return `${negativo ? '-' : ''}$ ${miles},${centavos}`;
}

/** Formato con Intl, para totales calculados en el navegador (solo para mostrar). */
export function pesosNumero(valor: number): string {
  return FORMATO_PESOS.format(valor);
}

/** `"12.5"` → `+12,50 %`; sin dato → `—`. */
export function porcentaje(valor: string | null | undefined): string {
  if (valor === null || valor === undefined || valor === '') return '—';
  const n = Number(valor);
  if (!Number.isFinite(n)) return '—';
  const texto = Math.abs(n).toFixed(2).replace('.', ',');
  return `${n > 0 ? '+' : n < 0 ? '-' : ''}${texto} %`;
}

/**
 * Lee un importe escrito a mano y lo devuelve con punto decimal, listo para la API.
 * Acepta `1.234,56`, `1234,56`, `1234.56`, `$ 1.500` y `1500`. Devuelve null si no es un número.
 */
export function aDecimal(texto: string): string | null {
  let t = texto.replace(/[\s$]/g, '');
  if (!t) return null;
  if (t.includes(',')) {
    t = t.replace(/\./g, '').replace(',', '.');
  } else {
    const puntos = t.split('.').length - 1;
    // "1.500" o "1.500.000": puntos de miles.
    if (puntos > 1 || /^\d{1,3}\.\d{3}$/.test(t)) t = t.replace(/\./g, '');
  }
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
  return t;
}

/** `"1500.00"` → `1500,00`, para precargar un campo de importe. */
export function aTexto(valor: string | null | undefined): string {
  return valor ? valor.replace('.', ',') : '';
}

/** El ejercicio que se muestra: el pedido, si existe; si no, el que está en preparación; si no, el último. */
export function ejercicioElegido(ejercicios: EjercicioApi[], pedido?: string): EjercicioApi | null {
  const anio = Number(pedido);
  return (
    ejercicios.find((e) => e.anio === anio) ??
    ejercicios.find((e) => e.estado === 'preparacion') ??
    ejercicios[0] ??
    null
  );
}

export const ESTADOS_NECESIDAD: { valor: EstadoNecesidad; etiqueta: string }[] = [
  { valor: 'borrador', etiqueta: 'Borrador' },
  { valor: 'enviada', etiqueta: 'Enviadas a Hacienda' },
  { valor: 'devuelta', etiqueta: 'Devueltas para corregir' },
  { valor: 'aprobada', etiqueta: 'Aprobadas' },
  { valor: 'anulada', etiqueta: 'Anuladas' },
];

const COLOR_ESTADO: Record<string, string> = {
  borrador: 'bg-fondo text-tinta',
  sin_carga: 'bg-fondo text-suave',
  enviada: 'bg-marca-50 text-marca-700',
  aprobada: 'bg-green-50 text-exito',
  devuelta: 'bg-red-50 text-error',
  anulada: 'bg-fondo text-suave line-through',
  preparacion: 'bg-marca-50 text-marca-700',
  cerrado: 'bg-green-50 text-exito',
};

export function claseEstado(estado: string): string {
  return `rounded px-2 py-0.5 text-xs font-medium ${COLOR_ESTADO[estado] ?? 'bg-fondo'}`;
}
