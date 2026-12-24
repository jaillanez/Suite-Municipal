import { describe, expect, it } from 'vitest';

import {
  cantidadInforme,
  type CuotaApi,
  fechaInicial,
  type NormaApi,
  numeroVisible,
  porAnio,
  porGrupo,
  sumar,
  type ValorApi,
  valorVisible,
} from './rentas';

const norma = (vigente_desde: string) => ({ vigente_desde }) as NormaApi;

describe('valores de Rentas', () => {
  it('muestra el número con miles y sin ceros de más', () => {
    expect(numeroVisible('1550.00')).toBe('1.550');
    expect(numeroVisible('0.25')).toBe('0,25');
    expect(numeroVisible('82.50')).toBe('82,5');
  });

  it('agrega la unidad', () => {
    expect(valorVisible('utm', '110.00')).toBe('110 UTM');
    expect(valorVisible('porcentaje', '25.00')).toBe('25 %');
    expect(valorVisible('pesos', '30000000.00')).toBe('$ 30.000.000,00');
    expect(valorVisible('cantidad', '6.00')).toBe('6');
  });

  it('agrupa en orden y deja afuera los grupos vacíos', () => {
    const v = (codigo: string, grupo: string) => ({ codigo, grupo }) as ValorApi;
    const r = porGrupo({ a: 'Primero', b: 'Vacío', c: 'Último' }, [v('1', 'c'), v('2', 'a')]);
    expect(r.map((g) => g.titulo)).toEqual(['Primero', 'Último']);
  });
});

describe('fechaInicial', () => {
  it('es hoy si ya rige alguna norma y, si no, el primer día con valores', () => {
    expect(fechaInicial([norma('2028-01-01'), norma('2027-01-01')], '2027-03-05')).toBe('2027-03-05');
    expect(fechaInicial([norma('2028-01-01'), norma('2027-01-01')], '2026-12-24')).toBe('2027-01-01');
    expect(fechaInicial([], '2026-12-24')).toBe('2026-12-24');
  });

  it('suma importes sin perder centavos', () => {
    expect(sumar(['0.10', '0.20', '1900.00'])).toBe('1900.30');
    expect(sumar([])).toBe('0.00');
  });
});

describe('contribuyentes', () => {
  it('agrupa las cuotas por año y cuenta las que no tienen fecha de pago', () => {
    const c = (anio: number, cuota: number, pagada_el: string | null) => ({ anio, cuota, pagada_el }) as CuotaApi;
    const r = porAnio([c(2026, 2, null), c(2026, 1, '2026-01-10'), c(2025, 12, '2025-12-10')]);
    expect(r.map((a) => [a.anio, a.cuotas.length, a.sinPago])).toEqual([
      [2026, 2, 1],
      [2025, 1, 0],
    ]);
  });

  it('dice qué trae cada informe, en singular y plural', () => {
    expect(cantidadInforme('padron', 1)).toBe('1 inmueble');
    expect(cantidadInforme('planes', 269)).toBe('269 planes');
  });
});
