'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { PreviaImportacionApi, ResultadoImportacionApi } from '@/lib/flota';
import type { EstadoAccion } from '@/lib/presupuesto';

const API = '/api/v1/flota';
const MAX_ARCHIVO = 10 * 1024 * 1024;

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

const id = (datos: FormData, campo = 'unidad') => encodeURIComponent(texto(datos, campo));

async function ejecutar<T = unknown>(
  ruta: string,
  metodo: string,
  cuerpo: unknown,
  exito: string | ((r: T) => string),
  generico: string,
): Promise<EstadoAccion & { datos?: T }> {
  try {
    const r = await llamarApi<T>(ruta, {
      method: metodo,
      body: cuerpo === undefined ? undefined : JSON.stringify(cuerpo),
    });
    revalidatePath('/flota', 'layout');
    return { ok: true, mensaje: typeof exito === 'function' ? exito(r) : exito, datos: r };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : generico };
  }
}

/** El archivo elegido en base64, o null si no se eligió ninguno. Lanza un mensaje si es muy grande. */
async function archivo(datos: FormData, campo: string): Promise<string | null> {
  const a = datos.get(campo);
  if (!(a instanceof File) || a.size === 0) return null;
  if (a.size > MAX_ARCHIVO) throw new Error(`«${a.name}» supera 10 MB.`);
  return Buffer.from(await a.arrayBuffer()).toString('base64');
}

async function conArchivos(f: () => Promise<EstadoAccion>): Promise<EstadoAccion> {
  try {
    return await f();
  } catch (e) {
    return { ok: false, mensaje: e instanceof Error ? e.message : 'No pudimos leer el archivo.' };
  }
}

// --- Alta y borradores -------------------------------------------------------------------------

const FOTOS_ALTA = ['PATENTE', 'CEDULA', 'TABLERO', 'GENERAL'] as const;

export async function darDeAlta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return conArchivos(async () => {
    const fotos: { tipo: string; contenido_base64: string }[] = [];
    for (const tipo of FOTOS_ALTA) {
      const b64 = await archivo(datos, `foto_${tipo}`);
      if (b64) fotos.push({ tipo, contenido_base64: b64 });
    }
    const campos = ['marca', 'modelo', 'anio', 'color', 'nro_motor', 'nro_chasis', 'titular', 'area_asignada', 'criticidad'];
    const lectura = texto(datos, 'lectura').replace(/\./g, '');
    return ejecutar<{ creada: boolean; repetido: boolean; unidad: { id: string } }>(
      `${API}/alta`,
      'POST',
      {
        clave: texto(datos, 'clave'),
        dominio: texto(datos, 'dominio'),
        tipo: texto(datos, 'tipo'),
        sede: texto(datos, 'sede'),
        datos: Object.fromEntries(campos.map((c) => [c, texto(datos, c)]).filter(([, v]) => v)),
        lectura: lectura ? Number(lectura) : null,
        fotos,
      },
      (r) =>
        r.repetido
          ? 'Ese formulario ya se había enviado: no se cargó dos veces.'
          : r.creada
            ? 'Se dio de alta la unidad como borrador. Revisala y confirmala en Borradores.'
            : 'Esa patente ya estaba en el padrón: se completó la unidad existente (no se duplicó).',
      'No pudimos dar de alta la unidad.',
    );
  });
}

export async function confirmarBorradores(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const ids = datos.getAll('ids').map(String);
  if (!ids.length) return { ok: false, mensaje: 'Elegí al menos un borrador.' };
  const r = await ejecutar<{ ok: boolean; codigo: string | null; error: string }[]>(
    `${API}/borradores/confirmar`,
    'POST',
    { ids },
    (res) => {
      const bien = res.filter((x) => x.ok).length;
      const mal = res.filter((x) => !x.ok);
      return (
        `Se confirmaron ${bien} unidad(es).` +
        (mal.length ? ` ${mal.length} no se pudieron confirmar: ${[...new Set(mal.map((x) => x.error))].join(' ')}` : '')
      );
    },
    'No pudimos confirmar los borradores.',
  );
  return { ok: r.ok, mensaje: r.mensaje };
}

