'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';

import { ErrorApi, llamarApi } from '@/lib/api';
import {
  archivosDesdeFormulario,
  leerFojas,
  type AccesoExpedientesApi,
  type ExpedienteResumenApi,
  type IntegridadApi,
} from '@/lib/expedientes';
import type { EstadoAccion } from '@/lib/presupuesto';

import { registrarResultado } from './[id]/asistente-acciones';

const API = '/api/v1/expedientes';
const CONFIG = '/api/v1/expedientes-config';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

function fallo(error: unknown, generico: string): EstadoAccion {
  return { ok: false, mensaje: error instanceof ErrorApi ? error.message : generico };
}

async function ejecutar(ruta: string, init: RequestInit, exito: string, generico: string): Promise<EstadoAccion> {
  try {
    await llamarApi(ruta, init);
    revalidatePath('/expedientes', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return fallo(e, generico);
  }
}

/** Si el texto partió de un borrador del asistente, registra cómo quedó (tal cual o con cambios). */
async function conBorrador(datos: FormData, r: EstadoAccion): Promise<EstadoAccion> {
  const sugerencia = texto(datos, 'sugerencia_id');
  if (r.ok && sugerencia) await registrarResultado(sugerencia, texto(datos, 'texto'));
  return r;
}

/** Clave de firma escrita en la acción (vacía: sin firma). No se guarda en ningún lado. */
const clave = (datos: FormData) => String(datos.get('clave_firma') ?? '') || null;

const post = (cuerpo: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(cuerpo) });
const put = (cuerpo: unknown): RequestInit => ({ method: 'PUT', body: JSON.stringify(cuerpo) });
const id = (datos: FormData) => encodeURIComponent(texto(datos, 'id'));

// --- Carátula ---------------------------------------------------------------------------------

export async function caratular(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const comunes = {
    letra: texto(datos, 'letra'),
    asunto: texto(datos, 'asunto'),
    oficina_iniciadora: texto(datos, 'oficina_iniciadora'),
    tipo: texto(datos, 'tipo') || null,
  };
  let cuerpo: Record<string, unknown> = { ...comunes, fojas_iniciales: 0 };
  if (texto(datos, 'anterior') === 'si') {
    // Expediente que viene del sistema anterior: se carga con su número, año, fecha y fojas.
    const numero = Number(texto(datos, 'numero'));
    const anio = Number(texto(datos, 'anio'));
    const fojas = leerFojas(texto(datos, 'fojas_iniciales') || '0', 0);
    if (!Number.isInteger(numero) || numero < 1) return { ok: false, mensaje: 'Escribí el número del expediente.' };
    if (!Number.isInteger(anio)) return { ok: false, mensaje: 'Escribí el año del expediente.' };
    if (fojas === null) return { ok: false, mensaje: 'Las fojas que ya tiene en papel van de 0 a 500.' };
    cuerpo = { ...comunes, numero, anio, fecha_caratula: texto(datos, 'fecha_caratula'), fojas_iniciales: fojas };
  }
  let creado: ExpedienteResumenApi;
  try {
    creado = await llamarApi<ExpedienteResumenApi>(API, post(cuerpo));
  } catch (e) {
    return fallo(e, 'No pudimos registrar la carátula.');
  }
  revalidatePath('/expedientes', 'layout');
  redirect(`/expedientes/${creado.id}?aviso=caratulado`);
}

// --- Actuaciones, pases y archivo -------------------------------------------------------------

export async function agregarActuacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const fojas = leerFojas(texto(datos, 'fojas'));
  if (fojas === null) return { ok: false, mensaje: 'Las fojas de una actuación van de 1 a 500.' };
  let acceso: AccesoExpedientesApi;
  try {
    acceso = await llamarApi<AccesoExpedientesApi>(`${API}/acceso`);
  } catch (e) {
    return fallo(e, 'No pudimos guardar la actuación.');
  }
  const archivos = await archivosDesdeFormulario(datos, {
    maxArchivos: acceso.max_adjuntos,
    maxMb: acceso.archivo_max_mb,
    totalMb: acceso.total_max_mb,
  });
  if (!archivos.ok) return archivos;
  return conBorrador(
    datos,
    await ejecutar(
      `${API}/${id(datos)}/actuaciones`,
      post({
        texto: texto(datos, 'texto'),
        // Formato del editor (negrita, alineación, sangría, listas); el servidor lo vuelve a leer.
        formato: texto(datos, 'formato') || null,
        fojas,
        archivos: archivos.archivos,
        aprobacion: texto(datos, 'aprobacion') === 'si',
        clave_firma: clave(datos),
      }),
      'Se agregó la actuación al expediente.',
      'No pudimos guardar la actuación.',
    ),
  );
}

