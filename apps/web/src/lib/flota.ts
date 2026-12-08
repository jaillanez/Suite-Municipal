/** Tipos y textos de Flota (mantenimiento de vehículos). */

export interface AccesoFlotaApi {
  ve: boolean;
  opera: boolean;
  configura: boolean;
  hoy: string;
}

export interface UnidadApi {
  id: string;
  codigo_qr: string;
  codigo: string | null;
  dominio: string | null;
  dominio_visible: string;
  estado: string;
  tipo: string;
  tipo_nombre: string;
  marca: string;
  modelo: string;
  anio: number | null;
  color: string;
  nro_motor: string;
  nro_chasis: string;
  titular: string;
  sede: string;
  area_asignada: string;
  criticidad: string;
  tipo_medidor: string;
  padre_id: string | null;
  foto_principal_id: string | null;
  creada_en: string;
}

export interface LecturaApi {
  id: string;
  fecha: string;
  valor: number;
  medidor: string;
  origen: string;
  evidencia_id: string | null;
  registrado_por: string;
}

export interface FilaPadronApi {
  unidad: UnidadApi;
  semaforo: Semaforo;
  no_debe_salir: string[];
  documentos: Record<string, string>;
  ultima_lectura: LecturaApi | null;
}

export interface ItemCatalogoApi {
  id: string;
  codigo: string;
  nombre: string;
  sigla: string;
  activo: boolean;
  orden: number;
  unidades: number;
}

export interface OpcionesFlotaApi {
  sedes: string[];
  areas: string[];
  tipos: ItemCatalogoApi[];
  documentos: Record<string, string>;
  estados: string[];
}

export interface ProcedenciaApi {
  origen: string;
  confianza: number;
  confirmado: boolean;
}

export interface BorradorApi {
  unidad: UnidadApi;
  procedencias: Record<string, ProcedenciaApi>;
  fotos: number;
}

export interface DocumentoFlotaApi {
  id: string;
  tipo: string;
  tipo_nombre: string;
  emisor: string;
  referencia: string;
  fecha_vencimiento: string | null;
  estado: string;
  vigente: boolean;
  evidencia_id: string | null;
  origen: string;
  creado_en: string;
  creado_por: string;
}

export interface RefUnidadApi {
  id: string;
  codigo: string | null;
  dominio_visible: string;
  estado: string;
}

export interface PedidoApi {
  id: string;
  numero: string;
  unidad: RefUnidadApi;
  descripcion: string;
  origen: string;
  prioridad: string;
  estado: string;
  reportado_por: string;
  evidencias: string[];
  creado_en: string;
  actualizado_en: string | null;
  actualizado_por: string;
}

export interface FichaApi {
  unidad: UnidadApi;
  url_qr: string;
  semaforo: Semaforo;
  no_debe_salir: string[];
  procedencias: Record<string, ProcedenciaApi>;
  documentos: DocumentoFlotaApi[];
  lecturas: LecturaApi[];
  evidencias: { id: string; tipo: string; content_type: string; tamano: number; fecha: string; subida_por: string }[];
  legajo: { id: string; fecha: string; tipo: string; detalle: string; por: string }[];
  asignaciones: { id: string; nombre: string; telefono: string; desde: string; hasta: string | null }[];
  padre: RefUnidadApi | null;
  hijos: RefUnidadApi[];
  pedidos: PedidoApi[];
}

export interface ConfigFlotaApi {
  oficina_flota: string;
  oficinas_consulta: string[];
  dias_aviso: Record<string, number>;
  criticos: string[];
  fuente_seguro: boolean;
  telefono_contacto: string;
  items_poliza: number;
  documentos: Record<string, string>;
  oficinas: Record<string, string>;
  actualizado_en: string;
  actualizado_por: string;
}

export interface EtiquetaQrApi {
  id: string;
  url: string;
  dominio_visible: string;
  codigo: string | null;
  sede: string;
  svg: string;
}

export interface FichaPublicaApi {
  dominio_visible: string;
  codigo: string | null;
  tipo_nombre: string;
  sede: string;
  telefono_contacto: string;
}

export interface PreviaImportacionApi {
  encabezados: string[];
  campos: Record<string, string>;
  mapeo_sugerido: Record<string, string>;
  muestra: Record<string, string>[];
  total_filas: number;
}

export interface ResultadoImportacionApi {
  confirmado: boolean;
  filas: { fila: number; ok: boolean; accion: string; dominio: string | null; error: string }[];
  ok: number;
  con_error: number;
  unidades_completadas: number;
}

export type Semaforo = 'ROJO' | 'AMARILLO' | 'VERDE' | 'GRIS';

export const ETIQUETA_SEMAFORO: Record<Semaforo, string> = {
  ROJO: 'Vencido o no debe salir',
  AMARILLO: 'Por vencer',
  VERDE: 'Al día',
  GRIS: 'Sin documentación',
};

export const CLASE_SEMAFORO: Record<Semaforo, string> = {
  ROJO: 'bg-red-50 text-error border-error/30',
  AMARILLO: 'bg-amber-50 text-amber-900 border-amber-300',
  VERDE: 'bg-green-50 text-exito border-exito/30',
  GRIS: 'bg-fondo text-suave border-borde',
};