// --- Ficha -------------------------------------------------------------------------------------

export async function corregirUnidad(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const cambios: Record<string, string> = {};
  const originales = JSON.parse(texto(datos, 'originales') || '{}') as Record<string, string>;
  for (const [k, v] of datos.entries()) {
    if (!k.startsWith('campo_')) continue;
    const campo = k.slice(6);
    const valor = String(v).trim();
    if (valor !== (originales[campo] ?? '')) cambios[campo] = valor;
  }
  if (!Object.keys(cambios).length) return { ok: false, mensaje: 'No cambiaste ningún dato.' };
  return ejecutar(`${API}/unidades/${id(datos)}`, 'PATCH', { cambios }, 'Se guardaron los datos (quedan confirmados a mano).', 'No pudimos guardar los datos.');
}

export async function cambiarEstado(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/unidades/${id(datos)}/estado`,
    'POST',
    { estado: texto(datos, 'estado'), motivo: texto(datos, 'observacion') },
    'Se cambió el estado de la unidad.',
    'No pudimos cambiar el estado.',
  );
}

export async function asignarPadre(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const padre = texto(datos, 'padre_id');
  return ejecutar(
    `${API}/unidades/${id(datos)}/padre`,
    'POST',
    { padre_id: padre || null },
    padre ? 'La unidad quedó colgando de la elegida.' : 'La unidad ya no cuelga de otra.',
    'No pudimos cambiar de qué unidad cuelga.',
  );
}

export async function agregarDocumento(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return conArchivos(async () =>
    ejecutar(
      `${API}/unidades/${id(datos)}/documentos`,
      'POST',
      {
        tipo: texto(datos, 'tipo'),
        emisor: texto(datos, 'emisor'),
        referencia: texto(datos, 'referencia'),
        fecha_vencimiento: texto(datos, 'fecha_vencimiento') || null,
        archivo_base64: await archivo(datos, 'archivo'),
      },
      'Se cargó el documento.',
      'No pudimos cargar el documento.',
    ),
  );
}

export async function agregarLectura(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return conArchivos(async () =>
    ejecutar(
      `${API}/unidades/${id(datos)}/lecturas`,
      'POST',
      { valor: Number(texto(datos, 'valor').replace(/\./g, '')), foto_base64: await archivo(datos, 'foto') },
      'Se registró la lectura.',
      'No pudimos registrar la lectura.',
    ),
  );
}

export async function agregarFoto(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return conArchivos(async () => {
    const b64 = await archivo(datos, 'foto');
    if (!b64) return { ok: false, mensaje: 'Elegí la foto.' };
    return ejecutar(
      `${API}/unidades/${id(datos)}/fotos`,
      'POST',
      { tipo: texto(datos, 'tipo') || 'GENERAL', contenido_base64: b64, principal: datos.get('principal') === 'on' },
      'Se agregó la foto.',
      'No pudimos agregar la foto.',
    );
  });
}

export async function asignarChofer(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/unidades/${id(datos)}/choferes`,
    'POST',
    { nombre: texto(datos, 'nombre'), telefono: texto(datos, 'telefono') },
    'Se asignó el chofer.',
    'No pudimos asignar el chofer.',
  );
}

export async function quitarChofer(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/unidades/${id(datos)}/choferes/${id(datos, 'asignacion')}`,
    'DELETE',
    undefined,
    'Se quitó el chofer (queda en el historial).',
    'No pudimos quitar el chofer.',
  );
}

// --- Pedidos de mantenimiento ------------------------------------------------------------------

export async function crearPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return conArchivos(async () =>
    ejecutar<{ numero: string }>(
      `${API}/unidades/${id(datos)}/pedidos`,
      'POST',
      {
        descripcion: texto(datos, 'descripcion'),
        prioridad: texto(datos, 'prioridad') || null,
        reportado_por: texto(datos, 'reportado_por'),
        foto_base64: await archivo(datos, 'foto'),
      },
      (r) => `Se cargó el pedido ${r.numero}.`,
      'No pudimos cargar el pedido.',
    ),
  );
}

export async function actualizarPedido(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/pedidos/${id(datos, 'pedido')}`,
    'PATCH',
    { estado: texto(datos, 'estado') || null, prioridad: texto(datos, 'prioridad') || null },
    'Se actualizó el pedido.',
    'No pudimos actualizar el pedido.',
  );
}

