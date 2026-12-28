/**
 * Habilitaciones comerciales: tipos de la API y funciones puras (se prueban sin servidor).
 * El circuito viene de suite-tarjeta. El padrón, el callejero y las rutas están en `comercio.ts`.
 */

export interface DocumentoPedidoApi {
  id: string;
  nombre: string;
  descripcion: string;
  obligatorio: boolean;
}

export interface RequisitosHabilitacionApi {
  calles: string[];
  rubros: { nombre: string; requisitos: string[] }[];
  documentos: DocumentoPedidoApi[];
  archivo_max_mb: number;
}

export interface SeguimientoHabilitacionApi {
  numero: string;
  estado: string;
  estado_etiqueta: string;
  motivo: string;
  puede_completar: boolean;
  nombre: string;
  domicilio: string;
  rubro: string;
  presentada_en: string;
  actualizado_en: string;
  archivos: string[];
  documentos: DocumentoPedidoApi[];
  archivo_max_mb: number;
  habilitacion: {
    codigo: string;
    estado: string;
    estado_etiqueta: string;
    vence_el: string | null;
  } | null;
}

export interface VerificacionApi {
  codigo: string;
  nombre: string;
  domicilio: string;
  rubro: string;
  tipo: string;
  estado: string;
  estado_etiqueta: string;
  vigente: boolean;
  vence_el: string | null;
}

export interface AccesoHabilitacionesApi {
  ve: boolean;
  opera: boolean;
  configura: boolean;
  hoy: string;
}

export interface ParametrosHabilitacionApi {
  provisoria_dias: number;
  permite_prorroga: boolean;
  prorroga_dias: number;
  max_prorrogas: number;
  al_vencer_caduca: boolean;
  inspeccion_obligatoria: boolean;
  dias_subsanar: number;
  definitiva_vence: boolean;
  definitiva_vigencia_dias: number;
  aviso_previo_dias: number;
}

export interface ConfigHabilitacionesApi {
  oficina_comercio: string;
  oficinas_consulta: string[];
  oficinas: Record<string, string>;
  parametros: ParametrosHabilitacionApi;
  plantilla_decreto: string;
  plantilla_version: number;
  campos_plantilla: string[];
  firmante: string;
  actualizado_en: string;
  actualizado_por: string;
}

export interface CalleApi {
  id: string;
  nombre: string;
  activa: boolean;
}

export interface RubroHabilitacionApi {
  id: string;
  nombre: string;
  activo: boolean;
  requisitos: { id: string; texto: string; activo: boolean }[];
}

export interface DocumentoHabilitacionApi {
  id: string;
  nombre: string;
  descripcion: string;
  obligatorio: boolean;
  activo: boolean;
  orden: number;
}

export interface SolicitudFilaApi {
  id: string;
  numero: string;
  estado: string;
  estado_etiqueta: string;
  origen: string;
  nombre: string;
  titular: string;
  domicilio: string;
  rubro: string;
  tomada_por: string;
  presentada_en: string;
  /** Repetida que ya se unió a otra. */
  unificada: boolean;
  posible_repetida: boolean;
  /** Su correo figura con otro DNI: Mi cuenta no la muestra hasta que Comercio la revise. */
  correo_por_revisar: boolean;
}

export interface HistorialApi {
  fecha: string;
  estado_anterior: string;
  estado_nuevo: string;
  detalle: string;
  por: string;
}

export interface ArchivoSolicitudApi {
  id: string;
  documento: string;
  nombre_archivo: string;
  tipo: string;
  tamano: number;
  subido_en: string;
  subido_por: string;
  /** Si viene de una repetida unificada, su número. */
  solicitud: string;
}

export interface SolicitudDetalleApi {
  fila: SolicitudFilaApi;
  titular_nombre: string;
  titular_apellido: string;
  dni: string;
  razon_social: string;
  nombre_fantasia: string;
  calle: string;
  numero_puerta: string;
  nomenclatura_catastral: string;
  telefono: string;
  email: string;
  motivo: string;
  pasos: { valor: string; etiqueta: string }[];
  requieren_motivo: string[];
  archivos: ArchivoSolicitudApi[];
  historial: (HistorialApi & { solicitud: string })[];
  requisitos_rubro: string[];
  habilitacion_id: string | null;
  comercio: ComercioVinculadoApi | null;
  unificada_en: SolicitudFilaApi | null;
  unificadas: SolicitudFilaApi[];
  /** Otras abiertas de la misma persona, que se le pueden unificar. */
  repetidas: SolicitudFilaApi[];
  /** El mismo correo figura con otro DNI: en Mi cuenta no se ve hasta que Comercio la revise. */
  correo_compartido: boolean;
  correo_revisado: boolean;
}

