import { describe, expect, it } from 'vitest';

import { cuerpoDeclaracion, cuitConGuiones, DatoInvalido } from './declaraciones';

function formulario(datos: Record<string, string>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(datos)) f.set(k, v);
  return f;
}

describe('cuerpoDeclaracion', () => {
  it('pasa los importes escritos a la argentina sin perder centavos', () => {
    expect(cuerpoDeclaracion(formulario({ importe: '$ 12.500.000,05' })).importe).toBe('12500000.05');
  });

  it('un importe vacío no se manda; uno mal escrito se avisa', () => {
    expect(cuerpoDeclaracion(formulario({ importe: ' ' }))).not.toHaveProperty('importe');
    expect(() => cuerpoDeclaracion(formulario({ importe: '12,5 millones' }))).toThrow(DatoInvalido);
    expect(() => cuerpoDeclaracion(formulario({ ventas: '-3' }))).toThrow(DatoInvalido);
  });

  it('la cantidad de alumnos es un número entero', () => {
    expect(cuerpoDeclaracion(formulario({ alumnos: '120' })).alumnos).toBe(120);
    expect(() => cuerpoDeclaracion(formulario({ alumnos: '12,5' }))).toThrow(DatoInvalido);
  });
});

it('muestra el CUIT con guiones', () => {
  expect(cuitConGuiones('30500000003')).toBe('30-50000000-3');
});
