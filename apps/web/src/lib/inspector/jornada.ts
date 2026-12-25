/** Lo que el inspector lleva en el celular: quién es, el padrón, su ruta del día y cuánto dura. */

import type { ParadaApi, RutaApi } from '@/lib/comercio';

import type { Almacen, Credencial, Inspector, Paquete } from './almacen';
import { type Marca, encolarMarca, pendientes } from './cola';

export type Lectura = <T>(ruta: string) => Promise<T>;

export const ETIQUETA_RESULTADO: Record<string, string> = {
  visitada: 'Visitada',
  no_estaba: 'No estaba',
  cerrado: 'Cerrado',
  no_corresponde: 'No corresponde',
  no_ubicada: 'No se ubicó',
};

/** El padrón, la ruta y la credencial. Lo que falta mandar y los borradores no se tocan nunca. */
export async function borrarLoBajado(almacen: Almacen): Promise<void> {
  for (const clave of ['paquete', 'ruta', 'credencial', 'validado']) await almacen.borrar(clave);
}

/** Un celular perdido no puede conservar el padrón: pasado el plazo sin conexión, se borra. */
export async function borrarSiVencio(almacen: Almacen, ahora = Date.now()): Promise<boolean> {
  const paquete = await almacen.leer<Paquete>('paquete');
  if (!paquete) return false;
  const validado = (await almacen.leer<number>('validado')) ?? 0;
  if (ahora - validado <= paquete.sin_senal_horas * 3_600_000) return false;
  await borrarLoBajado(almacen);
  return true;
}

export type Ingreso = { habilitado: true; inspector: Inspector } | { habilitado: false };

/** Pregunta al servidor quién es. Si el celular lo usaba otra persona, se borra lo que ella bajó. */
export async function identificar(almacen: Almacen, leer: Lectura, ahora = Date.now()): Promise<Ingreso> {
  const yo = await leer<{ es_inspector: boolean; id: string | null; nombre: string }>('yo');
  const antes = await almacen.leer<Inspector>('inspector');
  if (!yo.es_inspector || !yo.id) {
    await borrarLoBajado(almacen);
    return { habilitado: false };
  }
  if (antes && antes.id !== yo.id) await borrarLoBajado(almacen);
  const inspector = { id: yo.id, nombre: yo.nombre };
  await almacen.guardar('inspector', inspector);
  await almacen.guardar('validado', ahora);
  return { habilitado: true, inspector };
}

/** Baja el padrón solo si cambió. */
export async function actualizarPaquete(almacen: Almacen, leer: Lectura): Promise<void> {
  const guardado = await almacen.leer<Paquete>('paquete');
  if (guardado) {
    const { version } = await leer<{ version: string }>('paquete/version');
    if (version === guardado.version) return;
  }
  const p = await leer<{ version: string; datos: Omit<Paquete, 'version' | 'bajadoEn'> }>('paquete');
  await almacen.guardar('paquete', { ...p.datos, version: p.version, bajadoEn: new Date().toISOString() });
}

/** Baja la ruta del día. Lo que el inspector marcó y no se mandó gana sobre lo que dice el servidor. */
export async function actualizarRuta(almacen: Almacen, leer: Lectura, inspector: string): Promise<void> {
  const remota = await leer<RutaApi | null>('ruta');
  if (!remota) {
    await almacen.borrar('ruta');
    return;
  }
  const sinMandar = new Map<string, Marca>();
  for (const e of await pendientes(almacen, inspector)) if (e.tipo === 'marca') sinMandar.set(e.parada, e.cuerpo);
  await almacen.guardar('ruta', {
    ...remota,
    paradas: remota.paradas.map((p) => conMarca(p, sinMandar.get(p.id))),
  });
}

function conMarca(p: ParadaApi, m: Marca | undefined): ParadaApi {
  if (!m) return p;
  return {
    ...p,
    resultado: m.resultado,
    resultado_etiqueta: ETIQUETA_RESULTADO[m.resultado] ?? m.resultado,
    conforme: m.conforme,
    observaciones: m.observaciones,
    marcada_en: m.marcada_en,
  };
}

/** Se ve hecho en el momento y queda en la cola para mandarse. */
export async function marcarParada(
  almacen: Almacen,
  inspector: string,
  parada: ParadaApi,
  marca: Omit<Marca, 'marcada_en'>,
): Promise<void> {
  const completa = { ...marca, marcada_en: new Date().toISOString() };
  // Primero la cola: si el celular se apaga justo acá, lo hecho no se pierde.
  await encolarMarca(almacen, inspector, parada.nombre, parada.id, completa);
  const ruta = await almacen.leer<RutaApi>('ruta');
  if (ruta) {
    await almacen.guardar('ruta', {
      ...ruta,
      paradas: ruta.paradas.map((p) => (p.id === parada.id ? conMarca(p, completa) : p)),
    });
  }
}

export async function actualizarCredencial(almacen: Almacen, leer: Lectura): Promise<Credencial> {
  const c = await leer<Credencial>('credencial');
  await almacen.guardar('credencial', c);
  return c;
}