export async function darPase(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const fojas = leerFojas(texto(datos, 'fojas'));
  if (fojas === null) return { ok: false, mensaje: 'Las fojas de la providencia van de 1 a 500.' };
  // Con una decisión en el recorrido, el valor es «oficina|paso» (la rama elegida).
  const [destino, paso] = texto(datos, 'hacia_oficina').split('|');
  if (!destino) return { ok: false, mensaje: 'Elegí la oficina de destino.' };
  const pasoDestino = paso ? Number(paso) : null;
  return conBorrador(
    datos,
    await ejecutar(
      `${API}/${id(datos)}/pases`,
      post({
        hacia_oficina: destino,
        paso_destino: pasoDestino,
        texto: texto(datos, 'texto'),
        fojas,
        clave_firma: clave(datos),
      }),
      'Se dio el pase. La oficina de destino tiene que recibirlo.',
      'No pudimos dar el pase.',
    ),
  );
}

export async function devolver(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const fojas = leerFojas(texto(datos, 'fojas'));
  if (fojas === null) return { ok: false, mensaje: 'Las fojas de la devolución van de 1 a 500.' };
  const destino = texto(datos, 'hacia_oficina');
  if (!destino) return { ok: false, mensaje: 'Elegí la oficina a la que lo devolvés.' };
  return ejecutar(
    `${API}/${id(datos)}/devoluciones`,
    post({ hacia_oficina: destino, motivo: texto(datos, 'motivo'), fojas, clave_firma: clave(datos) }),
    'Se devolvió el expediente. La oficina tiene que recibirlo.',
    'No pudimos devolver el expediente.',
  );
}

export async function asignarTipo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const tipo = texto(datos, 'tipo');
  if (!tipo) return { ok: false, mensaje: 'Elegí el tipo de trámite.' };
  return ejecutar(
    `${API}/${id(datos)}/tipo`,
    put({ tipo }),
    'Listo: el expediente sigue ahora el recorrido de ese trámite.',
    'No pudimos asignar el tipo de trámite.',
  );
}

export async function recibir(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/pases/${encodeURIComponent(texto(datos, 'pase'))}/recibir`,
    { method: 'POST' },
    'Recibiste el expediente: ya está en tu oficina.',
    'No pudimos registrar la recepción.',
  );
}

export async function anularPase(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/pases/${encodeURIComponent(texto(datos, 'pase'))}/anular`,
    post({ motivo: texto(datos, 'observacion') }),
    'Se anuló el pase: el expediente volvió a la oficina que lo había pasado.',
    'No pudimos anular el pase.',
  );
}

export async function archivar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/archivar`,
    post({ motivo: texto(datos, 'observacion'), clave_firma: clave(datos) }),
    'El expediente quedó archivado.',
    'No pudimos archivar el expediente.',
  );
}

export async function desarchivar(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/desarchivar`,
    post({ motivo: texto(datos, 'observacion'), clave_firma: clave(datos) }),
    'El expediente se desarchivó y volvió a su oficina.',
    'No pudimos desarchivar el expediente.',
  );
}

// --- Oficinas e integrantes (Mesa de Entradas) ------------------------------------------------

export async function crearOficina(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${CONFIG}/oficinas`,
    post({ codigo: texto(datos, 'codigo'), nombre: texto(datos, 'nombre'), letra: texto(datos, 'letra') }),
    'Se agregó la oficina.',
    'No pudimos agregar la oficina.',
  );
}

export async function actualizarOficina(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const activa = texto(datos, 'activa') === 'si';
  return ejecutar(
    `${CONFIG}/oficinas/${encodeURIComponent(texto(datos, 'codigo'))}`,
    put({ nombre: texto(datos, 'nombre'), activa, letra: texto(datos, 'letra') }),
    activa ? 'Se guardó la oficina.' : 'La oficina quedó desactivada.',
    'No pudimos guardar la oficina.',
  );
}

export async function agregarIntegrante(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${CONFIG}/integrantes`,
    post({
      oficina_codigo: texto(datos, 'oficina_codigo'),
      email: texto(datos, 'email'),
      nombre: texto(datos, 'nombre'),
    }),
    'Se agregó a la persona a la oficina.',
    'No pudimos agregar a la persona.',
  );
}

