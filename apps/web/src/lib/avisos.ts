/** Mensajes para los avisos que llegan por la URL de la página pública (?aviso=...). */
export const AVISOS: Record<string, string> = {
  'login-cancelado': 'No se completó el ingreso. Podés intentarlo de nuevo.',
  'login-vencido': 'El intento de ingreso venció. Volvé a hacer clic en Ingresar.',
  'login-fallido': 'No pudimos completar el ingreso. Intentá de nuevo en unos minutos.',
  'identidad-no-disponible':
    'El servicio de ingreso no está disponible en este momento. Intentá de nuevo en unos minutos.',
};

export function mensajeAviso(codigo: string | string[] | undefined): string | null {
  if (typeof codigo !== 'string') return null;
  return AVISOS[codigo] ?? null;
}
