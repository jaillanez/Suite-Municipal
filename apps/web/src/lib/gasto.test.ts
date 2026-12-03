import { describe, expect, it } from 'vitest';

import { centavos, estadoEtapa, estadoPaso, importeParaCampo } from './gasto';

describe('gasto', () => {
  it('lee importes en formato argentino como centavos', () => {
    expect(centavos('1.123.303,74')).toBe(112330374);
    expect(centavos('50.000')).toBe(5000000);
    expect(centavos('1772,5')).toBe(177250);
    expect(centavos('1123303.74')).toBe(112330374);
    expect(centavos('$ 10')).toBe(1000);
    expect(centavos('')).toBeNull();
    expect(centavos('1,234')).toBeNull();
    expect(centavos('abc')).toBeNull();
  });

  it('ubica cada paso respecto del actual', () => {
    expect(estadoPaso('preventiva', 'intervencion')).toBe('hecho');
    expect(estadoPaso('intervencion', 'intervencion')).toBe('actual');
    expect(estadoPaso('decreto', 'intervencion')).toBe('pendiente');
    expect(estadoPaso('decreto', 'autorizado')).toBe('hecho');
  });

  it('ubica las etapas después del decreto', () => {
    expect(estadoEtapa('recepcion', 'facturas')).toBe('hecho');
    expect(estadoEtapa('facturas', 'facturas')).toBe('actual');
    expect(estadoEtapa('compromiso', 'facturas')).toBe('pendiente');
    expect(estadoEtapa('compromiso', 'comprometido')).toBe('hecho');
  });

  it('precarga importes con coma', () => {
    expect(importeParaCampo('50000.00')).toBe('50000,00');
  });
});