export async function actualizarIntegrante(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const activo = texto(datos, 'activo') === 'si';
  return ejecutar(
    `${CONFIG}/integrantes/${id(datos)}`,
    put({ nombre: texto(datos, 'nombre'), activo }),
    activo ? 'Se guardaron los datos.' : 'La persona dejó de integrar la oficina.',
    'No pudimos guardar los datos.',
  );
}

// --- Numeración (Mesa de Entradas) ------------------------------------------------------------

export async function fijarNumeracion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const proximo = Number(texto(datos, 'proximo'));
  if (!Number.isInteger(proximo) || proximo < 1) return { ok: false, mensaje: 'Escribí el próximo número.' };
  return ejecutar(
    `${CONFIG}/numeracion`,
    put({ anio: Number(texto(datos, 'anio')), proximo }),
    'Se guardó el próximo número de expediente.',
    'No pudimos guardar el número.',
  );
}

// --- Firma e integridad ------------------------------------------------------------------------

export async function verificarIntegridad(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  try {
    const r = await llamarApi<IntegridadApi>(`${API}/${id(datos)}/integridad`);
    return r.integro
      ? {
          ok: true,
          mensaje:
            r.actuaciones === 1
              ? 'Integridad verificada: la actuación y sus archivos están como se guardaron.'
              : `Integridad verificada: las ${r.actuaciones} actuaciones y sus archivos están como se guardaron.`,
        }
      : { ok: false, mensaje: `Se encontraron diferencias: ${r.problemas.join(' ')}` };
  } catch (e) {
    return fallo(e, 'No pudimos verificar la integridad.');
  }
}

export async function guardarClaveFirma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const nueva = String(datos.get('nueva') ?? '');
  if (nueva.length < 6) return { ok: false, mensaje: 'La clave de firma tiene que tener al menos 6 caracteres.' };
  if (nueva !== String(datos.get('repetida') ?? '')) return { ok: false, mensaje: 'Las dos claves no coinciden.' };
  return ejecutar(
    '/api/v1/expedientes-firma',
    put({ actual: String(datos.get('actual') ?? '') || null, nueva, repetida: String(datos.get('repetida') ?? '') }),
    'Listo: tu clave de firma quedó guardada.',
    'No pudimos guardar la clave de firma.',
  );
}

export async function blanquearClaveFirma(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${CONFIG}/claves-firma/${encodeURIComponent(texto(datos, 'actor'))}`,
    { method: 'DELETE' },
    'Se borró la clave: la persona tiene que crear una nueva.',
    'No pudimos borrar la clave de firma.',
  );
}

export async function fijarFirmaObligatoria(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const obligatoria = texto(datos, 'obligatoria') === 'si';
  return ejecutar(
    `${CONFIG}/firma-obligatoria`,
    put({ obligatoria }),
    obligatoria ? 'Desde ahora las actuaciones se firman siempre.' : 'La firma pasó a ser opcional.',
    'No pudimos cambiar la configuración de la firma.',
  );
}

// --- Conservación de archivados (Mesa de Entradas) -----------------------------------------------

export async function fijarConservacion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const valor = texto(datos, 'anios');
  const anios = valor === '' ? null : Number(valor);
  if (anios !== null && (!Number.isInteger(anios) || anios < 1 || anios > 100)) {
    return { ok: false, mensaje: 'El plazo de conservación tiene que ser de 1 a 100 años, o quedar vacío.' };
  }
  const tipo = texto(datos, 'tipo') || null;
  return ejecutar(
    `${CONFIG}/conservacion`,
    put({ tipo, anios }),
    anios === null ? 'El plazo de conservación quedó sin definir.' : `Se conservan ${anios} años después de archivados.`,
    'No pudimos guardar el plazo de conservación.',
  );
}

// --- Reservados (Mesa de Entradas) ---------------------------------------------------------------

export async function marcarReservado(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const reservado = texto(datos, 'reservado') === 'si';
  return ejecutar(
    `${API}/${id(datos)}/reserva`,
    put({ reservado, motivo: texto(datos, 'observacion') }),
    reservado ? 'El expediente quedó reservado.' : 'Se quitó la reserva del expediente.',
    'No pudimos cambiar la reserva del expediente.',
  );
}

// --- Vincular y agregar expedientes ------------------------------------------------------------

export async function vincularExpediente(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/vinculos`,
    post({ expediente: texto(datos, 'otro'), motivo: texto(datos, 'observacion') }),
    'Se vinculó el expediente.',
    'No pudimos vincular el expediente.',
  );
}