export const ETIQUETA_ESTADO_UNIDAD: Record<string, string> = {
  BORRADOR: 'Borrador',
  ACTIVA: 'Activa',
  INOPERATIVA: 'Inoperativa',
  BAJA: 'Baja',
};

export const ETIQUETA_ESTADO_DOCUMENTO: Record<string, string> = {
  VIGENTE: 'Vigente',
  POR_VENCER: 'Por vencer',
  VENCIDO: 'Vencido',
  SIN_FECHA: 'Sin fecha',
};

export const ETIQUETA_DOCUMENTO: Record<string, string> = {
  VTV: 'VTV',
  SEGURO: 'Seguro',
  CEDULA: 'Cédula',
  PATENTE_PROVINCIAL: 'Patente provincial',
  PATENTE_MUNICIPAL: 'Patente municipal',
  HABILITACION: 'Habilitación',
};

export const ETIQUETA_ESTADO_PEDIDO: Record<string, string> = {
  NUEVA: 'Nuevo',
  VISTA: 'Visto',
  RESUELTA: 'Resuelto',
  DESCARTADA: 'Descartado',
};

export const ETIQUETA_PRIORIDAD: Record<string, string> = { ALTA: 'Alta', MEDIA: 'Media', BAJA: 'Baja' };
export const ETIQUETA_CRITICIDAD = ETIQUETA_PRIORIDAD;

export const ETIQUETA_MEDIDOR: Record<string, string> = {
  ODOMETRO: 'Odómetro (km)',
  HOROMETRO: 'Horómetro (horas)',
  CALENDARIO: 'Sin medidor (por fecha)',
};

export const ETIQUETA_ORIGEN: Record<string, string> = {
  MANUAL: 'Cargado a mano',
  IMPORTACION: 'Planilla patrimonial',
  FUENTE_EXTERNA: 'Póliza del seguro',
  OCR_PATENTE: 'Foto de la patente (suite-tarjeta)',
  OCR_CEDULA: 'Foto de la cédula (suite-tarjeta)',
  OCR_TABLERO: 'Foto del tablero (suite-tarjeta)',
  OCR_SEGURO: 'Foto del seguro (suite-tarjeta)',
  OCR_VTV: 'Foto de la VTV (suite-tarjeta)',
};

export const ETIQUETA_FOTO: Record<string, string> = {
  PATENTE: 'Patente',
  CEDULA: 'Cédula',
  TABLERO: 'Tablero',
  SEGURO: 'Seguro',
  VTV: 'VTV',
  GENERAL: 'General',
  DOCUMENTO: 'Documento',
  FALLA: 'Falla',
};

/** Campos de la unidad que se corrigen a mano, en el orden del formulario. */
export const CAMPOS_UNIDAD: { campo: keyof UnidadApi; etiqueta: string }[] = [
  { campo: 'dominio', etiqueta: 'Patente' },
  { campo: 'tipo', etiqueta: 'Tipo' },
  { campo: 'marca', etiqueta: 'Marca' },
  { campo: 'modelo', etiqueta: 'Modelo' },
  { campo: 'anio', etiqueta: 'Año' },
  { campo: 'color', etiqueta: 'Color' },
  { campo: 'nro_motor', etiqueta: 'N.º de motor' },
  { campo: 'nro_chasis', etiqueta: 'N.º de chasis' },
  { campo: 'titular', etiqueta: 'Titular' },
  { campo: 'sede', etiqueta: 'Sede' },
  { campo: 'area_asignada', etiqueta: 'Área asignada' },
  { campo: 'criticidad', etiqueta: 'Criticidad' },
  { campo: 'tipo_medidor', etiqueta: 'Medidor' },
];

/** Nombre corto de una unidad: código interno, si no la patente, si no «sin confirmar». */
export function nombreUnidad(u: { codigo: string | null; dominio_visible: string }): string {
  if (u.codigo && u.dominio_visible) return `${u.codigo} · ${u.dominio_visible}`;
  return u.codigo || u.dominio_visible || 'Unidad sin patente';
}

/** «120.500 km» / «850 horas» según el medidor. */
export function lecturaTexto(valor: number, medidor: string): string {
  const n = new Intl.NumberFormat('es-AR').format(valor);
  if (medidor === 'HOROMETRO') return `${n} horas`;
  if (medidor === 'ODOMETRO') return `${n} km`;
  return n;
}

/** Valor que se muestra para un campo de la unidad. */
export function valorCampo(u: UnidadApi, campo: keyof UnidadApi): string {
  if (campo === 'dominio') return u.dominio_visible;
  if (campo === 'tipo') return u.tipo_nombre;
  if (campo === 'criticidad') return ETIQUETA_CRITICIDAD[u.criticidad] ?? u.criticidad;
  if (campo === 'tipo_medidor') return ETIQUETA_MEDIDOR[u.tipo_medidor] ?? u.tipo_medidor;
  const v = u[campo];
  return v === null || v === undefined ? '' : String(v);
}
