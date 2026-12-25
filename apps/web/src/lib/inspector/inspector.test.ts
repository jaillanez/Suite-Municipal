import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { ParadaApi, RutaApi } from '@/lib/comercio';

import { descargoCargado, textoActa } from './acta';
import type { Almacen, Paquete } from './almacen';
import { type ComercioLocal, buscarComercios, normalizar } from './buscar';
import {
  type Entrada,
  type Visita,
  SesionVencida,
  SinConexion,
  adelantar,
  encolarMarca,
  encolarVisita,
  enviarPendientes,
  espera,
  pendientes,
} from './cola';
import { actualizarPaquete, actualizarRuta, borrarSiVencio, identificar, marcarParada } from './jornada';

function enMemoria(): Almacen & { datos: Map<string, unknown> } {
  const datos = new Map<string, unknown>();
  const cola = new Map<string, Entrada>();
  return {
    datos,
    leer: async <T>(c: string) => datos.get(c) as T | undefined,
    guardar: async (c, v) => void datos.set(c, v),
    borrar: async (c) => void datos.delete(c),
    cola: async () => structuredClone([...cola.values()]),
    ponerEnCola: async (e) => void cola.set(e.clave, structuredClone(e)),
    sacarDeCola: async (c) => void cola.delete(c),
  };
}

const visita = (clave: string): Visita => ({
  clave,
  padron_id: null,
  fecha: '2026-12-25T12:00:00Z',
  lat: null,
  lon: null,
  identidad: { razon_social: 'PRUEBA', titular: '', dni_propietario: '', nombre_fantasia: '' },
  domicilio: { calle: '', numero: '', cardinal: 'SIN', nomenclatura_catastral: '' },
  control: [],
  firma: { estado: 'se_nego', texto: '', version: 'v1', nombre: '', dni: '', motivo: '', firmado_en: null },
});
const marca = (resultado: string, visita = '') => ({
  resultado,
  conforme: null,
  observaciones: '',
  visita,
  marcada_en: '2026-12-25T12:00:00Z',
});
const parada = (id: string): ParadaApi =>
  ({ id, nombre: `PRUEBA ${id}`, resultado: null, resultado_etiqueta: '', conforme: null, observaciones: '' }) as ParadaApi;
const ruta = (...ids: string[]) => ({ fila: { id: 'r1' }, paradas: ids.map(parada) }) as unknown as RutaApi;

let a: ReturnType<typeof enMemoria>;
beforeEach(() => {
  a = enMemoria();
});