// --- Configuración -----------------------------------------------------------------------------

export async function guardarConfiguracion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const dias: Record<string, number> = {};
  for (const [k, v] of datos.entries()) {
    if (k.startsWith('dias_')) dias[k.slice(5)] = Number(v);
  }
  return ejecutar(
    `${API}/configuracion`,
    'PUT',
    {
      oficina_flota: texto(datos, 'oficina_flota'),
      oficinas_consulta: datos.getAll('oficinas_consulta').map(String),
      dias_aviso: dias,
      criticos: datos.getAll('criticos').map(String),
      fuente_seguro: datos.get('fuente_seguro') === 'on',
      telefono_contacto: texto(datos, 'telefono_contacto'),
    },
    'Se guardó la configuración de Flota.',
    'No pudimos guardar la configuración.',
  );
}

export async function guardarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const clase = encodeURIComponent(texto(datos, 'clase'));
  const item = texto(datos, 'item');
  return ejecutar(
    item ? `${API}/configuracion/${clase}/${encodeURIComponent(item)}` : `${API}/configuracion/${clase}`,
    item ? 'PUT' : 'POST',
    {
      nombre: texto(datos, 'nombre'),
      sigla: texto(datos, 'sigla'),
      activo: datos.get('activo') === 'on',
      orden: Number(texto(datos, 'orden') || 0),
    },
    item ? 'Se guardaron los cambios.' : 'Se agregó a la lista.',
    'No pudimos guardar.',
  );
}

export async function borrarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  return ejecutar(
    `${API}/configuracion/${encodeURIComponent(texto(datos, 'clase'))}/${encodeURIComponent(texto(datos, 'item'))}`,
    'DELETE',
    undefined,
    'Se borró de la lista.',
    'No pudimos borrarlo.',
  );
}

// --- Importaciones -----------------------------------------------------------------------------

export type ResultadoPrevia = { ok: true; previa: PreviaImportacionApi; archivo: string } | { ok: false; mensaje: string };
export type ResultadoImportar = { ok: true; resultado: ResultadoImportacionApi } | { ok: false; mensaje: string };

export async function previsualizarPlanilla(tipo: 'patrimonial' | 'poliza', datos: FormData): Promise<ResultadoPrevia> {
  try {
    const b64 = await archivo(datos, 'archivo');
    if (!b64) return { ok: false, mensaje: 'Elegí la planilla (.xlsx, .xls o .csv).' };
    const previa = await llamarApi<PreviaImportacionApi>(`${API}/importar/${tipo}/previsualizar`, {
      method: 'POST',
      body: JSON.stringify({ archivo_base64: b64 }),
    });
    return { ok: true, previa, archivo: b64 };
  } catch (e) {
    return { ok: false, mensaje: e instanceof Error ? e.message : 'No pudimos leer la planilla.' };
  }
}

export async function importarPlanilla(
  tipo: 'patrimonial' | 'poliza',
  archivoB64: string,
  mapeo: Record<string, string>,
  confirmar: boolean,
): Promise<ResultadoImportar> {
  try {
    const resultado = await llamarApi<ResultadoImportacionApi>(`${API}/importar/${tipo}`, {
      method: 'POST',
      body: JSON.stringify({ archivo_base64: archivoB64, mapeo, confirmar }),
    });
    if (confirmar) revalidatePath('/flota', 'layout');
    return { ok: true, resultado };
  } catch (e) {
    return { ok: false, mensaje: e instanceof ErrorApi ? e.message : 'No pudimos importar la planilla.' };
  }
}
