import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { EncabezadoPublico } from "@/components/EncabezadoPublico";
import { CLASE_CAMPO } from "@/components/Modal";
import { codigoSolicitudAnterior } from "@/lib/habilitaciones";
import { datosMunicipio } from "@/lib/municipio";

export const metadata: Metadata = {
  title: "Seguir un trámite de habilitación",
  referrer: "no-referrer",
};
export const dynamic = "force-dynamic";

/**
 * Para quien inició el trámite en el sistema anterior (suite-tarjeta) y tiene un código SOL-….
 * Las direcciones viejas (…/habilitacion/seguimiento?codigo=SOL-…) llegan acá: con el código se
 * abre el mismo seguimiento que usa el enlace del correo.
 */
export default async function SeguimientoPorCodigo({
  searchParams,
}: {
  searchParams: Promise<{ codigo?: string | string[] }>;
}) {
  const [municipio, parametros] = await Promise.all([
    datosMunicipio(),
    searchParams,
  ]);
  const escrito =
    typeof parametros.codigo === "string" ? parametros.codigo.slice(0, 30) : "";
  const codigo = codigoSolicitudAnterior(escrito);
  if (codigo)
    redirect(`/habilitacion/seguimiento/${encodeURIComponent(codigo)}`);

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">
          Seguir un trámite de habilitación
        </h1>
        <p className="mt-2 text-sm text-suave">
          Si iniciaste el trámite antes, escribí el código que te dieron (por
          ejemplo, SOL-AB12-CD34). Si lo iniciaste en este sistema, usá el
          enlace que te llegó por correo.
        </p>
        <form className="mt-4 flex flex-wrap items-end gap-3" role="search">
          <div className="min-w-0 flex-1">
            <label htmlFor="s-codigo" className="text-sm font-medium">
              Código del trámite
            </label>
            <input
              id="s-codigo"
              name="codigo"
              required
              maxLength={30}
              defaultValue={escrito}
              placeholder="SOL-AB12-CD34"
              className={`${CLASE_CAMPO} font-mono uppercase`}
            />
          </div>
          <button
            type="submit"
            className="rounded-md bg-marca-600 px-4 py-2 font-medium text-white"
          >
            Ver el trámite
          </button>
        </form>
        {escrito && (
          <p
            role="alert"
            className="mt-6 rounded-md border border-borde bg-white p-4 text-error"
          >
            Ese código no tiene el formato SOL-XXXX-XXXX. Revisá que esté bien
            escrito.
          </p>
        )}
      </main>
    </div>
  );
}
