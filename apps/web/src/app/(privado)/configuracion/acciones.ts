'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi, type DocumentoRequeridoApi, type RubroConfigApi } from '@/lib/api';

export interface EstadoDocumento {
  ok: boolean;
  mensaje: string;
}

/** Crea (sin `id`) o modifica (con `id`) un documento exigido a los proveedores. */
export async function guardarDocumentoRequerido(
  _anterior: EstadoDocumento | null,
  datos: FormData,
): Promise<EstadoDocumento> {
  const id = String(datos.get('id') ?? '');
  const nombre = String(datos.get('nombre') ?? '').trim();
  if (nombre.length < 3) {
    return { ok: false, mensaje: 'El nombre del documento debe tener al menos 3 caracteres.' };
  }
  const cuerpo = {
    nombre,
    descripcion: String(datos.get('descripcion') ?? ''),
    obligatorio: datos.get('obligatorio') === 'on',
    exige_vencimiento: datos.get('exige_vencimiento') === 'on',
    activo: id ? datos.get('activo') === 'on' : true,
  };
  try {
    const ruta = '/api/v1/proveedores/documentos-requeridos';
    const doc = await llamarApi<DocumentoRequeridoApi>(id ? `${ruta}/${encodeURIComponent(id)}` : ruta, {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(cuerpo),
    });
    revalidatePath('/configuracion');
    return { ok: true, mensaje: `Se guardó «${doc.nombre}».` };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar el documento.';
    return { ok: false, mensaje };
  }
}

/** Crea (sin `id`) o modifica (con `id`) un rubro del registro de proveedores. */
export async function guardarRubro(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const id = String(datos.get('id') ?? '');
  const nombre = String(datos.get('nombre') ?? '').trim();
  if (nombre.length < 3) return { ok: false, mensaje: 'El nombre del rubro debe tener al menos 3 caracteres.' };
  try {
    const ruta = '/api/v1/proveedores/rubros';
    const r = await llamarApi<RubroConfigApi>(id ? `${ruta}/${encodeURIComponent(id)}` : ruta, {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify({ nombre, activo: id ? datos.get('activo') === 'on' : true }),
    });
    revalidatePath('/configuracion');
    return { ok: true, mensaje: `Se guardó el rubro «${r.nombre}».` };
  } catch (error) {
    return { ok: false, mensaje: error instanceof ErrorApi ? error.message : 'No pudimos guardar el rubro.' };
  }
}

/** Guarda la configuración del asistente de IA (solo administradores; la API lo controla). */
export async function guardarAsistente(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const dias = String(datos.get('dias_parado') ?? '').trim();
  const numeroDias = dias ? Number(dias) : null;
  if (numeroDias !== null && (!Number.isInteger(numeroDias) || numeroDias < 1 || numeroDias > 365)) {
    return { ok: false, mensaje: 'Los días para avisar van de 1 a 365, o vacío para no avisar.' };
  }
  const cuerpo = {
    activo: datos.get('activo') === 'on',
    oficinas: datos.getAll('oficinas').map(String),
    tope_mensual_usd: String(datos.get('tope_mensual_usd') ?? '').trim(),
    precio_entrada_usd: String(datos.get('precio_entrada_usd') ?? '').trim(),
    precio_salida_usd: String(datos.get('precio_salida_usd') ?? '').trim(),
    dias_parado: numeroDias,
    leer_adjuntos: datos.get('leer_adjuntos') === 'on',
  };
  try {
    await llamarApi('/api/v1/asistente/configuracion', { method: 'PUT', body: JSON.stringify(cuerpo) });
    revalidatePath('/configuracion');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: 'Se guardó la configuración del asistente.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar la configuración del asistente.';
    return { ok: false, mensaje };
  }
}

export async function guardarModeloTexto(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const clave = String(datos.get('clave') ?? '');
  if (!/^[a-z_]{1,30}$/.test(clave)) return { ok: false, mensaje: 'El modelo no existe.' };
  const texto = String(datos.get('texto') ?? '');
  try {
    await llamarApi(`/api/v1/asistente/modelos/${clave}`, { method: 'PUT', body: JSON.stringify({ texto }) });
    revalidatePath('/configuracion');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: 'Se guardó el modelo.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar el modelo.';
    return { ok: false, mensaje };
  }
}

