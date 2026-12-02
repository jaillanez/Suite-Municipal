import { describe, expect, it } from 'vitest';

import { aDecimal, aTexto, ejercicioElegido, type EjercicioApi, pesos, porcentaje } from './presupuesto';

describe('pesos', () => {
  it('formatea en pesos argentinos sin errores de redondeo', () => {
    expect(pesos('36475747610.00')).toBe('$ 36.475.747.610,00');
    expect(pesos('0.1')).toBe('$ 0,10');
    expect(pesos('1500')).toBe('$ 1.500,00');
    expect(pesos('-250.5')).toBe('-$ 250,50');
    expect(pesos(null)).toBe('');
  });
});

describe('porcentaje', () => {
  it('muestra signo y coma decimal', () => {
    expect(porcentaje('12.5')).toBe('+12,50 %');
    expect(porcentaje('-3')).toBe('-3,00 %');
    expect(porcentaje('0')).toBe('0,00 %');
    expect(porcentaje(null)).toBe('—');
  });
});

describe('aDecimal', () => {
  it('entiende los formatos habituales', () => {
    expect(aDecimal('1.234,56')).toBe('1234.56');
    expect(aDecimal('1234,5')).toBe('1234.5');
    expect(aDecimal('1234.56')).toBe('1234.56');
    expect(aDecimal('$ 1.500')).toBe('1500');
    expect(aDecimal('1.500.000')).toBe('1500000');
    expect(aDecimal('1500')).toBe('1500');
  });

  it('rechaza lo que no es un importe', () => {
    expect(aDecimal('')).toBeNull();
    expect(aDecimal('abc')).toBeNull();
    expect(aDecimal('-5')).toBeNull();
    expect(aDecimal('1,234')).toBeNull();
  });

  it('aTexto vuelve al formato de carga', () => {
    expect(aTexto('1500.00')).toBe('1500,00');
    expect(aTexto(null)).toBe('');
  });
});

describe('ejercicioElegido', () => {
  const base = { estado_etiqueta: '', pauta_porcentaje: '0', version: 0, actualizado_en: '', actualizado_por: '' };
  const ejercicios: EjercicioApi[] = [
    { ...base, anio: 2028, estado: 'cerrado' },
    { ...base, anio: 2027, estado: 'preparacion' },
  ];

  it('elige el pedido, si no el que está en preparación', () => {
    expect(ejercicioElegido(ejercicios, '2028')?.anio).toBe(2028);
    expect(ejercicioElegido(ejercicios)?.anio).toBe(2027);
    expect(ejercicioElegido(ejercicios, '1999')?.anio).toBe(2027);
    expect(ejercicioElegido([])).toBeNull();
  });
});
