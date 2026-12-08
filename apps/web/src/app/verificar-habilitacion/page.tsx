import { CheckCircle2, XCircle } from 'lucide-react';
import type { Metadata } from 'next';

import { EncabezadoPublico } from '@/components/EncabezadoPublico';
import { CLASE_CAMPO } from '@/components/Modal';
import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario } from '@/lib/fechas';
import type { VerificacionApi } from '@/lib/habilitaciones';
import { datosMunicipio } from '@/lib/municipio';

export const metadata: Metadata = { title: 'Verificar una habilitación comercial' };
export const dynamic = 'force-dynamic';

/** Lo que abre el QR del certificado. Muestra lo mínimo: nada del titular. */
export default async function Verificar({ searchParams }: { searchParams: Promise<{ codigo?: string | string[] }> }) {
  const [municipio, parametros] = await Promise.all([datosMunicipio(), searchParams]);
  const codigo = typeof parametros.codigo === 'string' ? parametros.codigo.trim().slice(0, 30) : '';
  let v: VerificacionApi | null = null;
  let error: string | null = null;
  if (codigo) {
    try {
      v = await llamarApi<VerificacionApi>(
        `/api/v1/publico/habilitaciones/verificar/${encodeURIComponent(codigo)}`,
        {},
        false,
      );
    } catch (e) {
      error =
        e instanceof ErrorApi && e.estado === 404
          ? 'No encontramos una habilitación con ese código. Revisá que esté bien escrito.'
          : 'No pudimos verificar el código. Intentá de nuevo en unos minutos.';
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <EncabezadoPublico municipio={municipio} />
      <main className="mx-auto w-full max-w-xl flex-1 px-4 py-8">
        <h1 className="text-2xl font-semibold text-marca-900">Verificar una habilitación comercial</h1>
        <p className="mt-2 text-sm text-suave">Escribí el código que figura en el certificado (por ejemplo, HAB-AB12-CD34).</p>
        <form className="mt-4 flex flex-wrap items-end gap-3" role="search">
          <div className="min-w-0 flex-1">
            <label htmlFor="v-codigo" className="text-sm font-medium">
              Código
            </label>
            <input
              id="v-codigo"
              name="codigo"
              required
              maxLength={30}
              defaultValue={codigo}
              placeholder="HAB-AB12-CD34"
              className={`${CLASE_CAMPO} font-mono uppercase`}
            />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 font-medium text-white">
            Verificar
          </button>
        </form>

        {error && (
          <p role="alert" className="mt-6 rounded-md border border-borde bg-white p-4 text-error">
            {error}
          </p>
        )}
        {v && (
          <section aria-labelledby="t-res" className="mt-6 rounded-lg border border-borde bg-white p-5">
            <h2 id="t-res" className="flex items-center gap-2 text-lg font-semibold">
              {v.vigente ? (
                <CheckCircle2 aria-hidden className="size-6 text-exito" />
              ) : (
                <XCircle aria-hidden className="size-6 text-error" />
              )}
              {v.vigente ? 'Habilitación vigente' : 'Habilitación no vigente'}
            </h2>
            <dl className="mt-4 grid gap-x-4 gap-y-2 text-sm sm:grid-cols-[10rem_1fr]">
              <dt className="text-suave">Comercio</dt>
              <dd className="font-medium">{v.nombre}</dd>
              <dt className="text-suave">Domicilio</dt>
              <dd>{v.domicilio}</dd>
              <dt className="text-suave">Rubro</dt>
              <dd>{v.rubro}</dd>
              <dt className="text-suave">Tipo</dt>
              <dd>{v.tipo}</dd>
              <dt className="text-suave">Estado</dt>
              <dd>{v.estado_etiqueta}</dd>
              {v.vence_el && (
                <>
                  <dt className="text-suave">Vence</dt>
                  <dd>{fechaCalendario(v.vence_el)}</dd>
                </>
              )}
              <dt className="text-suave">Código</dt>
              <dd className="font-mono">{v.codigo}</dd>
            </dl>
          </section>
        )}
      </main>
    </div>
  );
}
