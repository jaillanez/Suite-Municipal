import { describe, expect, it } from 'vitest';

import { unirDictado } from './dictado';

describe('unirDictado', () => {
  it('en un campo vacío empieza con mayúscula', () => {
    expect(unirDictado('', 'compra de resmas para contaduría')).toBe('Compra de resmas para contaduría');
  });
  it('agrega a lo escrito con un espacio', () => {
    expect(unirDictado('Compra de resmas', 'para contaduría')).toBe('Compra de resmas para contaduría');
    expect(unirDictado('Compra de resmas  ', ' para   contaduría ')).toBe('Compra de resmas para contaduría');
  });
  it('después de un punto empieza con mayúscula', () => {
    expect(unirDictado('Compra de resmas.', 'urgente')).toBe('Compra de resmas. Urgente');
  });
  it('no se pasa del largo máximo', () => {
    expect(unirDictado('abc', 'defgh', 6)).toBe('abc de');
  });
  it('una frase vacía no cambia nada', () => {
    expect(unirDictado('Asunto', '   ')).toBe('Asunto');
  });
});
