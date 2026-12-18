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
  /** El paso dicho como orden, para el botón principal («Hacer la imputación preventiva»). Vacío =
   * no hay una acción concreta que sugerir. */
  accion: string;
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

export type TipoSugerencia = 'resumen' | 'actuacion' | 'pase' | 'pregunta';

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
  /** Manda el texto de los PDF adjuntos (con datos personales ocultos). */
  leer_adjuntos: boolean;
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

/** Modelo de texto que se sugiere en gris (se edita en Configuración). */
export interface ModeloTextoApi {
  clave: 'nota_inicial' | 'pase' | 'actuacion' | string;
  /** «sugerido» (texto en gris de siempre) o «nota» (biblioteca para elegir de una lista). */
  uso?: 'sugerido' | 'nota' | string;
  /** HTML con formato, limpio (lo arma el servidor). */
  formato?: string | null;
  /** Cuándo se sugiere solo (modelos de nota). */
  inicio?: boolean;
  tipo_codigo?: string | null;
  oficina_codigo?: string | null;
  palabras?: string | null;
  titulo: string;
  texto: string;
  actualizado_por: string;
}

export type ValoresModelo = Partial<Record<'asunto' | 'expediente' | 'oficina' | 'oficina_destino' | 'motivo', string>>;

/** Completa las variables {asunto}, {oficina}… de un modelo. Una variable sin dato queda vacía;
 * el asunto pierde el punto final para no repetirlo. */
export function rellenarModelo(texto: string, valores: ValoresModelo): string {
  return texto
    .replace(/\{(asunto|expediente|oficina|oficina_destino|motivo)\}/g, (_, v: keyof ValoresModelo) => {
      const valor = (valores[v] ?? '').trim();
      return v === 'asunto' ? valor.replace(/[.\s]+$/, '') : valor;
    })
    .trim();
}

function escaparHtml(texto: string): string {
  return texto.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** El modelo de nota en HTML, con las variables completas (los valores se escapan). Si el modelo
 * no tiene formato, cada párrafo del texto va en su <p>. */
export function modeloEnHtml(modelo: Pick<ModeloTextoApi, 'texto' | 'formato'>, valores: ValoresModelo): string {
  const base =
    modelo.formato ||
    modelo.texto
      .split(/\n\s*\n/)
      .map((p) => `<p>${escaparHtml(p).replace(/\n/g, '<br>')}</p>`)
      .join('');
  return base.replace(/\{(asunto|expediente|oficina|oficina_destino|motivo)\}/g, (_, v: keyof ValoresModelo) => {
    const valor = (valores[v] ?? '').trim();
    return escaparHtml(v === 'asunto' ? valor.replace(/[.\s]+$/, '') : valor);
  });
}

/** « para la imputación preventiva» a partir de «Falta la imputación preventiva: hay que darle
 * pase», para la variable {motivo} de la providencia. Vacío si no hay paso pendiente. */
export function motivoDelPase(falta: string | null | undefined): string {
  if (!falta) return '';
  const motivo = falta
    .replace(/: hay que darle pase$/, '')
    .replace(/^Falta(n)? /, '')
    .trim();
  return motivo ? ` para ${motivo}` : '';
}
