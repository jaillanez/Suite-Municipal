import { describe, expect, it } from 'vitest';

import { centavos, estadoEtapa, estadoPaso, importeParaCampo, numeroParaCampo, sumarCantidades } from './gasto';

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
    expect(estadoEtapa('orden_compra', 'recepcion')).toBe('hecho');
    expect(estadoEtapa('compromiso', 'sin_entregas')).toBe('hecho');
    expect(estadoEtapa('recepcion', 'facturas')).toBe('hecho');
    expect(estadoEtapa('facturas', 'facturas')).toBe('actual');
    expect(estadoEtapa('compromiso', 'facturas')).toBe('pendiente');
    expect(estadoEtapa('compromiso', 'comprometido')).toBe('hecho');
  });

  it('suma cantidades con hasta tres decimales sin perder precisión', () => {
    expect(sumarCantidades([])).toBe('0.000');
    expect(sumarCantidades(['20.000', '0.500'])).toBe('20.500');
    expect(sumarCantidades(['0.1', '0.2'])).toBe('0.300');
    expect(numeroParaCampo('20.500')).toBe('20,5');
    expect(numeroParaCampo('1000.0000')).toBe('1000');
  });

  it('precarga importes con coma', () => {
    expect(importeParaCampo('50000.00')).toBe('50000,00');
  });
});
