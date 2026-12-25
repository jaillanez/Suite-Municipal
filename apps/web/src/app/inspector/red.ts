import { type Envio, SesionVencida, SinConexion } from '@/lib/inspector/cola';

async function pedir(metodo: string, ruta: string, cuerpo?: unknown): Promise<unknown> {
  let r: Response;
  try {
    r = await fetch(`/inspector/api/${ruta}`, {
      method: metodo,
      ...(cuerpo === undefined ? {} : { body: JSON.stringify(cuerpo), headers: { 'Content-Type': 'application/json' } }),
      // Una foto con poca señal tarda; el resto es liviano.
      signal: AbortSignal.timeout(ruta.includes('foto') ? 120_000 : 30_000),
    });
  } catch {
    throw new SinConexion('Sin conexión.');
  }
  if (r.status === 401) throw new SesionVencida('Tu sesión venció.');
  // 502 a 504: el sistema no contesta. No es un problema de lo que se manda.
  if (r.status >= 502 && r.status <= 504) throw new SinConexion('El sistema no contesta.');
  const datos = (await r.json().catch(() => null)) as { mensaje?: string } | null;
  if (!r.ok) throw new Error(datos?.mensaje ?? 'No se pudo completar. Probá de nuevo.');
  return datos;
}

export const leer = <T,>(ruta: string) => pedir('GET', ruta) as Promise<T>;
export const enviar: Envio = (metodo, ruta, cuerpo) => pedir(metodo, ruta, cuerpo);
