import { describe, expect, it } from 'vitest';

import { acomodarEnFilas, ladosFlecha } from './acomodar';

describe('acomodarEnFilas', () => {
  it('pone las cajas en filas de cuatro siguiendo las flechas', () => {
    const nodos = [
      { id: '16', clase: 'fin' as const },
      { id: '15', clase: 'inicio' as const },
      ...Array.from({ length: 7 }, (_, i) => ({ id: String(i + 1), clase: 'paso' as const })),
    ];
    const orden = ['15', '1', '2', '3', '4', '5', '6', '7', '16'];
    const flechas = orden.slice(1).map((t, i) => ({ source: orden[i]!, target: t }));
    const p = acomodarEnFilas(nodos, flechas);
    // Primera fila: Inicio y los pasos 1 a 3; segunda: 4 a 7; tercera: el Fin.
    expect(new Set(['1', '2', '3'].map((id) => p[id]!.y)).size).toBe(1);
    expect(p['15']!.y).toBeLessThan(p['4']!.y);
    expect(p['4']!.y).toBeGreaterThan(p['3']!.y);
    expect(p['4']!.x).toBe(0); // vuelve a la primera columna
    expect(new Set(['4', '5', '6', '7'].map((id) => p[id]!.y)).size).toBe(1);
    expect(p['16']!.y).toBeGreaterThan(p['7']!.y);
    expect(p['2']!.x).toBeGreaterThan(p['1']!.x);
  });

  it('las cajas sueltas van al final', () => {
    const p = acomodarEnFilas(
      [
        { id: '1', clase: 'inicio' },
        { id: '9', clase: 'paso' },
        { id: '2', clase: 'fin' },
      ],
      [{ source: '1', target: '2' }],
    );
    expect(p['9']!.x).toBeGreaterThan(p['2']!.x);
  });
});

describe('ladosFlecha', () => {
  it('en la misma fila va de costado; a la fila siguiente, baja', () => {
    expect(ladosFlecha({ x: 0, y: 0 }, { x: 300, y: 10 })).toEqual(['r', 'l']);
    expect(ladosFlecha({ x: 1200, y: 0 }, { x: 0, y: 210 })).toEqual(['b', 't']);
    expect(ladosFlecha({ x: 0, y: 200 }, { x: 300, y: 0 })).toEqual(['t', 'b']);
  });
});
