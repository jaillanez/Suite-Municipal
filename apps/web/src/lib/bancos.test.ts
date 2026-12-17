import { describe, expect, it } from 'vitest';

import { aCentavos, claseSentido, fechaValida, leerMes, porGrupo, primeroDelMes, sumar } from './bancos';

describe('bancos y caja', () => {
  it('suma importes con signo sin coma flotante', () => {
    expect(aCentavos('-1500.5')).toBe(-150050n);
    expect(sumar(['0.10', '0.20'])).toBe('0.30');
    expect(sumar(['100000.00', '-117650.00'])).toBe('-17650.00');
    expect(sumar([])).toBe('0.00');
  });

  it('colorea según entre o salga plata', () => {
    expect(claseSentido('-1.00')).toContain('error');
    expect(claseSentido('1.00')).toContain('exito');
  });

  it('lee fechas de los filtros', () => {
    expect(primeroDelMes('2026-12-04')).toBe('2026-12-01');
    expect(fechaValida('2026-02-28')).toBe('2026-02-28');
    expect(fechaValida('2026-02-31')).toBeNull();
    expect(fechaValida('04/12/2026')).toBeNull();
    expect(fechaValida(undefined)).toBeNull();
  });
});

describe('porGrupo', () => {
  it('agrupa las filas de vínculos contables sin cambiar su orden', () => {
    const fila = (clave: string, grupo: string) => ({ clave, grupo, nombre: clave, cuenta: null });
    const grupos = porGrupo([
      fila('banco:1', 'Cuentas bancarias'),
      fila('tipo:pago', 'Movimientos del libro banco'),
      fila('banco:2', 'Cuentas bancarias'),
    ]);
    expect(grupos.map(([g, f]) => [g, f.map((x) => x.clave)])).toEqual([
      ['Cuentas bancarias', ['banco:1', 'banco:2']],
      ['Movimientos del libro banco', ['tipo:pago']],
    ]);
  });
});

describe("leerMes", () => {
  it("lee el mes del selector y rechaza lo inválido", () => {
    expect(leerMes("2026-11")).toEqual([2026, 11]);
    expect(leerMes("2026-13")).toBeNull();
    expect(leerMes("11/2026")).toBeNull();
    expect(leerMes(undefined)).toBeNull();
  });
});
