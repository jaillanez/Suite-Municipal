import { describe, expect, it } from 'vitest';

import { cuentasSuperiores, type CuentaApi } from './contabilidad';

const base: Omit<CuentaApi, 'id' | 'codigo' | 'imputable' | 'activo'> = {
  nombre: 'x',
  padre_id: null,
  nivel: 1,
  tiene_hijas: false,
  actualizado_en: '2026-12-02T10:00:00Z',
  actualizado_por: 'prueba',
};

describe('cuentasSuperiores', () => {
  it('ofrece solo cuentas activas que no son imputables', () => {
    const cuentas: CuentaApi[] = [
      { ...base, id: '1', codigo: '1', imputable: false, activo: true },
      { ...base, id: '2', codigo: '1.1', imputable: true, activo: true },
      { ...base, id: '3', codigo: '2', imputable: false, activo: false },
    ];
    expect(cuentasSuperiores(cuentas).map((c) => c.codigo)).toEqual(['1']);
  });
});
