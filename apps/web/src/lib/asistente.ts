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
  /** A partir de cuántos días sin moverse se avisa (configuración del asistente); null = no avisa. */
  dias_parado: number | null;
  parado: boolean;
}

export interface DisponibilidadApi {
  disponible: boolean;
  motivo: string;
}

export type TipoSugerencia = 'resumen' | 'actuacion' | 'pase';

export interface SugerenciaApi {
  id: string;
  tipo: TipoSugerencia;
  texto: string;
  advertencias: string[];
  datos_ocultados: number;
  costo_usd: string;
  resultado: 'sugerida' | 'aceptada' | 'editada' | 'descartada';
}

export interface ConfiguracionAsistenteApi {
  activo: boolean;
  oficinas: string[];
  tope_mensual_usd: string;
  precio_entrada_usd: string;
  precio_salida_usd: string;
  dias_parado: number | null;
  actualizado_por: string;
  servicio_configurado: boolean;
  modelo: string;
  uso_del_mes: {
    gastado_usd: string;
    pedidos: number;
    aceptadas: number;
    editadas: number;
    descartadas: number;
    sin_usar: number;
  };
}

/** «US$ 1,72» (dos decimales; los centavos de dólar alcanzan para controlar el gasto). */
export function dolares(valor: string | number): string {
  const n = Number(valor);
  if (!Number.isFinite(n)) return 'US$ —';
  return `US$ ${n.toLocaleString('es-AR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/** Porcentaje de borradores usados (tal cual o con cambios) sobre los que tuvieron respuesta. */
export function porcentajeUsadas(uso: ConfiguracionAsistenteApi['uso_del_mes']): number | null {
  const resueltas = uso.aceptadas + uso.editadas + uso.descartadas;
  if (resueltas === 0) return null;
  return Math.round(((uso.aceptadas + uso.editadas) * 100) / resueltas);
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
