'use server';

import { revalidatePath } from 'next/cache';

import { ErrorApi, llamarApi } from '@/lib/api';
import { aDecimal, type EstadoAccion } from '@/lib/presupuesto';

const API = '/api/v1/presupuesto';

function texto(datos: FormData, campo: string): string {
  return String(datos.get(campo) ?? '').trim();
}

function fallo(error: unknown, generico: string): EstadoAccion {
  return { ok: false, mensaje: error instanceof ErrorApi ? error.message : generico };
}

async function ejecutar(
  ruta: string,
  init: RequestInit,
  exito: string,
  generico: string,
): Promise<EstadoAccion> {
  try {
    await llamarApi(ruta, init);
    revalidatePath('/presupuesto', 'layout');
    return { ok: true, mensaje: exito };
  } catch (e) {
    return fallo(e, generico);
  }
}

const json = (cuerpo: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(cuerpo) });
const put = (cuerpo: unknown): RequestInit => ({ method: 'PUT', body: JSON.stringify(cuerpo) });

// --- Ejercicio --------------------------------------------------------------------------------

export async function abrirEjercicio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = Number(texto(datos, 'anio'));
  const pauta = aDecimal(texto(datos, 'pauta'));
  if (!Number.isInteger(anio)) return { ok: false, mensaje: 'Escribí el año del ejercicio.' };
  if (pauta === null) return { ok: false, mensaje: 'Escribí la pauta como un número, por ejemplo 25 o 25,5.' };
  return ejecutar(
    `${API}/ejercicios`,
    json({ anio, pauta_porcentaje: pauta }),
    `Se abrió el ejercicio ${anio}.`,
    'No pudimos abrir el ejercicio.',
  );
}

export async function cambiarPauta(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  const pauta = aDecimal(texto(datos, 'pauta'));
  if (pauta === null) return { ok: false, mensaje: 'Escribí la pauta como un número, por ejemplo 25 o 25,5.' };
  return ejecutar(
    `${API}/ejercicios/${encodeURIComponent(anio)}`,
    put({ pauta_porcentaje: pauta }),
    'Se guardó la pauta.',
    'No pudimos guardar la pauta.',
  );
}

export async function cerrarEjercicio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  return ejecutar(
    `${API}/ejercicios/${encodeURIComponent(anio)}/cerrar`,
    { method: 'POST' },
    `Se cerró el anteproyecto ${anio}. Quedó guardada la versión.`,
    'No pudimos cerrar el anteproyecto.',
  );
}

export async function reabrirEjercicio(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  return ejecutar(
    `${API}/ejercicios/${encodeURIComponent(anio)}/reabrir`,
    json({ motivo: texto(datos, 'observacion') }),
    `Se reabrió el anteproyecto ${anio}.`,
    'No pudimos reabrir el anteproyecto.',
  );
}

// --- Configuración ----------------------------------------------------------------------------

export async function guardarResponsable(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const nombre = texto(datos, 'nombre');
  const sector = texto(datos, 'sector_codigo');
  if (!sector) return { ok: false, mensaje: 'Elegí el sector.' };
  return id
    ? ejecutar(
        `${API}/responsables/${encodeURIComponent(id)}`,
        put({ nombre, sector_codigo: sector, activo: datos.get('activo') === 'on' }),
        `Se guardaron los datos de ${nombre}.`,
        'No pudimos guardar el responsable.',
      )
    : ejecutar(
        `${API}/responsables`,
        json({ email: texto(datos, 'email'), nombre, sector_codigo: sector }),
        `${nombre} ya puede cargar el presupuesto de su sector.`,
        'No pudimos habilitar al responsable.',
      );
}

export async function guardarItem(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const categoria = texto(datos, 'categoria');
  const valor = texto(datos, 'valor');
  let multiplicador: string | null = null;
  if (categoria === 'frecuencia') {
    multiplicador = aDecimal(texto(datos, 'multiplicador'));
    if (multiplicador === null) return { ok: false, mensaje: 'Indicá cuántas veces por año, por ejemplo 12.' };
  }
  const tipo_padre = categoria === 'rubro' ? texto(datos, 'tipo_padre') || null : null;
  return id
    ? ejecutar(
        `${API}/catalogos/${encodeURIComponent(id)}`,
        put({ valor, tipo_padre, multiplicador, activo: datos.get('activo') === 'on' }),
        `Se guardó «${valor}».`,
        'No pudimos guardar el valor.',
      )
    : ejecutar(
        `${API}/catalogos`,
        json({ categoria, valor, tipo_padre, multiplicador }),
        `Se agregó «${valor}».`,
        'No pudimos agregar el valor.',
      );
}

export async function guardarCompartida(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const codigo = texto(datos, 'codigo');
  const sectores = datos.getAll('sectores').map(String);
  return ejecutar(
    `${API}/compartidas/${encodeURIComponent(codigo)}`,
    put({ sectores }),
    'Se guardaron los sectores de la partida.',
    'No pudimos guardar los sectores.',
  );
}

// --- Necesidades ------------------------------------------------------------------------------