describe('cola de envíos', () => {
  it('manda en orden, los datos antes que las fotos, y borra lo que llegó', async () => {
    await encolarVisita(a, 'i1', 'x', visita('visita-1'), { fachada: 'AA', firma: 'BB' });
    await encolarMarca(a, 'i1', 'x', 'p1', marca('visitada', 'visita-1'));
    const enviar = vi.fn(async () => undefined);
    await enviarPendientes(a, 'i1', enviar);
    expect(enviar.mock.calls.map((c) => (c as unknown[])[1])).toEqual([
      'visitas',
      'paradas/p1',
      'visitas/visita-1/fotos/fachada',
      'visitas/visita-1/fotos/firma',
    ]);
    expect(await a.cola()).toEqual([]);
  });

  it('sin señal no pierde nada ni cuenta un intento', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    await expect(
      enviarPendientes(a, 'i1', async () => {
        throw new SinConexion();
      }),
    ).rejects.toBeInstanceOf(SinConexion);
    expect(await a.cola()).toMatchObject([{ intentos: 0, proximo: 0 }]);
  });

  it('con la sesión vencida corta sin tocar la cola', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    await expect(
      enviarPendientes(a, 'i1', async () => {
        throw new SesionVencida();
      }),
    ).rejects.toBeInstanceOf(SesionVencida);
    expect(await a.cola()).toHaveLength(1);
  });

  it('un rechazo queda anotado, espera y no frena a los demás', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    await encolarMarca(a, 'i1', 'x', 'p2', marca('cerrado'));
    const enviar = vi.fn(async (_m: string, r: string) => {
      if (r === 'paradas/p1') throw new Error('La ruta está cerrada.');
    });
    await enviarPendientes(a, 'i1', enviar, 1000);
    expect(await a.cola()).toMatchObject([{ parada: 'p1', intentos: 1, proximo: 6000, error: 'La ruta está cerrada.' }]);
    await enviarPendientes(a, 'i1', enviar, 2000);
    expect(enviar).toHaveBeenCalledTimes(2);
    await adelantar(a, 'i1');
    await enviarPendientes(a, 'i1', enviar, 2000);
    expect(enviar).toHaveBeenCalledTimes(3);
  });

  it('la espera crece hasta una hora', () => {
    expect([1, 2, 3, 50].map(espera)).toEqual([5000, 10000, 20000, 3600000]);
  });

  it('el resultado de la parada espera a su visita', async () => {
    await encolarVisita(a, 'i1', 'x', visita('visita-1'), {});
    await encolarMarca(a, 'i1', 'x', 'p1', marca('visitada', 'visita-1'));
    const enviar = vi.fn(async (_m: string, r: string) => {
      if (r === 'visitas') throw new Error('no');
    });
    await enviarPendientes(a, 'i1', enviar);
    expect(enviar.mock.calls.map((c) => c[1])).toEqual(['visitas']);
    expect(await a.cola()).toHaveLength(2);
  });

  it('si una foto falla, la próxima vez sigue desde esa y no repite la visita', async () => {
    await encolarVisita(a, 'i1', 'x', visita('visita-1'), { fachada: 'AA', firma: 'BB' });
    let falla = true;
    const enviar = vi.fn(async (_m: string, r: string) => {
      if (falla && r.endsWith('firma')) throw new Error('no');
    });
    await enviarPendientes(a, 'i1', enviar);
    falla = false;
    enviar.mockClear();
    await adelantar(a, 'i1');
    await enviarPendientes(a, 'i1', enviar);
    expect(enviar.mock.calls.map((c) => c[1])).toEqual(['visitas/visita-1/fotos/firma']);
    expect(await a.cola()).toEqual([]);
  });

  it('cambiar una marca mientras se manda la anterior conserva la nueva', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    await enviarPendientes(a, 'i1', async () => {
      await encolarMarca(a, 'i1', 'x', 'p1', marca('no_estaba'));
    });
    expect(await a.cola()).toMatchObject([{ cuerpo: { resultado: 'no_estaba' } }]);
  });

  it('volver a marcar reemplaza sin perder la visita', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('visitada', 'visita-1'));
    await encolarMarca(a, 'i1', 'x', 'p1', marca('visitada'));
    expect(await a.cola()).toMatchObject([{ cuerpo: { visita: 'visita-1' } }]);
  });

  it('dos envíos a la vez son uno solo', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    const enviar = vi.fn(async () => undefined);
    await Promise.all([enviarPendientes(a, 'i1', enviar), enviarPendientes(a, 'i1', enviar)]);
    expect(enviar).toHaveBeenCalledTimes(1);
  });

  it('no manda lo de otro inspector', async () => {
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    const enviar = vi.fn(async () => undefined);
    await enviarPendientes(a, 'i2', enviar);
    expect(enviar).not.toHaveBeenCalled();
    expect(await pendientes(a, 'i1')).toHaveLength(1);
  });
});

