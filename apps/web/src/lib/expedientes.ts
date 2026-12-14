/** Tipos de la API de expedientes y funciones puras (se prueban sin servidor). */

export type EstadoExpediente = 'en_oficina' | 'en_pase' | 'archivado' | 'agregado';

export interface OficinaApi {
  codigo: string;
  nombre: string;
  /** Letra del número de expediente (sigla de la oficina). null: todavía no se cargó. */
  letra: string | null;
  activa: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface AccesoExpedientesApi {
  gestiona: boolean;
  /** Mesa de Entradas y administradores: ven todos los expedientes (solo lectura). */
  consulta_todo: boolean;
  participa: boolean;
  mis_oficinas: OficinaApi[];
  oficinas: OficinaApi[];
  archivo_max_mb: number;
  max_adjuntos: number;
  total_max_mb: number;
  tipos_archivo: string[];
  /** Hoy en Argentina (aaaa-mm-dd): el año de la numeración automática. */
  hoy: string;
  /** Número que recibiría la próxima carátula del año. Solo para Mesa de Entradas. */
  proximo_numero: number | null;
  /** Tipos de trámite activos (Compra…), para la carátula. */
  tipos_tramite: TipoTramiteApi[];
  /** Clave de firma de la persona y si la firma es obligatoria. */
  firma: FirmaApi;
}

export interface FirmaApi {
  tiene_clave: boolean;
  obligatoria: boolean;
  /** Bloqueada por intentos fallidos hasta esta hora (null: no está bloqueada). */
  bloqueada_hasta: string | null;
}

export interface ClaveFirmaApi {
  actor_id: string;
  nombre: string;
  email: string;
  bloqueada_hasta: string | null;
  actualizado_en: string;
}

export interface IntegridadApi {
  integro: boolean;
  problemas: string[];
  actuaciones: number;
}

export interface TipoTramiteApi {
  codigo: string;
  nombre: string;
  activo: boolean;
  /** Años que se conserva después de archivado. null: sin definir. */
  conservacion_anios?: number | null;
}

/** Hasta cuándo se conserva un expediente archivado. Nada se borra solo. */
export interface ConservacionApi {
  /** null: el plazo de su tipo no está definido. */
  anios: number | null;
  hasta: string | null;
  cumplido: boolean;
}

/** Plazo de la oficina que tiene el expediente, en días hábiles (lunes a viernes). */
export interface PlazoApi {
  dias: number;
  /** Fecha de vencimiento (aaaa-mm-dd). */
  vence: string;
  /** Días hábiles que quedan (0 = vence hoy). Si venció, los días hábiles de atraso. */
  restantes: number;
  vencido: boolean;
}

/** Recorrido del expediente según el flujo de su tipo de trámite. */
export interface FlujoExpedienteApi {
  tipo_codigo: string;
  tipo_nombre: string;
  version: number;
  paso_actual: number;
  pasos: { orden: number; oficina: string; tarea: string; estado: 'hecho' | 'actual' | 'pendiente' }[];
  /** Lo que pide el paso actual para dar el pase, cumplido o no. */
  requisitos: { clave: string; texto: string; cumplido: boolean }[];
  /** Oficina a la que va el pase cuando esté todo. null: es el último paso. */
  siguiente: string | null;
  siguiente_tarea: string | null;
  listo_para_pasar: boolean;
  /** Oficinas anteriores del flujo a las que se puede devolver. */
  devolver_a: string[];
  /** El paso pide la aprobación de la oficina que tiene el expediente y todavía no está. */
  falta_aprobacion_aqui: boolean;
  /** Plazo del paso actual. null: el paso no tiene plazo o el expediente no está en la oficina. */
  plazo: PlazoApi | null;
  /** Si el próximo pase depende de una decisión: cada camino posible (la oficina elige). */
  caminos?: CaminoApi[];
  /** El recorrido dibujado, para mostrarlo con el paso actual resaltado. */
  dibujo?: DibujoApi | null;
}

/** Un camino posible desde la oficina actual, según la respuesta de la decisión. */
export interface CaminoApi {
  /** Paso al que va. null: termina el recorrido. */
  paso: number | null;
  oficina: string | null;
  tarea: string | null;
  /** «¿Supera el monto? Sí» */
  respuestas: string;
  /** Lo que pide este camino está hecho. */
  listo: boolean;
}

export type ClaseCaja = 'inicio' | 'paso' | 'decision' | 'fin';

export interface CondicionApi {
  requisito: string;
  /** Solo en la aprobación: de qué oficina. */
  oficina?: string | null;
}

/** Una caja del recorrido dibujado. */
export interface NodoApi {
  orden: number;
  clase: ClaseCaja;
  /** En un paso: null = la oficina que inicia. */
  oficina: string | null;
  /** En una decisión, la pregunta. */
  tarea: string;
  requisitos: string[];
  condiciones: CondicionApi[];
  plazo_dias: number | null;
  x: number | null;
  y: number | null;
}

export interface FlechaApi {
  desde: number;
  hacia: number;
  /** La respuesta, en las flechas que salen de una decisión. */
  etiqueta: string;
}

export interface DibujoApi {
  nodos: NodoApi[];
  flechas: FlechaApi[];
}

/** Lo que se puede pedir en un paso (solo lo que el sistema comprueba solo). */
export interface OpcionRequisitoApi {
  clave: string;
  texto: string;
  lleva_oficina: boolean;
}

export interface RecorridosApi {
  /** Mesa de Entradas: crea tipos y edita los recorridos. */
  puede_editar: boolean;
  flujos: FlujoConfigApi[];
}

/** Tipo de trámite con su flujo vigente (para consultar en Expedientes → Flujos). */
export interface FlujoConfigApi {
  id: string;
  tipo: TipoTramiteApi;
  version: number;
  pasos: {
    orden: number;
    oficina: string | null;
    tarea: string;
    requisitos: string[];
    /** Días hábiles para hacer el paso. null: sin plazo. */
    plazo_dias: number | null;
  }[];
  dibujo: DibujoApi;
}

export interface NumeracionApi {
  anio: number;
  proximo: number;
}

export interface ExpedienteResumenApi {
  id: string;
  identificacion: string;
  numero: number;
  letra: string;
  anio: number;
  /** true: lo dio el sistema; false: número del sistema anterior. */
  numero_automatico: boolean;
  asunto: string;
  fecha_caratula: string;
  oficina_iniciadora: string;
  oficina_actual: string;
  estado: EstadoExpediente;
  estado_etiqueta: string;
  ultimo_folio: number;
  actualizado_en: string;
  /** Tipo de trámite. null: sin tipo (el pase es libre). */
  tipo_codigo: string | null;
  /** Plazo del paso en la oficina que lo tiene (solo en la bandeja y en la búsqueda). */
  plazo?: PlazoApi | null;
  archivado_en?: string | null;
  /** Solo de los archivados. */
  conservacion?: ConservacionApi | null;
  /** Reservado: lo ven Mesa de Entradas y las oficinas por las que pasó; la IA no lo procesa. */
  reservado?: boolean;
}

export interface PaseApi {
  id: string;
  actuacion_id: string;
  desde_oficina: string;
  hacia_oficina: string;
  enviado_en: string;
  enviado_por: string;
  recibido_en: string | null;
  recibido_por: string | null;
  anulado_en: string | null;
  anulado_por: string | null;
  motivo_anulacion: string;
  /** Devolución a una oficina anterior del flujo. */
  devolucion: boolean;
}

export interface BandejaApi {
  en_mi_oficina: ExpedienteResumenApi[];
  para_recibir: { expediente: ExpedienteResumenApi; pase: PaseApi }[];
  enviados: { expediente: ExpedienteResumenApi; pase: PaseApi }[];
}

export interface ResumenBandejaApi {
  participa: boolean;
  en_mi_oficina: number;
  para_recibir: number;
  /** En mis oficinas, con el plazo del paso vencido. */
  vencidos: number;
}

export interface AdjuntoApi {
  id: string;
  nombre_archivo: string;
  tipo: string;
  tamano: number;
}

export interface ActuacionApi {
  id: string;
  orden: number;
  tipo: 'nota' | 'pase' | 'archivo' | 'desarchivo' | 'aprobacion' | 'devolucion';
  tipo_etiqueta: string;
  oficina_codigo: string;
  texto: string;
  fojas: number;
  folio_desde: number | null;
  folio_hasta: number | null;
  autor_nombre: string;
  creada_en: string;
  adjuntos: AdjuntoApi[];
  /** Firmada electrónicamente con la clave de firma de su autor. */
  firmada: boolean;
  /** Huella SHA-256 encadenada (integridad). */
  huella: string | null;
  /** Texto con formato (null: texto plano, se muestra `texto`). */
  bloques?: BloqueApi[] | null;
  /** El mismo formato en HTML armado por el sistema. */
  formato?: string | null;
}

export interface TramoApi {
  texto: string;
  negrita: boolean;
  cursiva: boolean;
  subrayado: boolean;
}

export interface BloqueApi {
  alineacion: 'izquierda' | 'centro' | 'derecha' | 'justificado';
  sangria: boolean;
  lista: 'viñetas' | 'numerada' | null;
  numero: number;
  tramos: TramoApi[];
}

export interface VinculoApi {
  id: string;
  expediente_id: string;
  identificacion: string;
  asunto: string;
  /** vinculo: relacionado; agregado_aqui: se agregó a este; agregado_a: este se agregó a aquel. */
  sentido: 'vinculo' | 'agregado_aqui' | 'agregado_a';
  motivo: string;
  creado_en: string;
  creado_por: string;
}

export interface DetalleExpedienteApi {
  expediente: ExpedienteResumenApi;
  /** Si es reservado: motivo, quién y desde cuándo. */
  reserva: { motivo: string; por: string; desde: string } | null;
  fojas_iniciales: number;
  creado_por: string;
  creado_en: string;
  actuaciones: ActuacionApi[];
  pases: PaseApi[];
  pase_pendiente: PaseApi | null;
  acciones: {
    actuar: boolean;
    recibir: boolean;
    anular_pase: boolean;
    desarchivar: boolean;
    /** Sin tipo de trámite: se le puede dar uno. */
    asignar_tipo: boolean;
    /** Con flujo: se puede devolver a una oficina anterior. */
    devolver: boolean;
    /** Vincular con otro expediente: la oficina que lo tiene o Mesa de Entradas. */
    vincular: boolean;
    /** Agregar (unir) otro expediente que está en la misma oficina. */
    agregar: boolean;
    /** Mesa de Entradas separa este expediente agregado. */
    desagregar: boolean;
  };
  /** Expedientes relacionados que la persona puede ver. */
  vinculos: VinculoApi[];
  flujo: FlujoExpedienteApi | null;
}

export interface IntegranteApi {
  id: string;
  oficina_codigo: string;
  email: string;
  nombre: string;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

/** «fs. 3» o «fs. 3 a 5»; vacío si la actuación no ocupa fojas (archivo, desarchivo). */
export function folios(desde: number | null, hasta: number | null): string {
  if (desde === null || hasta === null) return '';
  return desde === hasta ? `fs. ${desde}` : `fs. ${desde} a ${hasta}`;
}

/** Nombre de la oficina por su código; si no está en la lista, el código. */
export function nombreOficina(oficinas: { codigo: string; nombre: string }[], codigo: string): string {
  return oficinas.find((o) => o.codigo === codigo)?.nombre ?? codigo;
}

/** 1536 → «1,5 KB». */
export function tamanoLegible(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${kb.toLocaleString('es-AR', { maximumFractionDigits: 1 })} KB`;
  return `${(kb / 1024).toLocaleString('es-AR', { maximumFractionDigits: 1 })} MB`;
}

type Archivo = { name: string; size: number; arrayBuffer(): Promise<ArrayBuffer> };

function esArchivo(valor: unknown): valor is Archivo {
  return typeof valor === 'object' && valor !== null && 'arrayBuffer' in valor && 'size' in valor;
}

export interface ArchivoCuerpo {
  nombre_archivo: string;
  contenido_base64: string;
}

/**
 * Archivos elegidos en el formulario (campo `archivos`) → lista para la API, en base64.
 * Controla cantidad y tamaño antes de enviar; la API vuelve a controlar todo.
 */
export async function archivosDesdeFormulario(
  datos: FormData,
  limites: { maxArchivos: number; maxMb: number; totalMb: number },
): Promise<{ ok: true; archivos: ArchivoCuerpo[] } | { ok: false; mensaje: string }> {
  const elegidos = datos.getAll('archivos').filter((v): v is Archivo & File => esArchivo(v) && v.size > 0);
  if (elegidos.length > limites.maxArchivos) {
    return { ok: false, mensaje: `Se pueden adjuntar hasta ${limites.maxArchivos} archivos por actuación.` };
  }
  let total = 0;
  for (const a of elegidos) {
    if (a.size > limites.maxMb * 1024 * 1024) {
      return { ok: false, mensaje: `${a.name}: el archivo supera ${limites.maxMb} MB.` };
    }
    total += a.size;
  }
  if (total > limites.totalMb * 1024 * 1024) {
    return { ok: false, mensaje: `Entre todos los archivos no pueden superar ${limites.totalMb} MB.` };
  }
  const archivos: ArchivoCuerpo[] = [];
  for (const a of elegidos) {
    archivos.push({
      nombre_archivo: a.name,
      contenido_base64: Buffer.from(await a.arrayBuffer()).toString('base64'),
    });
  }
  return { ok: true, archivos };
}

/** Fojas escritas por la persona: entero de 1 a 500, o null. */
export function leerFojas(valor: string, minimo = 1): number | null {
  const limpio = valor.trim();
  if (!/^\d{1,4}$/.test(limpio)) return null;
  const n = Number(limpio);
  return n >= minimo && n <= 500 ? n : null;
}
