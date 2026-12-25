import 'server-only';
import { cookies } from 'next/headers';

import { config } from './config';
import { COOKIE_SESION, abrirSesion } from './sesion';

export class ErrorApi extends Error {
  constructor(
    public readonly estado: number,
    mensaje: string,
    public readonly codigoError?: string,
  ) {
    super(mensaje);
  }
}

const MENSAJE_SIN_CONEXION =
  'No pudimos comunicarnos con el sistema. Intentá de nuevo en unos minutos.';

/** Se ve al guardar con la sesión vencida: el ingreso en otra pestaña vale también para esta. */
const MENSAJE_SESION_VENCIDA =
  'Tu sesión venció. Para no perder lo que escribiste, ingresá en otra pestaña y volvé a intentarlo acá.';

async function tokenActual(cookie: string): Promise<string | null> {
  const almacen = await cookies();
  const sesion = await abrirSesion(almacen.get(cookie)?.value, config.sessionSecret);
  return sesion?.accessToken ?? null;
}

/** Llama a la API desde el servidor de Next con el token de la sesión (la del municipio, salvo que se indique otra). */
export async function llamarApi<T>(
  ruta: string,
  init: RequestInit = {},
  conSesion = true,
  cookie = COOKIE_SESION,
): Promise<T> {
  const encabezados = new Headers(init.headers);
  encabezados.set('Accept', 'application/json');
  if (init.body) encabezados.set('Content-Type', 'application/json');
  if (conSesion) {
    const token = await tokenActual(cookie);
    if (!token) throw new ErrorApi(401, MENSAJE_SESION_VENCIDA);
    encabezados.set('Authorization', `Bearer ${token}`);
  }
  let respuesta: Response;
  try {
    respuesta = await fetch(`${config.apiUrl}${ruta}`, { ...init, headers: encabezados, cache: 'no-store' });
  } catch {
    throw new ErrorApi(503, MENSAJE_SIN_CONEXION);
  }
  if (conSesion && respuesta.status === 401) throw new ErrorApi(401, MENSAJE_SESION_VENCIDA);
  if (!respuesta.ok) {
    let mensaje = MENSAJE_SIN_CONEXION;
    let codigo: string | undefined;
    try {
      const cuerpo = (await respuesta.json()) as { mensaje?: string; codigo_error?: string };
      mensaje = cuerpo.mensaje ?? mensaje;
      codigo = cuerpo.codigo_error;
    } catch {
      // Respuesta sin JSON: se usa el mensaje genérico.
    }
    throw new ErrorApi(respuesta.status, mensaje, codigo);
  }
  if (respuesta.status === 204) return undefined as T; // sin contenido (por ejemplo, al quitar)
  return (await respuesta.json()) as T;
}

export interface SesionApi {
  id: string;
  nombre: string;
  email: string;
  roles: string[];
  permisos: string[];
}

export interface MunicipioApi {
  municipio_nombre?: string;
  municipio_provincia?: string;
}

export interface DocumentoRequeridoApi {
  id: string;
  nombre: string;
  descripcion: string;
  obligatorio: boolean;
  exige_vencimiento: boolean;
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface RubroApi {
  id: string;
  nombre: string;
}

export interface RubroConfigApi extends RubroApi {
  activo: boolean;
  actualizado_en: string;
  actualizado_por: string;
}

export interface RequisitosProveedorApi {
  documentos: {
    id: string;
    nombre: string;
    descripcion: string;
    obligatorio: boolean;
    exige_vencimiento: boolean;
  }[];
  rubros: RubroApi[];
  condiciones_iva: { valor: string; etiqueta: string }[];
  archivo_max_mb: number;
  tipos_archivo: string[];
}

export type EstadoProveedor = 'presentada' | 'observada' | 'inscripto' | 'rechazada' | 'suspendido';

export interface DatosProveedorApi {
  cuit: string;
  cuit_formateado: string;
  tipo_persona: 'humana' | 'juridica';
  razon_social: string;
  nombre_fantasia: string;
  domicilio_fiscal: string;
  localidad: string;
  provincia: string;
  codigo_postal: string;
  telefono: string;
  email: string;
  condicion_iva: string;
  condicion_iva_etiqueta: string;
  ingresos_brutos: string;
}

export interface ArchivoProveedorApi {
  id: string;
  documento_id: string;
  documento: string;
  nombre_archivo: string;
  tipo: string;
  tamano: number;
  vencimiento: string | null;
  subido_en: string;
}

export interface SeguimientoProveedorApi {
  estado: EstadoProveedor;
  estado_etiqueta: string;
  motivo: string;
  puede_corregir: boolean;
  presentada_en: string;
  actualizado_en: string;
  datos: DatosProveedorApi;
  rubros: RubroApi[];
  archivos: ArchivoProveedorApi[];
}

export interface ProveedorDetalleApi extends SeguimientoProveedorApi {
  id: string;
  pasos: { estado: EstadoProveedor; etiqueta: string; requiere_motivo: boolean }[];
}

export interface ProveedorResumenApi {
  id: string;
  cuit_formateado: string;
  razon_social: string;
  nombre_fantasia: string;
  estado: EstadoProveedor;
  estado_etiqueta: string;
  presentada_en: string;
  actualizado_en: string;
}

export interface ListadoProveedoresApi {
  proveedores: ProveedorResumenApi[];
  totales: Record<EstadoProveedor, number>;
}
