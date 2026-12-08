import { describe, expect, it } from 'vitest';

import { lecturaTexto, nombreUnidad, valorCampo, type UnidadApi } from './flota';

const unidad: UnidadApi = {
  id: 'u1',
  codigo_qr: 'ABCDEFGHJK',
  codigo: 'FL-COR-CA-001',
  dominio: 'AB123CD',
  dominio_visible: 'AB 123 CD',
  estado: 'ACTIVA',
  tipo: 'CAMION',
  tipo_nombre: 'Camión',
  marca: 'Ford',
  modelo: 'Cargo',
  anio: 2015,
  color: '',
  nro_motor: '',
  nro_chasis: '',
  titular: '',
  sede: 'Corralón',
  area_asignada: '',
  criticidad: 'ALTA',
  tipo_medidor: 'HOROMETRO',
  padre_id: null,
  foto_principal_id: null,
  creada_en: '2026-12-08T10:00:00Z',
};

describe('flota', () => {
  it('nombra la unidad por código y patente, o por lo que tenga', () => {
    expect(nombreUnidad(unidad)).toBe('FL-COR-CA-001 · AB 123 CD');
    expect(nombreUnidad({ codigo: null, dominio_visible: 'AB 123 CD' })).toBe('AB 123 CD');
    expect(nombreUnidad({ codigo: null, dominio_visible: '' })).toBe('Unidad sin patente');
  });

  it('muestra la lectura con su unidad', () => {
    expect(lecturaTexto(120500, 'ODOMETRO')).toBe('120.500 km');
    expect(lecturaTexto(850, 'HOROMETRO')).toBe('850 horas');
  });

  it('muestra los campos con sus textos', () => {
    expect(valorCampo(unidad, 'dominio')).toBe('AB 123 CD');
    expect(valorCampo(unidad, 'tipo')).toBe('Camión');
    expect(valorCampo(unidad, 'criticidad')).toBe('Alta');
    expect(valorCampo(unidad, 'tipo_medidor')).toBe('Horómetro (horas)');
    expect(valorCampo(unidad, 'anio')).toBe('2015');
    expect(valorCampo(unidad, 'padre_id')).toBe('');
  });
});