/** El comercio del padrón al que corresponde el trámite. */
export interface ComercioVinculadoApi {
  id: string;
  nombre: string;
  inscripcion: string;
  domicilio: string;
}

/** Una parada de una ruta de inspección que fue por esta habilitación. */
export interface VisitaDeRutaApi {
  ruta_id: string;
  fecha: string;
  inspector: string;
  resultado: string | null;
  resultado_etiqueta: string;
  conforme: boolean | null;
  observaciones: string;
  relevamiento_id: string | null;
}

export interface HabilitacionFilaApi {
  id: string;
  codigo: string;
  estado: string;
  estado_etiqueta: string;
  nombre: string;
  rubro: string;
  domicilio: string;
  vence_el: string | null;
  subsanar_hasta: string | null;
  alerta: string | null;
  alerta_etiqueta: string | null;
}

export interface InspeccionesApi {
  /** Provisorias sin una inspección conforme. */
  esperan: HabilitacionFilaApi[];
  hechas: {
    id: string;
    habilitacion_id: string;
    nombre: string;
    domicilio: string;
    fecha: string;
    inspector: string;
    conforme: boolean;
    observaciones: string;
    tiene_acta: boolean;
  }[];
}

export interface InspeccionApi {
  id: string;
  fecha: string;
  inspector: string;
  conforme: boolean;
  observaciones: string;
  acta_nombre: string;
  registrada_por: string;
  registrada_en: string;
}

export interface DecretoApi {
  id: string;
  tipo: string;
  numero: string;
  fecha: string;
  firmante: string;
  sin_efecto: boolean;
  deja_sin_efecto: string | null;
  registrado_por: string;
  registrado_en: string;
}

export interface FichaHabilitacionApi {
  fila: HabilitacionFilaApi;
  vigente: boolean;
  provisoria_en: string;
  definitiva_en: string | null;
  prorrogas_usadas: number;
  observaciones: string;
  inspeccion_conforme: boolean;
  solicitud_id: string;
  solicitud_numero: string;
  titular: string;
  telefono: string;
  email: string;
  inspecciones: InspeccionApi[];
  decretos: DecretoApi[];
  historial: HistorialApi[];
  requisitos_rubro: string[];
  prorroga: string | null;
  definitiva: string | null;
  parametros: ParametrosHabilitacionApi;
  firmante_sugerido: string;
  comercio: ComercioVinculadoApi | null;
  inspeccion_pedida_en: string | null;
  visitas: VisitaDeRutaApi[];
}

export interface DecretoImprimibleApi {
  numero: string;
  tipo: string;
  fecha: string;
  texto: string;
  nombre: string;
}

export interface CertificadoApi {
  codigo: string;
  nombre: string;
  rubro: string;
  domicilio: string;
  tipo: string;
  estado_etiqueta: string;
  vigente: boolean;
  vence_el: string | null;
  url_verificacion: string;
  qr_svg: string;
}

export const ETIQUETA_SOLICITUD: Record<string, string> = {
  RECIBIDA: "Recibida",
  EN_REVISION: "En revisión",
  FALTA_DOCUMENTACION: "Falta documentación",
  APROBADA: "Aprobada",
  RECHAZADA: "Rechazada",
};

export const ETIQUETA_HABILITACION: Record<string, string> = {
  PROVISORIA: "Provisoria",
  CON_OBSERVACIONES: "Con observaciones",
  DEFINITIVA: "Definitiva",
  VENCIDA: "Vencida",
  CADUCADA: "Caducada",
  SIN_EFECTO: "Sin efecto",
};

