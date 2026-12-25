import { describe, expect, it } from "vitest";

import {
  archivosDesdeFormulario,
  claseEstado,
  codigoSolicitudAnterior,
  cuerpoSolicitud,
  porPapel,
  tamano,
  vistaPreviaDecreto,
} from "./habilitaciones";

describe("cuerpoSolicitud", () => {
  it("arma el cuerpo con los campos y los archivos elegidos (ignora los vacíos)", async () => {
    const datos = new FormData();
    datos.set("titular_nombre", "  Ana ");
    datos.set("razon_social", "PRUEBA SRL");
    datos.set("archivo:doc-1", new File(["%PDF-1.4"], "dni.pdf"));
    datos.set("archivo:doc-2", new File([], ""));
    const cuerpo = await cuerpoSolicitud(datos);
    expect(cuerpo.titular_nombre).toBe("Ana");
    expect(cuerpo.nombre_fantasia).toBe("");
    expect(cuerpo.apodo).toBe("");
    expect(cuerpo.archivos).toEqual([
      {
        documento_id: "doc-1",
        nombre_archivo: "dni.pdf",
        contenido_base64: Buffer.from("%PDF-1.4").toString("base64"),
      },
    ]);
  });

  it("sin archivos devuelve una lista vacía", async () => {
    expect(await archivosDesdeFormulario(new FormData())).toEqual([]);
  });
});

describe("vistaPreviaDecreto", () => {
  it("reemplaza los campos conocidos y deja los demás", () => {
    expect(
      vistaPreviaDecreto("Decreto {numero}/{anio} de {nombre} {otro}", {
        numero: "5",
        anio: "2026",
        nombre: "X",
      }),
    ).toBe("Decreto 5/2026 de X {otro}");
  });
});

describe("presentación", () => {
  it("colorea por estado", () => {
    expect(claseEstado("DEFINITIVA")).toContain("exito");
    expect(claseEstado("VENCIDA")).toContain("error");
    expect(claseEstado("CON_OBSERVACIONES")).toContain("amber");
    expect(claseEstado("PROVISORIA")).toContain("marca");
  });

  it("muestra tamaños legibles", () => {
    expect(tamano(500)).toBe("500 B");
    expect(tamano(2048)).toBe("2 KB");
    expect(tamano(3 * 1024 * 1024)).toBe("3,0 MB");
  });
});

describe("codigoSolicitudAnterior", () => {
  it("acepta el código como lo tipea la persona", () => {
    expect(codigoSolicitudAnterior("SOL-AB23-CD45")).toBe("SOL-AB23-CD45");
    expect(codigoSolicitudAnterior(" sol ab23 cd45 ")).toBe("SOL-AB23-CD45");
    expect(codigoSolicitudAnterior("ab23cd45")).toBe("SOL-AB23-CD45");
  });
  it("rechaza lo que no tiene el formato", () => {
    expect(codigoSolicitudAnterior("")).toBeNull();
    expect(codigoSolicitudAnterior("HAB-AB23-CD45")).toBeNull();
    expect(codigoSolicitudAnterior("SOL-AB23-CD4")).toBeNull();
    expect(codigoSolicitudAnterior("SOL-AB10-CD45")).toBeNull();
  });
});

describe("porPapel", () => {
  it("junta los del mismo papel sin perder ninguno", () => {
    const archivo = (id: string, documento: string) =>
      ({ id, documento }) as Parameters<typeof porPapel>[0][number];
    const grupos = porPapel([archivo("1", "DNI"), archivo("2", "CUIT"), archivo("3", "DNI")]);
    expect(grupos.map(([papel, a]) => [papel, a.map((x) => x.id)])).toEqual([
      ["DNI", ["1", "3"]],
      ["CUIT", ["2"]],
    ]);
  });
});
