import type { EjercicioDdjjApi } from '@/lib/declaraciones';
import { fechaCalendario, hoySanJuan } from '@/lib/fechas';

/** Si los comercios la pueden presentar por internet, y desde cuándo si todavía no abrió. */
export function porInternet(e: EjercicioDdjjApi): string {
  if (!e.abierta) return 'Cerrada';
  return e.abre_el > hoySanJuan() ? `Abre el ${fechaCalendario(e.abre_el)}` : 'Abierta';
}
