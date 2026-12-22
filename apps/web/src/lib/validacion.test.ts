import { describe, expect, it } from 'vitest';

import { mensajeValidacion } from './validacion';

const texto = { tipo: 'text', largo: 0 };

describe('avisos del navegador en castellano', () => {
  it('dice qué falta según el tipo de campo', () => {
    expect(mensajeValidacion({ valueMissing: true }, texto)).toBe('Completá este campo.');
    expect(mensajeValidacion({ valueMissing: true }, { tipo: 'file', largo: 0 })).toBe('Elegí un archivo.');
    expect(mensajeValidacion({ valueMissing: true }, { tipo: 'select-one', largo: 0 })).toContain('opción');
  });

  it('explica límites y formatos', () => {
    expect(mensajeValidacion({ rangeOverflow: true }, { tipo: 'number', largo: 2, max: '60' })).toBe(
      'El valor tiene que ser 60 o menos.',
    );
    expect(mensajeValidacion({ tooShort: true }, { tipo: 'password', largo: 3, minLargo: 10 })).toContain('al menos 10');
    const formato = (patron: string, titulo = '') =>
      mensajeValidacion({ patternMismatch: true }, { ...texto, patron, titulo });
    expect(formato('\\d{1,6}')).toBe('Escribí hasta 6 números, sin puntos ni espacios.');
    expect(formato('\\d{4}')).toBe('Escribí 4 números, sin puntos ni espacios.');
    expect(formato('[A-Za-z0-9]{2,12}')).toBe('Escribí entre 2 y 12 letras o números, sin puntos ni espacios.');
    expect(formato('\\d+([.]\\d+)*')).toBe('Lo escrito no tiene el formato pedido.');
    expect(formato('x', 'Así: 20-12345678-9')).toBe('Así: 20-12345678-9');
  });
});