export async function quitarVinculo(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/vinculos/${encodeURIComponent(texto(datos, 'vinculo'))}/quitar`,
    post({ motivo: texto(datos, 'observacion') }),
    'Se quitó el vínculo.',
    'No pudimos quitar el vínculo.',
  );
}

export async function agregarExpediente(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/agregados`,
    post({ expediente: texto(datos, 'otro'), motivo: texto(datos, 'observacion'), clave_firma: clave(datos) }),
    'Se agregó el expediente.',
    'No pudimos agregar el expediente.',
  );
}

export async function desagregarExpediente(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/${id(datos)}/desagregar`,
    post({ motivo: texto(datos, 'observacion'), clave_firma: clave(datos) }),
    'El expediente se desagregó: vuelve a circular solo.',
    'No pudimos desagregar el expediente.',
  );
}

// --- Editor de recorridos (Mesa de Entradas) -----------------------------------------------------

/** Crea un tipo de trámite y abre su recorrido para dibujarlo. */
export async function crearTipoTramite(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const nombre = texto(datos, 'nombre');
  const codigo = texto(datos, 'codigo').toUpperCase().replace(/\s+/g, '');
  if (nombre.length < 3) return { ok: false, mensaje: 'Escribí el nombre del tipo de trámite (al menos 3 letras).' };
  if (!/^[A-Z0-9]{2,12}$/.test(codigo)) {
    return { ok: false, mensaje: 'El código son de 2 a 12 letras o números, sin espacios. Por ejemplo: PAGO.' };
  }
  try {
    await llamarApi(`${CONFIG}/tipos`, post({ codigo, nombre }));
  } catch (e) {
    return fallo(e, 'No pudimos crear el tipo de trámite.');
  }
  revalidatePath('/expedientes', 'layout');
  redirect(`/expedientes/flujos?tipo=${encodeURIComponent(codigo)}`);
}

/** Cambia el nombre de un tipo o lo da de baja / lo vuelve a activar. */
export async function cambiarTipoTramite(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const activo = texto(datos, 'activo') === 'si';
  return ejecutar(
    `${CONFIG}/tipos/${encodeURIComponent(texto(datos, 'codigo'))}`,
    put({ nombre: texto(datos, 'nombre'), activo }),
    activo ? 'Se guardó el tipo de trámite.' : 'El tipo de trámite quedó dado de baja: ya no se ofrece en la carátula.',
    'No pudimos guardar el tipo de trámite.',
  );
}

export interface RecorridoGuardar {
  version_base: number;
  nodos: {
    orden: number;
    clase: string;
    oficina: string | null;
    tarea: string;
    condiciones: { requisito: string; oficina?: string | null }[];
    plazo_dias: number | null;
    x: number;
    y: number;
  }[];
  flechas: { desde: number; hacia: number; etiqueta: string }[];
}

export type ResultadoRecorrido =
  | { ok: true; mensaje: string; version: number }
  | { ok: false; mensaje: string };

/** Guarda el recorrido dibujado. La API valida todo y dice qué caja corregir. */
export async function guardarRecorrido(codigo: string, recorrido: RecorridoGuardar): Promise<ResultadoRecorrido> {
  try {
    const r = await llamarApi<{ version_nueva: boolean; flujo: { version: number } }>(
      `${CONFIG}/recorridos/${encodeURIComponent(codigo)}`,
      put(recorrido),
    );
    revalidatePath('/expedientes', 'layout');
    return {
      ok: true,
      version: r.flujo.version,
      mensaje: r.version_nueva
        ? `Se guardó el recorrido (versión ${r.flujo.version}). Los expedientes nuevos lo siguen; los que ya están en trámite siguen con el anterior.`
        : 'Se guardó la ubicación de las cajas y los plazos.',
    };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos guardar el recorrido.' };
  }
}
