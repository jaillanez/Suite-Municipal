import { describe, expect, it } from 'vitest';

import { cuerpoDesdeFormulario } from './formulario';

describe('cuerpoDesdeFormulario', () => {
  it('arma el cuerpo con rubros y solo los archivos adjuntados, en base64', async () => {
    const datos = new FormData();
    datos.set('cuit', '20-12345678-6');
    datos.set('razon_social', 'PRUEBA SRL');
    datos.append('rubros', 'r1');
    datos.append('rubros', 'r2');
    datos.set('archivo:d1', new File([new Uint8Array([37, 80, 68, 70])], 'a.pdf'));
    datos.set('vencimiento:d1', '2027-01-31');
    datos.set('archivo:d2', new File([], ''));
    const cuerpo = await cuerpoDesdeFormulario(datos);
    expect(cuerpo.cuit).toBe('20-12345678-6');
    expect(cuerpo.email).toBe('');
    expect(cuerpo.rubros).toEqual(['r1', 'r2']);
    expect(cuerpo.archivos).toEqual([
      { documento_id: 'd1', nombre_archivo: 'a.pdf', contenido_base64: 'JVBERg==', vencimiento: '2027-01-31' },
    ]);
  });
});
