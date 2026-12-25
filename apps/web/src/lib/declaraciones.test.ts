import { describe, expect, it } from 'vitest';

import { cuerpoDeclaracion, cuitConGuiones, DatoInvalido, pasoDdjj } from './declaraciones';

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

describe('pasoDdjj', () => {
  const lista = { completar: [], firmada: true, faltaPapel: false, observada: false };

  it('sigue en lo primero que falta', () => {
    expect(pasoDdjj({ ...lista, completar: ['declarado', 'firmante'] }).paso).toBe('declarado');
    expect(pasoDdjj({ ...lista, firmada: false, faltaPapel: true }).paso).toBe('firmar');
    expect(pasoDdjj({ ...lista, faltaPapel: true }).paso).toBe('papeles');
    expect(pasoDdjj(lista).paso).toBe('presentar');
  });

  it('una observada abre el resumen, para elegir qué cambiar', () => {
    expect(pasoDdjj({ ...lista, firmada: false, observada: true }).paso).toBe('presentar');
  });

  it('deja volver, pero no saltear datos sin completar', () => {
    const d = { ...lista, completar: ['firmante' as const] };
    expect(pasoDdjj(d, 'comercio')).toEqual({ paso: 'comercio', hasta: 2 });
    expect(pasoDdjj(d, 'presentar')).toEqual({ paso: 'firmante', hasta: 2 });
    expect(pasoDdjj(lista, 'cualquiera').paso).toBe('presentar');
  });
});
