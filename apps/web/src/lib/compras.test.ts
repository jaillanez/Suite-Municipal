import { describe, expect, it } from 'vitest';

import {
  adjudicadosPorPresupuesto,
  condicionesDeFormulario,
  cambioLegible,
  cantidadLegible,
  consultaInforme,
  diasLegibles,
  consultaTablero,
  espera,
  precioLegible,
  precioParaCampo,
  preciosDeFormulario,
  type PedidoApi,
  resumenRegla,
  type ReglaTipoApi,
} from './compras';
import { paraCampoFechaHora } from './fechas';

describe('cantidadLegible', () => {
  it('saca los ceros de más y usa coma decimal y punto de miles', () => {
    expect(cantidadLegible('50.000')).toBe('50');
    expect(cantidadLegible('2.500')).toBe('2,5');
    expect(cantidadLegible('1500.250')).toBe('1.500,25');
  });
});

describe('precioLegible', () => {
  it('muestra de 2 a 4 decimales, como el cuadro comparativo', () => {
    expect(precioLegible('1772.0000')).toBe('$ 1.772,00');
    expect(precioLegible('38532.2000')).toBe('$ 38.532,20');
    expect(precioLegible('10145.4596')).toBe('$ 10.145,4596');
    expect(precioLegible(null)).toBe('');
  });

  it('precarga el campo sin puntos de miles', () => {
    expect(precioParaCampo('38532.2000')).toBe('38532,20');
    expect(precioParaCampo(undefined)).toBe('');
  });
});

describe('adjudicadosPorPresupuesto', () => {
  it('cuenta los artículos adjudicados a cada presupuesto', () => {
    const pedido = {
      presupuestos: [{ id: 'p1' }, { id: 'p2' }, { id: 'p3' }],
      items: [{ adjudicado_a: 'p1' }, { adjudicado_a: 'p1' }, { adjudicado_a: 'p3' }],
    } as unknown as PedidoApi;
    expect(adjudicadosPorPresupuesto(pedido).map((x) => [x.presupuesto.id, x.items])).toEqual([
      ['p1', 2],
      ['p3', 1],
    ]);
  });
});

describe('bandeja de compras', () => {
  it('arma la dirección solo con lo que tiene valor', () => {
    expect(consultaTablero('', {})).toBe('');
    expect(consultaTablero('para_cotizar', { q: 'azúcar & té', oficina: '' })).toBe(
      '?ver=para_cotizar&q=az%C3%BAcar+%26+t%C3%A9',
    );
    expect(consultaTablero('', { desde: '2026-12-01' }, 2)).toBe('?desde=2026-12-01&pagina=2');
  });

  it('dice cuánto hace que espera', () => {
    expect([espera(0), espera(1), espera(12)]).toEqual(['desde hoy', '1 día', '12 días']);
  });
});

describe('pedido de precios', () => {
  it('toma los precios del formulario por artículo', () => {
    const datos = new FormData();
    datos.set('precio_a', ' 1.234,50 ');
    datos.set('precio_b', '');
    datos.set('fecha', '2026-12-22');
    expect(preciosDeFormulario(datos)).toEqual({ a: '1.234,50', b: '' });
  });

  it('manda el archivo solo si se eligió uno', async () => {
    const datos = new FormData();
    datos.set('plazo_entrega', ' 10 días ');
    datos.set('archivo', new File([], ''));
    expect(await condicionesDeFormulario(datos)).toEqual({
      valido_hasta: null,
      plazo_entrega: '10 días',
      forma_pago: '',
      archivo: null,
    });
    datos.set('archivo', new File(['hola'], 'PRUEBA.pdf'));
    expect((await condicionesDeFormulario(datos)).archivo).toEqual({
      nombre: 'PRUEBA.pdf',
      contenido_base64: 'aG9sYQ==',
    });
  });

  it('pasa el plazo a hora de San Juan para el campo', () => {
    expect(paraCampoFechaHora('2026-12-30T02:30:00Z')).toBe('2026-12-29T23:30');
    expect(paraCampoFechaHora('2026-12-30T03:05:00Z')).toBe('2026-12-30T00:05');
    expect(paraCampoFechaHora('')).toBe('');
  });
});

describe('resumenRegla', () => {
  const vacia: ReglaTipoApi = {
    vigente_desde: '2026-01-01',
    tope: null,
    sin_tope: false,
    minimo_presupuestos: null,
    lleva_pliego: false,
    garantia_oferta: false,
    garantia_oferta_pct: null,
    garantia_cumplimiento: false,
    garantia_cumplimiento_pct: null,
    norma: '',
    impide_adjudicar: false,
  };

  it('dice solo lo que el tipo pide', () => {
    expect(resumenRegla(vacia)).toEqual([]);
    expect(resumenRegla({ ...vacia, tope: '1500000.00', minimo_presupuestos: 1 })).toEqual([
      'Hasta $ 1.500.000,00',
      'Al menos 1 presupuesto',
    ]);
    expect(resumenRegla({ ...vacia, lleva_pliego: true, impide_adjudicar: true, norma: 'Norma de prueba' })).toEqual([
      'Lleva pliego',
      'Si falta algo, no deja adjudicar',
      'Norma de prueba',
    ]);
    expect(
      resumenRegla({
        ...vacia,
        sin_tope: true,
        minimo_presupuestos: 3,
        lleva_pliego: true,
        garantia_oferta: true,
        garantia_oferta_pct: '2.50',
        garantia_cumplimiento: true,
      }),
    ).toEqual([
      'Para cualquier importe',
      'Al menos 3 presupuestos',
      'Lleva pliego',
      'Garantía de oferta del 2,5 %',
      'Garantía de cumplimiento',
    ]);
  });
});

describe('informes', () => {
  it('dice cuánto cambió un precio', () => {
    expect(cambioLegible('25.0')).toBe('25 % más');
    expect(cambioLegible('-33.3')).toBe('33,3 % menos');
    expect(cambioLegible('0.0')).toBe('igual');
    expect(cambioLegible('1250.5')).toBe('1.250,5 % más');
  });
  it('escribe los días con su palabra', () => {
    expect(diasLegibles('1.0')).toBe('1 día');
    expect(diasLegibles('1.7')).toBe('1,7 días');
    expect(diasLegibles(0)).toBe('0 días');
  });
  it('arma la consulta solo con lo que tiene valor', () => {
    expect(consultaInforme({ desde: '2026-01-01', oficina: '' }, { por: 'mes' })).toBe('?por=mes&desde=2026-01-01');
    expect(consultaInforme({})).toBe('');
  });
});
