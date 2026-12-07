import { describe, expect, it } from 'vitest';

import { claseEtapa, estadoEtapaPago, netoEnCentavos, porcentaje, textoVigencia, versionVigente } from './tesoreria';

describe('tesorería', () => {
  it('ubica cada paso respecto de la etapa actual', () => {
    expect(estadoEtapaPago('orden', 'intervencion')).toBe('hecho');
    expect(estadoEtapaPago('intervencion', 'intervencion')).toBe('actual');
    expect(estadoEtapaPago('pago', 'intervencion')).toBe('pendiente');
    // Pagos y recibos son el mismo paso.
    expect(estadoEtapaPago('pago', 'recibos')).toBe('actual');
    expect(estadoEtapaPago('pago', 'pagada')).toBe('hecho');
  });

  it('muestra alícuotas sin ceros de más', () => {
    expect(porcentaje('2.5000')).toBe('2,5 %');
    expect(porcentaje('3.0000')).toBe('3 %');
    expect(porcentaje('1.7525')).toBe('1,7525 %');
  });

  it('calcula el neto en centavos sin coma flotante', () => {
    expect(netoEnCentavos('50000.00', ['1.250,00', '0'])).toBe(4875000);
    expect(netoEnCentavos('695350.00', ['17383,75', ''])).toBe(67796625);
    expect(netoEnCentavos('100.00', ['abc'])).toBeNull();
  });

  it('elige el color de la etapa', () => {
    expect(claseEtapa('pagada')).toContain('exito');
    expect(claseEtapa(null)).toContain('suave');
  });

  it('describe la vigencia y elige la versión de una fecha', () => {
    expect(textoVigencia('2026-01-01', null)).toBe('desde el 01/01/2026');
    expect(textoVigencia('2026-01-01', '2026-06-30')).toBe('del 01/01/2026 al 30/06/2026');
    const versiones = [
      { id: 'b', desde: '2026-07-01', hasta: null },
      { id: 'a', desde: '2026-01-01', hasta: '2026-06-30' },
    ];
    expect(versionVigente(versiones, '2026-06-30')?.id).toBe('a');
    expect(versionVigente(versiones, '2026-07-01')?.id).toBe('b');
    expect(versionVigente(versiones, '2025-12-31')).toBeNull();
  });
});
