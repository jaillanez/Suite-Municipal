import { describe, expect, it } from 'vitest';

import { type CargoApi, descripcion, leerDecimal, marcaAntena, medida, sumar, vaEnPlan, verElegido } from './antenas';

describe('antenas', () => {
  it('suma importes sin perder centavos', () => {
    expect(sumar(['0.10', '0.20', '2850000.00'])).toBe('2850000.30');
    expect(sumar([])).toBe('0.00');
  });

  it('muestra las medidas como se escriben', () => {
    expect([medida('32.00'), medida('4.50'), medida('100.00'), medida(null)]).toEqual(['32', '4,5', '100', '']);
  });

  it('describe la antena con lo que se sabe, sin suponer el resto', () => {
    expect(descripcion({ tipo_etiqueta: 'Torre', altura: '45.00', equipos: null, lugar_etiqueta: '' })).toBe('Torre · 45 m');
    expect(descripcion({ tipo_etiqueta: '', altura: null, equipos: null, lugar_etiqueta: '' })).toBe('Tipo sin cargar');
  });

  it('no dice «habilitada» de una que venía de antes', () => {
    expect(marcaAntena({ estado: 'habilitada', existente: true }).etiqueta).toBe('Ya instalada');
    expect(marcaAntena({ estado: 'habilitada', existente: false }).etiqueta).toBe('Habilitada');
    expect(marcaAntena({ estado: 'baja', existente: true }).etiqueta).toBe('Dada de baja');
  });

  it('lee números con coma o punto', () => {
    expect([leerDecimal('-31,53'), leerDecimal(' 4.5 '), leerDecimal(''), leerDecimal('alto')]).toEqual(['-31.53', '4.5', '', null]);
  });

  it('deja en un plan solo lo que corresponde', () => {
    const c = (tipo: CargoApi['tipo'], estado: CargoApi['estado']) => ({ tipo, estado }) as CargoApi;
    expect(vaEnPlan(c('anual', 'vencido'), true)).toBe(true);
    expect(vaEnPlan(c('anual', 'pendiente'), true)).toBe(false);
    expect(vaEnPlan(c('anual', 'pendiente'), false)).toBe(true);
    expect(vaEnPlan(c('obra', 'pendiente'), false)).toBe(false);
  });

  it('ignora un filtro inventado', () => {
    expect(verElegido('x')).toBe('activas');
    expect(verElegido('faltan')).toBe('faltan');
  });
});
