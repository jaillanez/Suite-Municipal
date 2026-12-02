import { describe, expect, it } from 'vitest';

import { archivosDesdeFormulario, folios, leerFojas, nombreOficina, tamanoLegible } from './expedientes';

const LIMITES = { maxArchivos: 2, maxMb: 1, totalMb: 1 };

describe('folios', () => {
  it('muestra una foja o un rango', () => {
    expect(folios(3, 3)).toBe('fs. 3');
    expect(folios(3, 5)).toBe('fs. 3 a 5');
    expect(folios(null, null)).toBe('');
  });
});

describe('nombreOficina', () => {
  it('busca por código y si no está devuelve el código', () => {
    const oficinas = [{ codigo: 'CONT', nombre: 'Contaduría' }];
    expect(nombreOficina(oficinas, 'CONT')).toBe('Contaduría');
    expect(nombreOficina(oficinas, 'XX')).toBe('XX');
  });
});

describe('tamanoLegible', () => {
  it('usa B, KB y MB con coma decimal', () => {
    expect(tamanoLegible(800)).toBe('800 B');
    expect(tamanoLegible(1536)).toBe('1,5 KB');
    expect(tamanoLegible(3 * 1024 * 1024)).toBe('3 MB');
  });
});

describe('leerFojas', () => {
  it('acepta enteros de 1 a 500', () => {
    expect(leerFojas('3')).toBe(3);
    expect(leerFojas(' 12 ')).toBe(12);
    expect(leerFojas('0')).toBeNull();
    expect(leerFojas('0', 0)).toBe(0);
    expect(leerFojas('501')).toBeNull();
    expect(leerFojas('2,5')).toBeNull();
    expect(leerFojas('')).toBeNull();
  });
});

describe('archivosDesdeFormulario', () => {
  it('convierte a base64 e ignora el campo vacío', async () => {
    const datos = new FormData();
    datos.append('archivos', new File(['%PDF-1.7'], 'nota.pdf', { type: 'application/pdf' }));
    datos.append('archivos', new File([], ''));
    const r = await archivosDesdeFormulario(datos, LIMITES);
    expect(r).toEqual({
      ok: true,
      archivos: [{ nombre_archivo: 'nota.pdf', contenido_base64: Buffer.from('%PDF-1.7').toString('base64') }],
    });
  });

  it('controla cantidad y tamaño', async () => {
    const muchos = new FormData();
    for (const n of ['a', 'b', 'c']) muchos.append('archivos', new File(['x'], `${n}.pdf`));
    expect(await archivosDesdeFormulario(muchos, LIMITES)).toEqual({
      ok: false,
      mensaje: 'Se pueden adjuntar hasta 2 archivos por actuación.',
    });
    const grande = new FormData();
    grande.append('archivos', new File([new Uint8Array(1024 * 1024 + 1)], 'grande.pdf'));
    expect(await archivosDesdeFormulario(grande, LIMITES)).toEqual({
      ok: false,
      mensaje: 'grande.pdf: el archivo supera 1 MB.',
    });
    const total = new FormData();
    total.append('archivos', new File([new Uint8Array(600 * 1024)], 'a.pdf'));
    total.append('archivos', new File([new Uint8Array(600 * 1024)], 'b.pdf'));
    expect(await archivosDesdeFormulario(total, LIMITES)).toEqual({
      ok: false,
      mensaje: 'Entre todos los archivos no pueden superar 1 MB.',
    });
  });
});
