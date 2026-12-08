import { describe, expect, it } from 'vitest';

import { deCentavos, ladoSaldo, periodo, sinSigno, totalesFormulario } from './diario';

const linea = (debe: string, haber: string) => ({ cuenta: 'cuenta:x', debe, haber, detalle: '' });

describe('libro diario', () => {
  it('toma el período de la URL o, si no, el año hasta hoy', () => {
    expect(periodo('2026-12-08')).toEqual({ desde: '2026-01-01', hasta: '2026-12-08' });
    expect(periodo('2026-12-08', '2026-11-01', '2026-11-30')).toEqual({ desde: '2026-11-01', hasta: '2026-11-30' });
    expect(periodo('2026-12-08', '31/11/2026', 'x')).toEqual({ desde: '2026-01-01', hasta: '2026-12-08' });
  });

  it('suma lo que se está cargando sin coma flotante y marca los importes mal escritos', () => {
    const t = totalesFormulario([linea('1.234,56', ''), linea('', '1234.56'), linea('0,10', ''), linea('', 'abc')]);
    expect(t.debe).toBe(123466n);
    expect(t.haber).toBe(123456n);
    expect(t.invalidas).toEqual([4]);
    expect(deCentavos(t.debe - t.haber)).toBe('0.10');
    expect(deCentavos(-5n)).toBe('-0.05');
  });

  it('dice de qué lado queda el saldo', () => {
    expect(ladoSaldo('150.00')).toBe('deudor');
    expect(ladoSaldo('-150.00')).toBe('acreedor');
    expect(ladoSaldo('0.00')).toBeNull();
    expect(sinSigno('-150.00')).toBe('150.00');
  });
});
