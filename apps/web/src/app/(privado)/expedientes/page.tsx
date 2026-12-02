import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import type { BandejaApi } from '@/lib/expedientes';

import { Caratular } from './Caratular';
import { accesoExpedientes } from './datos';
import { ListaExpedientes } from './Lista';

export const metadata: Metadata = { title: 'Expedientes' };

function hoySanJuan(): string {
  // aaaa-mm-dd en la hora del municipio (en-CA da ese formato).
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Argentina/San_Juan' }).format(new Date());
}

export default async function Bandeja() {
  const resultado = await accesoExpedientes();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const { acceso } = resultado;

  let bandeja: BandejaApi | null = null;
  let error: string | null = null;
  try {
    bandeja = await llamarApi<BandejaApi>('/api/v1/expedientes/bandeja');
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar tu bandeja.';
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <p className="text-sm text-suave">
          {acceso.mis_oficinas.length > 0
            ? `Tus oficinas: ${acceso.mis_oficinas.map((o) => o.nombre).join(', ')}.`
            : acceso.gestiona
              ? 'No integrás ninguna oficina: podés registrar carátulas y consultar, pero no actuar.'
              : 'No integrás ninguna oficina: como administrador consultás todos los expedientes y su estado, sin actuar.'}{' '}
          {acceso.consulta_todo && (
            <Link href="/expedientes/buscar" className="text-marca-700 underline">
              Ver todos los expedientes
            </Link>
          )}
        </p>
        {acceso.gestiona && <Caratular oficinas={acceso.oficinas} hoy={hoySanJuan()} />}
      </div>

      {error ? (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : bandeja ? (
        <>
          <section aria-labelledby="t-recibir">
            <h2 id="t-recibir" className="mb-2 font-semibold">
              Para recibir <span className="font-normal text-suave">({bandeja.para_recibir.length})</span>
            </h2>
            <ListaExpedientes
              filas={bandeja.para_recibir}
              oficinas={acceso.oficinas}
              sentido="desde"
              vacio="No hay pases pendientes de recibir en tus oficinas."
            />
          </section>
          <section aria-labelledby="t-oficina">
            <h2 id="t-oficina" className="mb-2 font-semibold">
              En mi oficina <span className="font-normal text-suave">({bandeja.en_mi_oficina.length})</span>
            </h2>
            <ListaExpedientes
              filas={bandeja.en_mi_oficina.map((expediente) => ({ expediente }))}
              oficinas={acceso.oficinas}
              vacio="No hay expedientes en tus oficinas."
            />
          </section>
          <section aria-labelledby="t-enviados">
            <h2 id="t-enviados" className="mb-2 font-semibold">
              Enviados, sin recibir <span className="font-normal text-suave">({bandeja.enviados.length})</span>
            </h2>
            <ListaExpedientes
              filas={bandeja.enviados}
              oficinas={acceso.oficinas}
              sentido="hacia"
              vacio="No hay pases de tus oficinas esperando recepción."
            />
          </section>
        </>
      ) : null}
    </div>
  );
}
