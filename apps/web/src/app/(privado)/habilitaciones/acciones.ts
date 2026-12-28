'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { SolicitudFilaApi } from '@/lib/habilitaciones';
import type { EstadoAccion } from '@/lib/presupuesto';

const API = '/api/v1/habilitaciones';
const MAX_ARCHIVO = 10 * 1024 * 1024;

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

const id = (datos: FormData, campo: string) => encodeURIComponent(texto(datos, campo));
const marcado = (datos: FormData, campo: string) => datos.get(campo) === 'on' || datos.get(campo) === 'true';

async function ejecutar(ruta: string, metodo: string, cuerpo: unknown, exito: string, generico: string): Promise<EstadoAccion> {
  try {
    await llamarApi(ruta, { method: metodo, body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo) });
    revalidatePath('/habilitaciones', 'layout');
    revalidatePath('/comercio', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

// --- Solicitudes -------------------------------------------------------------------------------

export interface FiltrosSolicitudes {
  estado: string | null;
  q: string;
  mias: boolean;
}

/** El texto va en el cuerpo y no en la dirección: puede ser un nombre o un DNI. */
export async function buscarSolicitudes(
  filtros: FiltrosSolicitudes,
): Promise<{ ok: true; datos: SolicitudFilaApi[] } | { ok: false; mensaje: string }> {
  try {
    const datos = await llamarApi<SolicitudFilaApi[]>(`${API}/solicitudes/buscar`, {
      method: 'POST',
      body: JSON.stringify(filtros),
    });
    return { ok: true, datos };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos cargar las solicitudes.' };
  }
}

export async function tomarSolicitud(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/tomar`,
    'POST',
    undefined,
    'Tomaste la solicitud.',
    'No pudimos tomar la solicitud.',
  );
}

export async function unificarSolicitudes(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/unificar`,
    'POST',
    { repetidas: datos.getAll('repetida').map(String) },
    'Las solicitudes quedaron unificadas.',
    'No pudimos unificar las solicitudes.',
  );
}

export async function revisarCorreo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const mostrar = datos.get('mostrar') === 'si';
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/correo`,
    'POST',
    { mostrar },
    mostrar ? 'Ahora se ve en Mi cuenta.' : 'Ya no se ve en Mi cuenta.',
    'No pudimos guardar la revisión.',
  );
}

export async function separarSolicitud(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/separar`,
    'POST',
    undefined,
    'La solicitud volvió a la bandeja.',
    'No pudimos separar la solicitud.',
  );
}

const MENSAJE_ESTADO: Record<string, string> = {
  EN_REVISION: 'La solicitud pasó a revisión.',
  FALTA_DOCUMENTACION: 'Se le pidió la documentación al titular por correo.',
  APROBADA: 'Solicitud aprobada. Ya podés emitir la habilitación provisoria.',
  RECHAZADA: 'Solicitud rechazada. Se le avisó al titular por correo.',
};

export async function cambiarEstadoSolicitud(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const estado = texto(datos, 'estado');
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/estado`,
    'POST',
    { estado, motivo: texto(datos, 'observacion') },
    MENSAJE_ESTADO[estado] ?? 'Cambio guardado.',
    'No pudimos cambiar el estado.',
  );
}

export async function emitirProvisoria(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/solicitudes/${id(datos, 'solicitud')}/provisoria`,
    'POST',
    undefined,
    'Habilitación provisoria emitida. Se le avisó al titular con el código.',
    'No pudimos emitir la provisoria.',
  );
}

// --- Habilitación ------------------------------------------------------------------------------

export async function prorrogar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos, 'habilitacion')}/prorroga`,
    'POST',
    { motivo: texto(datos, 'observacion') },
    'Provisoria prorrogada.',
    'No pudimos prorrogar.',
  );
}

export async function registrarInspeccion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const acta = datos.get('acta');
  let actaBase64: string | null = null;
  let actaNombre = '';
  if (acta instanceof File && acta.size > 0) {
    if (acta.size > MAX_ARCHIVO) return { ok: false, mensaje: `«${acta.name}» supera 10 MB.` };
    actaBase64 = Buffer.from(await acta.arrayBuffer()).toString('base64');
    actaNombre = acta.name;
  }
  const conforme = texto(datos, 'resultado') === 'conforme';
  return ejecutar(
    `${API}/${id(datos, 'habilitacion')}/inspecciones`,
    'POST',
    {
      fecha: texto(datos, 'fecha'),
      inspector: texto(datos, 'inspector'),
      conforme,
      observaciones: texto(datos, 'observacion'),
      acta_nombre: actaNombre,
      acta_base64: actaBase64,
    },
    conforme ? 'Inspección conforme registrada.' : 'Inspección con observaciones registrada: corre el plazo para subsanar.',
    'No pudimos registrar la inspección.',
  );
}

export async function otorgarDefinitiva(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos, 'habilitacion')}/definitiva`,
    'POST',
    undefined,
    'Habilitación definitiva otorgada. Falta registrar el decreto.',
    'No pudimos otorgar la definitiva.',
  );
}

