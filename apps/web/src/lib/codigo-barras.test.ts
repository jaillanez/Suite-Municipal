import { describe, expect, it } from 'vitest';

import { code128 } from './codigo-barras';

describe('código de barras Code 128', () => {
  it('arma las barras: inicio, un símbolo por par, control y fin', () => {
    const { barras, ancho } = code128('1908202700000121');
    // 10 símbolos de 11 módulos y el de fin, de 13.
    expect(ancho).toBe(10 * 11 + 13);
    expect(barras).toHaveLength(10 * 3 + 4);
    expect(barras[0]).toEqual({ x: 0, ancho: 2 });
  });

  it('no acepta letras ni una cantidad impar', () => {
    expect(() => code128('123')).toThrow();
    expect(() => code128('12A4')).toThrow();
  });
});