describe('jornada', () => {
  const paquete = { version: 'v1', sin_senal_horas: 24, comercios: [], calles: [], control: [] } as unknown as Paquete;

  it('si entra otro inspector borra lo bajado y conserva lo que falta mandar', async () => {
    await a.guardar('inspector', { id: 'i1', nombre: 'Uno' });
    await a.guardar('paquete', paquete);
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    const r = await identificar(a, async <T>() => ({ es_inspector: true, id: 'i2', nombre: 'Dos' }) as T);
    expect(r).toEqual({ habilitado: true, inspector: { id: 'i2', nombre: 'Dos' } });
    expect(a.datos.has('paquete')).toBe(false);
    expect(await a.cola()).toHaveLength(1);
  });

  it('dado de baja, se borra el padrón del celular', async () => {
    await a.guardar('paquete', paquete);
    const r = await identificar(a, async <T>() => ({ es_inspector: false, id: null, nombre: '' }) as T);
    expect(r.habilitado).toBe(false);
    expect(a.datos.has('paquete')).toBe(false);
  });

  it('pasado el plazo sin conexión borra lo bajado y no la cola', async () => {
    await a.guardar('paquete', paquete);
    await a.guardar('validado', 0);
    await encolarMarca(a, 'i1', 'x', 'p1', marca('cerrado'));
    expect(await borrarSiVencio(a, 24 * 3_600_000)).toBe(false);
    expect(await borrarSiVencio(a, 24 * 3_600_000 + 1)).toBe(true);
    expect(a.datos.has('paquete')).toBe(false);
    expect(await a.cola()).toHaveLength(1);
  });

  it('baja el padrón solo si cambió y no lo pierde si falla', async () => {
    await a.guardar('paquete', paquete);
    const leer = vi.fn(async (r: string) => {
      if (r === 'paquete/version') return { version: 'v1' };
      throw new SinConexion();
    });
    await actualizarPaquete(a, leer as never);
    expect(leer).toHaveBeenCalledTimes(1);
    leer.mockImplementation(async (r) => {
      if (r === 'paquete/version') return { version: 'v2' };
      throw new SinConexion();
    });
    await expect(actualizarPaquete(a, leer as never)).rejects.toBeInstanceOf(SinConexion);
    expect(await a.leer('paquete')).toMatchObject({ version: 'v1' });
  });

  it('la ruta del servidor no pisa lo marcado sin mandar', async () => {
    await a.guardar('ruta', ruta('p1', 'p2'));
    await marcarParada(a, 'i1', parada('p1'), { resultado: 'cerrado', conforme: null, observaciones: '', visita: '' });
    expect((await a.leer<RutaApi>('ruta'))?.paradas[0]).toMatchObject({ resultado: 'cerrado', resultado_etiqueta: 'Cerrado' });
    await actualizarRuta(a, async <T>() => ruta('p1', 'p2', 'p3') as T, 'i1');
    const r = await a.leer<RutaApi>('ruta');
    expect(r?.paradas.map((p) => p.resultado)).toEqual(['cerrado', null, null]);
  });

  it('sin ruta asignada, se quita la anterior', async () => {
    await a.guardar('ruta', ruta('p1'));
    await actualizarRuta(a, async <T>() => null as T, 'i1');
    expect(await a.leer('ruta')).toBeUndefined();
  });
});

describe('búsqueda sin señal', () => {
  const c = (id: string, nombre: string, extra: Partial<ComercioLocal> = {}): ComercioLocal => ({
    id,
    inscripto: true,
    relevado: false,
    inscripcion: '',
    cuit: '',
    nombre,
    titular: '',
    domicilio: '',
    rubro: '',
    texto: normalizar(nombre),
    ...extra,
  });
  const todos = [
    c('1', 'PRUEBA Almacén Muñoz', { inscripcion: '1234' }),
    c('2', 'PRUEBA Kiosco Libertador', { cuit: '20111111112' }),
  ];

  it('la ñ cuenta como n, igual que en el servidor', () => {
    expect(normalizar('  MUÑOZ, José ')).toBe('munoz jose');
  });

  it.each([
    ['1234', '1'],
    ['20-11111111-2', '2'],
    ['munos', '1'],
    ['livertador', '2'],
  ])('«%s» encuentra', (q, id) => {
    expect(buscarComercios(todos, q)[0]?.id).toBe(id);
  });

  it('con menos de tres letras no busca', () => {
    expect(buscarComercios(todos, 'ki')).toEqual([]);
  });
});

describe('acta', () => {
  it('conserva el texto de la versión 1', () => {
    expect(
      textoActa({
        fecha: '25/12/2026',
        nombre: 'PRUEBA',
        domicilio: 'Mitre 1',
        inscripcion: '',
        inspector: 'Uno',
        hallazgos: [{ item: 'Matafuego', respuesta: 'No cumple', nota: 'vencido' }],
        descargo: { oficina: 'Comercio', horario: '8 a 13', contacto: '264' },
      }),
    ).toMatchInlineSnapshot(`
      "ACTA DE INSPECCIÓN — Rivadavia Cumple

      Fecha: 25/12/2026
      Comercio: PRUEBA
      Comercio no inscripto en el padrón
      Domicilio: Mitre 1
      Inspector: Uno

      Se realizó una visita de inspección al comercio en la fecha y domicilio indicados.

      Lo constatado en la visita:
      - Matafuego: No cumple (vencido)

      Al firmar, el comerciante reconoce que la inspección se realizó y que fue informado de su resultado. La firma NO implica aceptación ni conformidad con lo constatado.

      Para presentar un descargo: Comercio · 8 a 13 · 264."
    `);
    expect(descargoCargado({ oficina: 'Comercio', horario: '', contacto: ' ' })).toBe(false);
  });
});
