import { describe, expect, it } from 'vitest';

import {
  acomodarFecha,
  acomodarHora,
  completarFecha,
  errorFecha,
  errorHora,
  isoDe,
  leerFecha,
  leerHora,
  semanasDelMes,
  sumarDias,
  sumarMeses,
} from './fechas';

describe('fechas escritas a mano', () => {
  it('lee siempre día/mes/año', () => {
    expect(leerFecha('03/12/2026')).toBe('2026-12-03');
    expect(leerFecha('1/2/2026')).toBe('2026-02-01');
    expect(leerFecha('12/22/2026')).toBe(''); // mes/día/año no se acepta
    expect(leerFecha('31/02/2026')).toBe('');
    expect(leerFecha('29/02/2028')).toBe('2028-02-29');
    expect(leerFecha('22/12/2')).toBe('');
    expect(isoDe(2026, 13, 1)).toBe('');
  });

  it('pone las barras y acepta otros separadores', () => {
    expect(acomodarFecha('22')).toBe('22');
    expect(acomodarFecha('221')).toBe('22/1');
    expect(acomodarFecha('22122026')).toBe('22/12/2026');
    expect(acomodarFecha('1-2-2026')).toBe('1/2/2026');
    expect(acomodarFecha('22/12/20269')).toBe('22/12/2026');
    expect(acomodarFecha('22/')).toBe('22/');
    expect(acomodarFecha('2026-12-22')).toBe('22/12/2026');
    expect(acomodarFecha('hola')).toBe('');
  });

  it('completa ceros y el año de dos cifras', () => {
    expect(completarFecha('1/2/26')).toBe('01/02/2026');
    expect(completarFecha('1/2')).toBe('1/2');
  });

  it('explica el error', () => {
    expect(errorFecha('')).toBe('');
    expect(errorFecha('22/12')).toContain('día/mes/año');
    expect(errorFecha('12/22/2026')).toContain('no existe');
    expect(errorFecha('23/12/2026', undefined, '2026-12-22')).toBe('La fecha no puede ser posterior al 22/12/2026.');
    expect(errorFecha('01/12/2026', '2026-12-02')).toBe('La fecha no puede ser anterior al 02/12/2026.');
    expect(errorFecha('22/12/2026', '2026-12-22', '2026-12-22')).toBe('');
  });

  it('arma el calendario de lunes a domingo', () => {
    expect(sumarDias('2026-12-31', 1)).toBe('2027-01-01');
    expect(sumarMeses('2026-01-31', 1)).toBe('2026-02-28');
    expect(sumarMeses('2026-01-15', -1)).toBe('2025-12-15');
    const semanas = semanasDelMes('2026-12-22'); // el 1/12/2026 es martes
    expect(semanas[0]?.slice(0, 2)).toEqual([null, '2026-12-01']);
    expect(semanas.flat().filter(Boolean)).toHaveLength(31);
    expect(semanas.every((s) => s.length === 7)).toBe(true);
  });

  it('usa hora de 24 horas', () => {
    expect(acomodarHora('1430')).toBe('14:30');
    expect(acomodarHora('7:30')).toBe('7:30');
    expect(leerHora('7:30')).toBe('07:30');
    expect(leerHora('24:00')).toBe('');
    expect(errorHora('25:00')).toContain('00:00 a 23:59');
  });
});
