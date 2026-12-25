import { describe, expect, it } from 'vitest';

import { coordenada, fechaDeConsulta, mover } from './comercio';

describe('comercio', () => {
  it('mueve una parada sin perder ninguna', () => {
    expect(mover(['a', 'b', 'c'], 0, 1)).toEqual(['b', 'a', 'c']);
    expect(mover(['a', 'b', 'c'], 0, -1)).toEqual(['a', 'b', 'c']);
  });

  it('lee una coordenada con coma o con punto', () => {
    expect(coordenada('-31,53')).toBe(-31.53);
    expect(coordenada(' ')).toBeNull();
    expect(coordenada('x')).toBeNaN();
  });

  it('una fecha que no existe en la dirección se reemplaza', () => {
    expect(fechaDeConsulta('2026-02-30', '2026-12-25')).toBe('2026-12-25');
    expect(fechaDeConsulta('2026-02-28', '2026-12-25')).toBe('2026-02-28');
  });
});
