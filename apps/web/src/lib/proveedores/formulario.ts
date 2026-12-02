/**
 * Convierte el formulario de inscripción (FormData del navegador) en el cuerpo que espera la API.
 * Los archivos viajan en base64. Lógica pura: se prueba sin servidor.
 */

export interface ArchivoCuerpo {
  documento_id: string;
  nombre_archivo: string;
  contenido_base64: string;
  vencimiento: string | null;
}

export interface CuerpoInscripcion {
  cuit: string;
  razon_social: string;
  nombre_fantasia: string;
  domicilio_fiscal: string;
  localidad: string;
  provincia: string;
  codigo_postal: string;
  telefono: string;
  email: string;
  condicion_iva: string;
  ingresos_brutos: string;
  rubros: string[];
  archivos: ArchivoCuerpo[];
}

export const CAMPOS_TEXTO = [
  'cuit',
  'razon_social',
  'nombre_fantasia',
  'domicilio_fiscal',
  'localidad',
  'provincia',
  'codigo_postal',
  'telefono',
  'email',
  'condicion_iva',
  'ingresos_brutos',
] as const;

type Archivo = { name: string; size: number; arrayBuffer(): Promise<ArrayBuffer> };

function esArchivo(valor: unknown): valor is Archivo {
  return typeof valor === 'object' && valor !== null && 'arrayBuffer' in valor && 'size' in valor;
}

export async function cuerpoDesdeFormulario(datos: FormData): Promise<CuerpoInscripcion> {
  const texto = (campo: string) => String(datos.get(campo) ?? '');
  const archivos: ArchivoCuerpo[] = [];
  for (const [clave, valor] of datos.entries()) {
    if (!clave.startsWith('archivo:') || !esArchivo(valor) || valor.size === 0) continue;
    const documentoId = clave.slice('archivo:'.length);
    const vencimiento = texto(`vencimiento:${documentoId}`);
    archivos.push({
      documento_id: documentoId,
      nombre_archivo: valor.name,
      contenido_base64: Buffer.from(await valor.arrayBuffer()).toString('base64'),
      vencimiento: vencimiento || null,
    });
  }
  const cuerpo = Object.fromEntries(CAMPOS_TEXTO.map((c) => [c, texto(c)])) as Record<
    (typeof CAMPOS_TEXTO)[number],
    string
  >;
  return {
    ...cuerpo,
    rubros: datos.getAll('rubros').map(String),
    archivos,
  };
}