/** Color del estado o de la alerta (bandeja y fichas). */
export function claseEstado(estado: string): string {
  if (["DEFINITIVA", "APROBADA"].includes(estado))
    return "bg-green-50 text-exito border-exito/30";
  if (["VENCIDA", "CADUCADA", "SIN_EFECTO", "RECHAZADA"].includes(estado))
    return "bg-red-50 text-error border-error/30";
  if (["CON_OBSERVACIONES", "FALTA_DOCUMENTACION"].includes(estado))
    return "bg-amber-50 text-amber-900 border-amber-300";
  return "bg-marca-50 text-marca-700 border-marca-100";
}

export function claseAlerta(alerta: string | null): string {
  if (alerta === "VENCIDA" || alerta === "SUBSANAR_VENCIDO")
    return "text-error font-medium";
  if (alerta === "POR_VENCER") return "text-amber-900 font-medium";
  if (alerta === "LISTA_DEFINITIVA") return "text-exito font-medium";
  return "text-suave";
}

/** Tamaño legible de un archivo. */
export function tamano(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".", ",")} MB`;
}

/** Ejemplo del decreto con datos de muestra, para ver la plantilla antes de guardarla. */
export function vistaPreviaDecreto(
  plantilla: string,
  valores: Record<string, string>,
): string {
  return plantilla.replace(/\{(\w+)\}/g, (todo, campo: string) =>
    campo in valores ? valores[campo]! : todo,
  );
}

/** Campos de texto del formulario de solicitud (público y carga manual). */
export const CAMPOS_SOLICITUD = [
  "titular_nombre",
  "titular_apellido",
  "dni",
  "razon_social",
  "nombre_fantasia",
  "calle",
  "numero",
  "nomenclatura_catastral",
  "rubro",
  "telefono",
  "email",
] as const;

export interface ArchivoCuerpo {
  documento_id: string;
  nombre_archivo: string;
  contenido_base64: string;
}

type Archivo = {
  name: string;
  size: number;
  arrayBuffer(): Promise<ArrayBuffer>;
};

function esArchivo(valor: unknown): valor is Archivo {
  return (
    typeof valor === "object" &&
    valor !== null &&
    "arrayBuffer" in valor &&
    "size" in valor
  );
}

/** Los archivos elegidos (campos `archivo:<id del papel>`), en base64. Los vacíos se ignoran. */
export async function archivosDesdeFormulario(
  datos: FormData,
): Promise<ArchivoCuerpo[]> {
  const salida: ArchivoCuerpo[] = [];
  for (const [clave, valor] of datos.entries()) {
    if (!clave.startsWith("archivo:") || !esArchivo(valor) || valor.size === 0)
      continue;
    salida.push({
      documento_id: clave.slice("archivo:".length),
      nombre_archivo: valor.name,
      contenido_base64: Buffer.from(await valor.arrayBuffer()).toString(
        "base64",
      ),
    });
  }
  return salida;
}

/** Cuerpo de la solicitud para la API, desde el formulario del navegador. */
export async function cuerpoSolicitud(
  datos: FormData,
): Promise<Record<string, unknown>> {
  const cuerpo: Record<string, unknown> = Object.fromEntries(
    CAMPOS_SOLICITUD.map((c) => [c, String(datos.get(c) ?? "").trim()]),
  );
  cuerpo.apodo = String(datos.get("apodo") ?? "");
  cuerpo.archivos = await archivosDesdeFormulario(datos);
  return cuerpo;
}

/**
 * Código de seguimiento del sistema anterior (suite-tarjeta): SOL-XXXX-XXXX. Acepta lo que tipea la
 * persona (minúsculas, sin guiones, con o sin «SOL»). Devuelve null si no tiene ese formato.
 */
export function codigoSolicitudAnterior(texto: string): string | null {
  let limpio = (texto ?? "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
  if (limpio.startsWith("SOL") && limpio.length === 11)
    limpio = limpio.slice(3);
  if (!/^[A-HJ-NP-TV-Z2-9]{8}$/.test(limpio)) return null;
  return `SOL-${limpio.slice(0, 4)}-${limpio.slice(4)}`;
}

/** Los archivos juntados por papel, en el orden en que llegaron: una solicitud unificada trae varios del mismo. */
export function porPapel(archivos: ArchivoSolicitudApi[]): [string, ArchivoSolicitudApi[]][] {
  const grupos = new Map<string, ArchivoSolicitudApi[]>();
  for (const a of archivos) grupos.set(a.documento, [...(grupos.get(a.documento) ?? []), a]);
  return [...grupos];
}
