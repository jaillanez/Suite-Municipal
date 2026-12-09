/** Tipos y ayudas del asistente del expediente (resumen del circuito y próximo paso). */

export type EstadoEtapa = "hecha" | "actual" | "pendiente";

export interface EtapaApi {
  clave: string;
  nombre: string;
  estado: EstadoEtapa;
}

export interface CompraCircuitoApi {
  pedido_id: string;
  pedido: string;
  importe_adjudicado: string | null;
  preventiva: string | null;
  decreto: string | null;
  orden_pago: string | null;
}

export interface ProximoPasoApi {
  texto: string;
  oficina: string | null;
  destino: "pedido" | "expediente" | null;
  te_toca: boolean;
  pase_sugerido: string | null;
}

export interface CircuitoApi {
  expediente_id: string;
  compra: CompraCircuitoApi | null;
  etapas: EtapaApi[];
  proximo: ProximoPasoApi | null;
  dias_en_oficina: number;
}

/** «hoy», «hace 1 día», «hace 5 días». */
export function haceDias(dias: number): string {
  if (dias <= 0) return "desde hoy";
  return dias === 1 ? "hace 1 día" : `hace ${dias} días`;
}

/** Texto sugerido para la providencia de pase a la oficina que tiene que seguir. */
export function providenciaSugerida(oficina: string, falta: string): string {
  const motivo = falta
    .replace(/: hay que darle pase$/, "")
    .replace(/^Falta(n)? /, "")
    .trim();
  return `Pasen las presentes actuaciones a ${oficina}${motivo ? ` para ${motivo}` : ""}.`;
}
