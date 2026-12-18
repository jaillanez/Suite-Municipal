import { describe, expect, it } from 'vitest';

import { buscarModelos, distancia, elegirSugerido, normalizar, type ModeloBuscable } from './modelosNota';

const EXIM = 'eximición, exención, eximir, tasas, discapacidad';
const COMPRA = 'compra, contratación, adquisición, servicio, insumos, provisión';

const MODELOS: ModeloBuscable[] = [
  { clave: 'exim_pedido', titulo: 'Eximición de tasas: pedido del vecino (nota de inicio)', inicio: true, palabras: EXIM },
  { clave: 'exim_dictamen', titulo: 'Eximición de tasas: dictamen de Asesoría Letrada', oficina_codigo: 'LEG', palabras: EXIM },
  { clave: 'exim_decreto', titulo: 'Eximición de tasas: decreto que la otorga', oficina_codigo: 'INT', palabras: EXIM },
  { clave: 'compra_nota_pedido', titulo: 'Compra o contratación: nota de pedido de la oficina', inicio: true, tipo_codigo: 'COMPRA', palabras: COMPRA },
  { clave: 'compra_dictamen', titulo: 'Compra o contratación: dictamen de Asesoría Letrada', tipo_codigo: 'COMPRA', oficina_codigo: 'LEG', palabras: COMPRA },
  { clave: 'compra_intendencia_hacienda', titulo: 'Compra o contratación: Intendencia pasa a Secretaría de Hacienda', tipo_codigo: 'COMPRA', oficina_codigo: 'INT', palabras: COMPRA },
  { clave: 'constancia_desglose', titulo: 'Constancia de desglose de folios', palabras: 'desglose, folios', texto: 'Se desglosan las fojas…' },
];

const claves = (lista: ModeloBuscable[]) => lista.map((m) => m.clave);

describe('normalizar y distancia', () => {
  it('unifica tildes y letras que suenan igual', () => {
    expect(normalizar('Eximición')).toBe(normalizar('exsimision'));
    expect(normalizar('Asesoría')).toBe(normalizar('asesoria'));
    expect(normalizar('vecino')).toBe(normalizar('becino'));
    expect(normalizar('hacienda')).toBe(normalizar('asienda'));
  });
  it('cuenta las transposiciones como un error', () => {
    expect(distancia('dictamen', 'dictamne')).toBe(1);
    expect(distancia('folio', 'folios')).toBe(1);
  });
});

describe('buscarModelos', () => {
  it('sin búsqueda devuelve todos', () => {
    expect(buscarModelos('  ', MODELOS)).toHaveLength(MODELOS.length);
  });
  it('encuentra con errores de ortografía y en cualquier orden', () => {
    expect(claves(buscarModelos('exsimision dictamne', MODELOS))[0]).toBe('exim_dictamen');
    expect(claves(buscarModelos('asesoria compra', MODELOS))[0]).toBe('compra_dictamen');
    expect(claves(buscarModelos('desglose de folio', MODELOS))).toEqual(['constancia_desglose']);
    expect(claves(buscarModelos('decreto otorga', MODELOS))).toEqual(['exim_decreto']);
  });
  it('busca también por el comienzo de las palabras', () => {
    expect(claves(buscarModelos('intend', MODELOS))).toEqual(['compra_intendencia_hacienda']);
  });
  it('si nada tiene todas las palabras, muestra los que tienen más', () => {
    expect(claves(buscarModelos('dictamen paraguas', MODELOS))).toEqual(['compra_dictamen', 'exim_dictamen']);
    expect(buscarModelos('paraguas', MODELOS)).toEqual([]);
  });
});

describe('elegirSugerido', () => {
  const base = { tipo: null, oficina: 'MESA', textos: [] as string[] };
  it('nota inicial de una compra: la nota de pedido', () => {
    const s = elegirSugerido(MODELOS, { ...base, inicial: true, tipo: 'COMPRA', tipoNombre: 'Compra', textos: ['Compra de insumos de pastelería'] });
    expect(s?.modelo.clave).toBe('compra_nota_pedido');
    expect(s?.motivo).toContain('es la nota de inicio');
    expect(s?.motivo).toContain('trámite Compra');
  });
  it('nota inicial sin tipo: el asunto decide (eximición con errores)', () => {
    const s = elegirSugerido(MODELOS, { ...base, inicial: true, textos: ['Solicita exsimision de tasas municipales'] });
    expect(s?.modelo.clave).toBe('exim_pedido');
  });
  it('en Asesoría Letrada, una compra en curso: el dictamen de compra', () => {
    const s = elegirSugerido(MODELOS, { inicial: false, tipo: 'COMPRA', oficina: 'LEG', oficinaNombre: 'Asesoría Letrada', textos: ['Compra de insumos'] });
    expect(s?.modelo.clave).toBe('compra_dictamen');
    expect(s?.motivo).toContain('lo escribe Asesoría Letrada');
  });
  it('en Intendencia, una eximición: el decreto', () => {
    const s = elegirSugerido(MODELOS, { inicial: false, tipo: null, oficina: 'INT', textos: ['Eximición de tasas'] });
    expect(s?.modelo.clave).toBe('exim_decreto');
  });
  it('si nada corresponde con seguridad, no sugiere', () => {
    expect(elegirSugerido(MODELOS, { inicial: false, tipo: null, oficina: 'TES', textos: ['Pago a proveedor'] })).toBeNull();
  });
});
