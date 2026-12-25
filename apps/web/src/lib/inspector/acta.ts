/**
 * Acta de inspección que el comerciante lee y firma en la pantalla.
 *
 * El celular la arma, la muestra y manda el TEXTO EXACTO que se leyó con su versión. El servidor no
 * la rehace: si cambia la redacción, sube la versión y las firmas viejas conservan la suya. El texto
 * es el mismo de suite-tarjeta (v1): firmar reconoce que la visita ocurrió, no acepta lo constatado.
 */

export const VERSION_ACTA = 'v1';

export interface Descargo {
  oficina: string;
  horario: string;
  contacto: string;
}

/** Sin oficina y contacto no se puede firmar: el acta no diría dónde reclamar. */
export function descargoCargado(d: Descargo): boolean {
  return Boolean(d.oficina.trim() && d.contacto.trim());
}

export interface DatosActa {
  fecha: string;
  nombre: string;
  domicilio: string;
  /** Vacía si no está inscripto. */
  inscripcion: string;
  inspector: string;
  hallazgos: { item: string; respuesta: string; nota: string }[];
  descargo: Descargo;
}

export function textoActa(d: DatosActa): string {
  const hallazgos = d.hallazgos.length
    ? d.hallazgos.map((h) => `- ${h.item}: ${h.respuesta}${h.nota ? ` (${h.nota})` : ''}`)
    : ['- No se registraron observaciones.'];
  const descargo = [d.descargo.oficina, d.descargo.horario, d.descargo.contacto]
    .map((x) => x.trim())
    .filter(Boolean)
    .join(' · ');
  return [
    'ACTA DE INSPECCIÓN — Rivadavia Cumple',
    '',
    `Fecha: ${d.fecha}`,
    `Comercio: ${d.nombre}`,
    d.inscripcion ? `Inscripción N.º ${d.inscripcion}` : 'Comercio no inscripto en el padrón',
    `Domicilio: ${d.domicilio}`,
    `Inspector: ${d.inspector}`,
    '',
    'Se realizó una visita de inspección al comercio en la fecha y domicilio indicados.',
    '',
    'Lo constatado en la visita:',
    ...hallazgos,
    '',
    'Al firmar, el comerciante reconoce que la inspección se realizó y que fue informado de su ' +
      'resultado. La firma NO implica aceptación ni conformidad con lo constatado.',
    '',
    `Para presentar un descargo: ${descargo || '[falta configurar la oficina de descargos]'}.`,
  ].join('\n');
}
