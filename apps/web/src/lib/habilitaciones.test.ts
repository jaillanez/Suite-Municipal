import { describe, expect, it } from 'vitest';

import { archivosDesdeFormulario, claseEstado, cuerpoSolicitud, tamano, vistaPreviaDecreto } from './habilitaciones';

describe('cuerpoSolicitud', () => {
  it('arma el cuerpo con los campos y los archivos elegidos (ignora los vacíos)', async () => {
    const datos = new FormData();
    datos.set('titular_nombre', '  Ana ');
    datos.set('razon_social', 'PRUEBA SRL');
    datos.set('archivo:doc-1', new File(['%PDF-1.4'], 'dni.pdf'));
    datos.set('archivo:doc-2', new File([], ''));
    const cuerpo = await cuerpoSolicitud(datos);
    expect(cuerpo.titular_nombre).toBe('Ana');
    expect(cuerpo.nombre_fantasia).toBe('');
    expect(cuerpo.apodo).toBe('');
    expect(cuerpo.archivos).toEqual([
      { documento_id: 'doc-1', nombre_archivo: 'dni.pdf', contenido_base64: Buffer.from('%PDF-1.4').toString('base64') },
    ]);
  });

  it('sin archivos devuelve una lista vacía', async () => {
    expect(await archivosDesdeFormulario(new FormData())).toEqual([]);
  });
});

describe('vistaPreviaDecreto', () => {
  it('reemplaza los campos conocidos y deja los demás', () => {
    expect(vistaPreviaDecreto('Decreto {numero}/{anio} de {nombre} {otro}', { numero: '5', anio: '2026', nombre: 'X' })).toBe(
      'Decreto 5/2026 de X {otro}',
    );
  });
});

describe('presentación', () => {
  it('colorea por estado', () => {
    expect(claseEstado('DEFINITIVA')).toContain('exito');
    expect(claseEstado('VENCIDA')).toContain('error');
    expect(claseEstado('CON_OBSERVACIONES')).toContain('amber');
    expect(claseEstado('PROVISORIA')).toContain('marca');
  });

  it('muestra tamaños legibles', () => {
    expect(tamano(500)).toBe('500 B');
    expect(tamano(2048)).toBe('2 KB');
    expect(tamano(3 * 1024 * 1024)).toBe('3,0 MB');
  });
});
