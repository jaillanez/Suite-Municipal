import { describe, expect, it } from "vitest";

import { haceDias, providenciaSugerida } from "./asistente";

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
