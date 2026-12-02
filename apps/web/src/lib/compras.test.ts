import { describe, expect, it } from 'vitest';

import { adjudicadosPorPresupuesto, cantidadLegible, precioLegible, precioParaCampo, type PedidoApi } from './compras';

describe('cantidadLegible', () => {
  it('saca los ceros de más y usa coma decimal y punto de miles', () => {
    expect(cantidadLegible('50.000')).toBe('50');
    expect(cantidadLegible('2.500')).toBe('2,5');
    expect(cantidadLegible('1500.250')).toBe('1.500,25');
  });
});

describe('precioLegible', () => {
  it('muestra de 2 a 4 decimales, como el cuadro comparativo', () => {
    expect(precioLegible('1772.0000')).toBe('$ 1.772,00');
    expect(precioLegible('38532.2000')).toBe('$ 38.532,20');
    expect(precioLegible('10145.4596')).toBe('$ 10.145,4596');
    expect(precioLegible(null)).toBe('');
  });

  it('precarga el campo sin puntos de miles', () => {
    expect(precioParaCampo('38532.2000')).toBe('38532,20');
    expect(precioParaCampo(undefined)).toBe('');
  });
});

describe('adjudicadosPorPresupuesto', () => {
  it('cuenta los artículos adjudicados a cada presupuesto', () => {
    const pedido = {
      presupuestos: [{ id: 'p1' }, { id: 'p2' }, { id: 'p3' }],
      items: [{ adjudicado_a: 'p1' }, { adjudicado_a: 'p1' }, { adjudicado_a: 'p3' }],
    } as unknown as PedidoApi;
    expect(adjudicadosPorPresupuesto(pedido).map((x) => [x.presupuesto.id, x.items])).toEqual([
      ['p1', 2],
      ['p3', 1],
    ]);
  });
});
