/** Mensajes para los avisos que llegan por la URL de la página pública (?aviso=...). */
export const AVISOS: Record<string, string> = {
  'sesion-cerrada': 'Cerraste la sesión.',
  'sesion-vencida': 'Tu sesión venció. Ingresá de nuevo.',
};

export function mensajeAviso(codigo: string | string[] | undefined): string | null {
  if (typeof codigo !== 'string') return null;
  return AVISOS[codigo] ?? null;
}