/** Crea (sin `clave`) o modifica (con `clave`) un modelo de la biblioteca de notas. */
export async function guardarModeloNota(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const clave = String(datos.get('clave') ?? '');
  if (clave && !/^[a-z0-9_]{1,30}$/.test(clave)) return { ok: false, mensaje: 'El modelo no existe.' };
  const titulo = String(datos.get('titulo') ?? '').trim();
  const texto = String(datos.get('texto') ?? '');
  const formato = String(datos.get('formato') ?? '') || null;
  if (!titulo) return { ok: false, mensaje: 'Escribí el nombre del modelo.' };
  if (!texto.trim()) return { ok: false, mensaje: 'Escribí el texto del modelo.' };
  try {
    await llamarApi(clave ? `/api/v1/asistente/modelos/${clave}` : '/api/v1/asistente/modelos', {
      method: clave ? 'PUT' : 'POST',
      body: JSON.stringify({
        titulo,
        texto,
        formato,
        cuando: {
          inicio: datos.get('inicio') === 'on',
          tipo_codigo: String(datos.get('tipo_codigo') ?? '') || null,
          oficina_codigo: String(datos.get('oficina_codigo') ?? '') || null,
          palabras: String(datos.get('palabras') ?? '').slice(0, 300) || null,
        },
      }),
    });
    revalidatePath('/configuracion');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: clave ? 'Se guardó el modelo.' : 'Se agregó el modelo.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar el modelo.';
    return { ok: false, mensaje };
  }
}

export async function borrarModeloNota(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const clave = String(datos.get('clave') ?? '');
  if (!/^[a-z0-9_]{1,30}$/.test(clave)) return { ok: false, mensaje: 'El modelo no existe.' };
  try {
    await llamarApi(`/api/v1/asistente/modelos/${clave}`, { method: 'DELETE' });
    revalidatePath('/configuracion');
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: 'Se borró el modelo.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos borrar el modelo.';
    return { ok: false, mensaje };
  }
}

const LOGOS = ['notas', 'decretos'];

/** Sube (o reemplaza) un logo del membrete: «notas» o «decretos». */
export async function subirLogo(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const clave = String(datos.get('clave') ?? '');
  if (!LOGOS.includes(clave)) return { ok: false, mensaje: 'Ese logo no existe.' };
  const archivo = datos.get('imagen');
  if (!(archivo instanceof File) || archivo.size === 0) return { ok: false, mensaje: 'Elegí una imagen PNG o JPG.' };
  if (archivo.size > 2 * 1024 * 1024) return { ok: false, mensaje: 'La imagen puede pesar hasta 2 MB.' };
  try {
    const contenido_base64 = Buffer.from(await archivo.arrayBuffer()).toString('base64');
    await llamarApi(`/api/v1/expedientes-config/membrete/${clave}`, {
      method: 'PUT',
      body: JSON.stringify({ contenido_base64 }),
    });
    revalidatePath('/configuracion');
    return { ok: true, mensaje: 'Se guardó el logo.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos guardar el logo.';
    return { ok: false, mensaje };
  }
}

export async function quitarLogo(_anterior: EstadoDocumento | null, datos: FormData): Promise<EstadoDocumento> {
  const clave = String(datos.get('clave') ?? '');
  if (!LOGOS.includes(clave)) return { ok: false, mensaje: 'Ese logo no existe.' };
  try {
    await llamarApi(`/api/v1/expedientes-config/membrete/${clave}`, { method: 'DELETE' });
    revalidatePath('/configuracion');
    return { ok: true, mensaje: 'Se quitó el logo.' };
  } catch (error) {
    const mensaje = error instanceof ErrorApi ? error.message : 'No pudimos quitar el logo.';
    return { ok: false, mensaje };
  }
}
