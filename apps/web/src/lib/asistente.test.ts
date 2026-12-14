import { describe, expect, it } from "vitest";

import { dolares, haceDias, motivoDelPase, porcentajeUsadas, providenciaSugerida, rellenarModelo } from "./asistente";

describe("asistente", () => {
  it("cuenta los días en la oficina", () => {
    expect(haceDias(0)).toBe("desde hoy");
    expect(haceDias(1)).toBe("hace 1 día");
    expect(haceDias(7)).toBe("hace 7 días");
  });

  it("sugiere la providencia de pase según lo que falta", () => {
    expect(
      providenciaSugerida(
        "Secretaría de Hacienda",
        "Falta la factibilidad financiera: hay que darle pase",
      ),
    ).toBe(
      "Pasen las presentes actuaciones a Secretaría de Hacienda para la factibilidad financiera.",
    );
    expect(
      providenciaSugerida(
        "Intendencia",
        "Falta registrar el decreto: hay que darle pase",
      ),
    ).toBe(
      "Pasen las presentes actuaciones a Intendencia para registrar el decreto.",
    );
    expect(
      providenciaSugerida("Compras", "Faltan las facturas: hay que darle pase"),
    ).toBe("Pasen las presentes actuaciones a Compras para las facturas.");
  });
});

describe('dolares y porcentajeUsadas', () => {
  it('muestra dólares con coma decimal', () => {
    expect(dolares('1.716')).toBe('US$ 1,72');
    expect(dolares('0')).toBe('US$ 0,00');
    expect(dolares('x')).toBe('US$ —');
  });
  it('calcula el porcentaje de borradores usados', () => {
    const base = { gastado_usd: '0', pedidos: 0, aceptadas: 0, editadas: 0, descartadas: 0, sin_usar: 0 };
    expect(porcentajeUsadas(base)).toBeNull();
    expect(porcentajeUsadas({ ...base, aceptadas: 1, editadas: 2, descartadas: 1, sin_usar: 5 })).toBe(75);
  });
});

describe("modelos de texto", () => {
  it("completa las variables y saca el punto final del asunto", () => {
    expect(
      rellenarModelo("{oficina} solicita: {asunto}.", { oficina: "Educación", asunto: "útiles escolares." }),
    ).toBe("Educación solicita: útiles escolares.");
    expect(rellenarModelo("Pasen a {oficina_destino}{motivo}.", { oficina_destino: "Contaduría" })).toBe(
      "Pasen a Contaduría.",
    );
    expect(rellenarModelo("", {})).toBe("");
  });

  it("arma el motivo del pase desde lo que falta", () => {
    expect(motivoDelPase("Falta la imputación preventiva: hay que darle pase")).toBe(" para la imputación preventiva");
    expect(motivoDelPase(null)).toBe("");
  });
});

describe('editores', () => {
  it('calcula el cambio al final', async () => {
    const { cambioAlFinal, parrafosDe } = await import('./editores');
    expect(cambioAlFinal('Hola', 'Hola mundo')).toEqual({ borrar: 0, agregar: ' mundo' });
    expect(cambioAlFinal('Hola mun', 'Hola mundo.')).toEqual({ borrar: 0, agregar: 'do.' });
    expect(cambioAlFinal('Hola provisorio', 'Hola final')).toEqual({ borrar: 10, agregar: 'final' });
    expect(parrafosDe('Uno\nlínea\n\nDos')).toEqual([['Uno', 'línea'], ['Dos']]);
    expect(parrafosDe('  ')).toEqual([]);
  });
});
