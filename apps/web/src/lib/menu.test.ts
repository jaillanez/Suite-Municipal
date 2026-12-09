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
      '/habilitaciones',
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
      '/habilitaciones',
      '/configuracion',
    ]);
  });

  it('no muestra nada sin permisos', () => {
    expect(menuPara([])).toEqual([]);
  });
});

describe('mensajeAviso', () => {
  it('traduce códigos conocidos e ignora el resto', () => {
    expect(mensajeAviso('sesion-cerrada')).toMatch(/Cerraste/);
    expect(mensajeAviso('<script>')).toBeNull();
    expect(mensajeAviso(['sesion-cerrada'])).toBeNull();
    expect(mensajeAviso(undefined)).toBeNull();
  });
});
