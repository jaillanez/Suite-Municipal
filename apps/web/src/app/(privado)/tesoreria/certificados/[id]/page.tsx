import type { Metadata } from 'next';
import Link from 'next/link';

import { ErrorApi, llamarApi } from '@/lib/api';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { datosMunicipio } from '@/lib/municipio';
import { pesos } from '@/lib/presupuesto';
import { porcentaje, type CertificadoApi } from '@/lib/tesoreria';

import { Imprimir } from '../../Imprimir';

export const metadata: Metadata = { title: 'Certificado de retención' };

export default async function Certificado({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  let c: CertificadoApi;
  try {
    c = await llamarApi<CertificadoApi>(`/api/v1/tesoreria/retenciones/${encodeURIComponent(id)}/certificado`);
  } catch (e) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {e instanceof ErrorApi ? e.message : 'No pudimos cargar el certificado.'}
      </p>
    );
  }
  const municipio = await datosMunicipio();
  const falta = <span className="text-amber-900 print:text-tinta">(falta cargarlo en Configuración)</span>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/tesoreria/retenciones" className="text-sm text-marca-700 underline">
          Volver a las retenciones
        </Link>
        <Imprimir />
      </div>
      <article className="rounded-lg border border-borde bg-white p-6 text-sm print:border-0 print:p-0">
        <header className="flex flex-col gap-3 border-b border-borde pb-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-base font-semibold uppercase">
              Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}
            </p>
            <h2 className="text-lg font-semibold">Certificado de retención: {c.tipo_nombre}</h2>
            <p>{c.organismo}</p>
          </div>
          <div className="rounded-md border border-borde px-4 py-2 text-right">
            <p className="text-xs uppercase text-suave">Certificado</p>
            <p className="text-xl font-semibold">N.º {c.certificado}</p>
            <p>Fecha {fechaCalendario(c.fecha)}</p>
          </div>
        </header>
        <section className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <h3 className="font-medium">Agente de retención</h3>
            <p>Municipalidad{municipio ? ` de ${municipio.nombre}` : ''}</p>
            <p>CUIT {c.cuit_agente || falta}</p>
            {c.inscripcion_agente && <p>N.º de agente {c.inscripcion_agente}</p>}
          </div>
          <div>
            <h3 className="font-medium">Sujeto retenido</h3>
            <p>{c.proveedor_nombre}</p>
            <p>CUIT {c.cuit}</p>
          </div>
        </section>
        <dl className="mt-4 grid gap-2 sm:grid-cols-3">
          <div>
            <dt className="text-suave">Comprobante</dt>
            <dd>{c.factura}</dd>
          </div>
          <div>
            <dt className="text-suave">Orden de pago</dt>
            <dd>
              {c.orden} · Expte. {c.expediente}
            </dd>
          </div>
          <div>
            <dt className="text-suave">Base ({c.base_calculo_etiqueta.toLowerCase()})</dt>
            <dd>{pesos(c.base)}</dd>
          </div>
          <div>
            <dt className="text-suave">Pagado antes en el mes</dt>
            <dd>{pesos(c.acumulado_previo)}</dd>
          </div>
          <div>
            <dt className="text-suave">Mínimo mensual no sujeto</dt>
            <dd>{pesos(c.minimo_mensual)}</dd>
          </div>
          <div>
            <dt className="text-suave">Retenido antes en el mes</dt>
            <dd>{pesos(c.retenido_previo)}</dd>
          </div>
          <div>
            <dt className="text-suave">Concepto</dt>
            <dd>{c.concepto_nombre}</dd>
          </div>
          <div>
            <dt className="text-suave">Condición del proveedor</dt>
            <dd>{c.condicion_nombre}</dd>
          </div>
          <div>
            <dt className="text-suave">Cálculo</dt>
            <dd>{c.alicuota ? `Alícuota ${porcentaje(c.alicuota)}` : c.modo_etiqueta}</dd>
          </div>
          {Number(c.minimo_retencion) > 0 && (
            <div>
              <dt className="text-suave">Importe mínimo de retención</dt>
              <dd>{pesos(c.minimo_retencion)}</dd>
            </div>
          )}
          {c.tope && (
            <div>
              <dt className="text-suave">Tope por pago</dt>
              <dd>{pesos(c.tope)}</dd>
            </div>
          )}
          {Number(c.exclusion) > 0 && (
            <div>
              <dt className="text-suave">Certificado de exclusión</dt>
              <dd>{porcentaje(c.exclusion)}</dd>
            </div>
          )}
          {c.norma && (
            <div>
              <dt className="text-suave">Norma</dt>
              <dd>
                {c.norma} <span className="text-xs text-suave">(vigente {c.vigencia})</span>
              </dd>
            </div>
          )}
          <div>
            <dt className="text-suave">Importe retenido</dt>
            <dd className="text-lg font-semibold">{pesos(c.importe)}</dd>
          </div>
        </dl>
        {c.detalle && (
          <p className="mt-3 text-xs">
            <span className="text-suave">Cálculo: </span>
            {c.detalle}
          </p>
        )}
        <div className="mt-16 grid gap-10 text-center text-xs sm:grid-cols-2">
          <p className="border-t border-tinta pt-1">Firma y sello de Tesorería</p>
        </div>
        <p className="mt-6 text-xs text-suave">
          Emitido por {c.emitido_por} el {fechaHora(c.emitido_en)}.
        </p>
      </article>
    </div>
  );
}
