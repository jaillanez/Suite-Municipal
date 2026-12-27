import { describe, expect, it } from 'vitest';

import { mensajeAviso } from './avisos';
import { menuPara } from './menu';

describe('menuPara', () => {
  it('muestra las secciones a quien puede ingresar', () => {
    expect(menuPara(['ingresar']).map((i) => i.ruta)).toEqual([
      '/inicio',
      '/expedientes',
      '/compras',
      '/gasto',
      '/tesoreria',
      '/contabilidad',
      '/presupuesto',
      '/flota',
      '/rentas',
      '/comercio',
      '/antenas',
      '/configuracion',
    ]);
  });

  it('muestra Proveedores solo a quien revisa el registro', () => {
    expect(menuPara(['ingresar', 'revisar_proveedores']).map((i) => i.ruta)).toEqual([
      '/inicio',
      '/expedientes',
      '/compras',
      '/gasto',
      '/tesoreria',
      '/registro-proveedores',
      '/contabilidad',
      '/presupuesto',
      '/flota',
      '/rentas',
      '/comercio',
      '/antenas',
      '/configuracion',
    ]);
  });

  it('a la empresa de afuera le muestra solo Antenas', () => {
    expect(menuPara(['operar_antenas']).map((i) => i.ruta)).toEqual(['/antenas']);
  });

  it('no muestra nada sin permisos', () => {
    expect(menuPara([])).toEqual([]);
  });
});

describe('mensajeAviso', () => {
  it('traduce códigos conocidos e ignora el resto', () => {
    expect(mensajeAviso('login-cancelado')).toMatch(/No se completó/);
    expect(mensajeAviso('<script>')).toBeNull();
    expect(mensajeAviso(['login-cancelado'])).toBeNull();
    expect(mensajeAviso(undefined)).toBeNull();
  });
});