export async function registrarDecreto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const numero = Number(texto(datos, 'numero'));
  if (!Number.isInteger(numero) || numero < 1) return { ok: false, mensaje: 'Escribí el número del decreto.' };
  return ejecutar(
    `${API}/${id(datos, 'habilitacion')}/decretos`,
    'POST',
    {
      numero,
      fecha: texto(datos, 'fecha'),
      firmante: texto(datos, 'firmante'),
      deja_sin_efecto_id: texto(datos, 'deja_sin_efecto') || null,
    },
    'Decreto registrado.',
    'No pudimos registrar el decreto.',
  );
}

export async function darDeBaja(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const numero = Number(texto(datos, 'numero'));
  if (!Number.isInteger(numero) || numero < 1) return { ok: false, mensaje: 'Escribí el número del decreto de baja.' };
  return ejecutar(
    `${API}/${id(datos, 'habilitacion')}/baja`,
    'POST',
    { motivo: texto(datos, 'observacion'), numero, fecha: texto(datos, 'fecha'), firmante: texto(datos, 'firmante') },
    'Habilitación dada de baja. Se le avisó al titular por correo.',
    'No pudimos dar de baja la habilitación.',
  );
}

// --- Configuración -----------------------------------------------------------------------------

const ENTEROS = [
  'provisoria_dias',
  'prorroga_dias',
  'max_prorrogas',
  'dias_subsanar',
  'definitiva_vigencia_dias',
  'aviso_previo_dias',
] as const;
const SI_NO = ['permite_prorroga', 'al_vencer_caduca', 'inspeccion_obligatoria', 'definitiva_vence'] as const;

export async function guardarConfiguracion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const parametros: Record<string, number | boolean> = {};
  for (const c of ENTEROS) {
    const n = Number(texto(datos, c) || '0');
    if (!Number.isInteger(n)) return { ok: false, mensaje: 'Los plazos van en días, sin decimales.' };
    parametros[c] = n;
  }
  for (const c of SI_NO) parametros[c] = marcado(datos, c);
  return ejecutar(
    `${API}/configuracion`,
    'PUT',
    {
      oficina_comercio: texto(datos, 'oficina_comercio'),
      oficinas_consulta: datos.getAll('oficinas_consulta').map(String),
      parametros,
      plantilla_decreto: String(datos.get('plantilla_decreto') ?? ''),
      firmante: texto(datos, 'firmante'),
    },
    'Configuración guardada.',
    'No pudimos guardar la configuración.',
  );
}

export async function importarCalles(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  try {
    const r = await llamarApi<{ agregadas: number; repetidas: number }>(`${API}/calles/importar`, {
      method: 'POST',
      body: JSON.stringify({ texto: String(datos.get('texto') ?? '') }),
    });
    revalidatePath('/habilitaciones', 'layout');
    return {
      ok: true,
      mensaje: `Se agregaron ${r.agregadas} calle(s).${r.repetidas ? ` ${r.repetidas} ya estaban en la lista.` : ''}`,
    };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos importar las calles.' };
  }
}

export async function guardarRubro(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const rubro = texto(datos, 'rubro');
  return ejecutar(
    rubro ? `${API}/rubros/${encodeURIComponent(rubro)}` : `${API}/rubros`,
    rubro ? 'PUT' : 'POST',
    { nombre: texto(datos, 'nombre'), activo: rubro ? marcado(datos, 'activo') : true },
    rubro ? 'Rubro modificado.' : 'Rubro agregado.',
    'No pudimos guardar el rubro.',
  );
}

export async function guardarRequisito(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const rubro = id(datos, 'rubro');
  const requisito = texto(datos, 'requisito');
  return ejecutar(
    requisito ? `${API}/rubros/${rubro}/requisitos/${encodeURIComponent(requisito)}` : `${API}/rubros/${rubro}/requisitos`,
    requisito ? 'PUT' : 'POST',
    { texto: texto(datos, 'texto'), activo: requisito ? marcado(datos, 'activo') : true },
    requisito ? 'Requisito modificado.' : 'Requisito agregado.',
    'No pudimos guardar el requisito.',
  );
}

export async function guardarDocumento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const documento = texto(datos, 'documento');
  return ejecutar(
    documento ? `${API}/documentos/${encodeURIComponent(documento)}` : `${API}/documentos`,
    documento ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      descripcion: texto(datos, 'descripcion'),
      obligatorio: marcado(datos, 'obligatorio'),
      activo: documento ? marcado(datos, 'activo') : true,
      orden: Number(texto(datos, 'orden') || '0'),
    },
    documento ? 'Papel modificado.' : 'Papel agregado.',
    'No pudimos guardar el papel.',
  );
}