export async function guardarNecesidad(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const anio = texto(datos, 'anio');
  const cantidad = aDecimal(texto(datos, 'cantidad'));
  const unitario = aDecimal(texto(datos, 'costo_unitario'));
  if (cantidad === null) return { ok: false, mensaje: 'Escribí la cantidad como un número.' };
  if (unitario === null) return { ok: false, mensaje: 'Escribí el costo unitario como un importe, por ejemplo 1.500,50.' };
  let totalManual: string | null = null;
  if (datos.get('manual') === 'on') {
    totalManual = aDecimal(texto(datos, 'costo_total_manual'));
    if (totalManual === null) return { ok: false, mensaje: 'Escribí el costo total excepcional como un importe.' };
  }
  const cuerpo = {
    sector_codigo: texto(datos, 'sector_codigo'),
    dependencia: texto(datos, 'dependencia'),
    programa: texto(datos, 'programa'),
    tipo: texto(datos, 'tipo'),
    rubro: texto(datos, 'rubro'),
    descripcion: texto(datos, 'descripcion'),
    fundamentacion: texto(datos, 'fundamentacion'),
    unidad: texto(datos, 'unidad'),
    cantidad,
    frecuencia: texto(datos, 'frecuencia'),
    prioridad: texto(datos, 'prioridad'),
    costo_unitario: unitario,
    costo_total_manual: totalManual,
    motivo_costo_manual: totalManual ? texto(datos, 'motivo_costo_manual') : '',
    fuente_costo: texto(datos, 'fuente_costo'),
    ubicacion: texto(datos, 'ubicacion'),
    observaciones: texto(datos, 'observaciones'),
  };
  return id
    ? ejecutar(
        `${API}/necesidades/${encodeURIComponent(id)}`,
        put(cuerpo),
        'Se guardaron los cambios de la necesidad.',
        'No pudimos guardar la necesidad.',
      )
    : ejecutar(
        `${API}/ejercicios/${encodeURIComponent(anio)}/necesidades`,
        json(cuerpo),
        'Se guardó la necesidad como borrador. Cuando esté lista, enviala a Hacienda.',
        'No pudimos guardar la necesidad.',
      );
}

const MENSAJES_NECESIDAD: Record<string, [string, string]> = {
  enviar: ['Se envió la necesidad a Hacienda.', 'No pudimos enviar la necesidad.'],
  anular: ['Se anuló la necesidad.', 'No pudimos anular la necesidad.'],
  aprobar: ['Se aprobó la necesidad y se sumó a la proyección del sector.', 'No pudimos aprobar la necesidad.'],
  devolver: ['Se devolvió la necesidad al sector.', 'No pudimos devolver la necesidad.'],
};

export async function accionNecesidad(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const id = texto(datos, 'id');
  const accion = texto(datos, 'accion');
  const mensajes = MENSAJES_NECESIDAD[accion];
  if (!mensajes) return { ok: false, mensaje: 'Acción no válida.' };
  const cuerpo =
    accion === 'aprobar'
      ? { partida_codigo: texto(datos, 'partida_codigo'), observacion: texto(datos, 'observacion') }
      : accion === 'devolver'
        ? { observacion: texto(datos, 'observacion') }
        : undefined;
  return ejecutar(
    `${API}/necesidades/${encodeURIComponent(id)}/${accion}`,
    { method: 'POST', body: cuerpo ? JSON.stringify(cuerpo) : undefined },
    mensajes[0],
    mensajes[1],
  );
}

// --- Proyección -------------------------------------------------------------------------------

export async function guardarLinea(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  const sector = texto(datos, 'sector');
  const partida = texto(datos, 'partida');
  const metodo = texto(datos, 'metodo');
  let monto: string | null = null;
  if (metodo === 'propio') {
    monto = aDecimal(texto(datos, 'monto_base'));
    if (monto === null) return { ok: false, mensaje: 'Escribí el monto como un importe, por ejemplo 1.500.000,00.' };
  }
  return ejecutar(
    `${API}/ejercicios/${encodeURIComponent(anio)}/proyeccion/${encodeURIComponent(sector)}/${encodeURIComponent(partida)}`,
    put({ metodo, monto_base: monto, justificacion: texto(datos, 'justificacion') }),
    'Se guardó la línea.',
    'No pudimos guardar la línea.',
  );
}

const MENSAJES_SECTOR: Record<string, [string, string]> = {
  enviar: ['Se envió la proyección a Hacienda.', 'No pudimos enviar la proyección.'],
  aprobar: ['Se aprobó la proyección del sector.', 'No pudimos aprobar la proyección.'],
  devolver: ['Se devolvió la proyección al sector.', 'No pudimos devolver la proyección.'],
};

export async function accionProyeccion(_a: EstadoAccion | null, datos: FormData): Promise<EstadoAccion> {
  const anio = texto(datos, 'anio');
  const sector = texto(datos, 'sector');
  const accion = texto(datos, 'accion');
  const mensajes = MENSAJES_SECTOR[accion];
  if (!mensajes) return { ok: false, mensaje: 'Acción no válida.' };
  return ejecutar(
    `${API}/ejercicios/${encodeURIComponent(anio)}/proyeccion/${encodeURIComponent(sector)}/${accion}`,
    {
      method: 'POST',
      body: accion === 'enviar' ? undefined : JSON.stringify({ observacion: texto(datos, 'observacion') }),
    },
    mensajes[0],
    mensajes[1],
  );
}
