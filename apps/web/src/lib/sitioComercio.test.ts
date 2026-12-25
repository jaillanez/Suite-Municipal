import { describe, expect, it } from 'vitest';

import { rutaDelSitio } from './sitioComercio';

describe('pedidos del sitio de Comercio', () => {
  it('deja pasar solo lo que usa el sitio', () => {
    expect(rutaDelSitio('POST', ['solicitudes'])).toBe('solicitudes');
    expect(rutaDelSitio('GET', ['solicitudes', 'seguimiento', 'SOL-AAAA-2222'])).toBe(
      'solicitudes/seguimiento/SOL-AAAA-2222',
    );
    expect(rutaDelSitio('POST', ['solicitudes', 'SOL-AAAA-2222', 'documento'])).not.toBeNull();
    expect(rutaDelSitio('GET', ['habilitaciones', 'verificar', 'HAB-AAAA-2222'])).not.toBeNull();
  });

  it('rechaza el resto', () => {
    expect(rutaDelSitio('GET', ['solicitudes'])).toBeNull();
    expect(rutaDelSitio('DELETE', ['solicitudes'])).toBeNull();
    expect(rutaDelSitio('GET', ['habilitaciones', 'verificar', '..'])).toBeNull();
    expect(rutaDelSitio('GET', ['solicitudes', 'seguimiento', 'a/../../x'])).toBeNull();
    expect(rutaDelSitio('GET', ['portal', 'solicitudes'])).toBeNull();
  });
});
