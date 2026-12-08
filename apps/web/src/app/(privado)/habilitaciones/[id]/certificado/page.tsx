import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import type { CertificadoApi } from '@/lib/habilitaciones';
import { NOMBRE_SISTEMA } from '@/lib/marca';

import { Imprimir } from '../../../tesoreria/Imprimir';
import { accesoHabilitaciones, leer } from '../../datos';

export const metadata: Metadata = { title: 'Certificado · Habilitaciones' };

/** Certificado para exhibir en el local. El QR abre la verificación pública. */
export default async function Certificado({ params }: { params: Promise<{ id: string }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { id } = await params;
  const r = await leer<CertificadoApi>(
    `/api/v1/habilitaciones/${encodeURIComponent(id)}/certificado`,
    'No pudimos armar el certificado.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const c = r.datos;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 print:hidden">
        <Link href={`/habilitaciones/${id}`} className="text-sm text-marca-700 underline">
          ← Volver a la habilitación
        </Link>
        <Imprimir />
      </div>
      {!c.vigente && (
        <p role="alert" className="rounded-md border border-error/30 bg-white p-3 text-sm text-error print:hidden">
          Esta habilitación no está vigente ({c.estado_etiqueta.toLowerCase()}): el certificado lo va a mostrar así al
          escanear el QR.
        </p>
      )}
      <article className="mx-auto max-w-2xl rounded-lg border-2 border-marca-600 bg-white p-8 text-center print:border-black">
        <p className="text-sm uppercase tracking-wide text-suave">Municipalidad de Rivadavia · San Juan</p>
        <h2 className="mt-2 text-2xl font-semibold">Habilitación comercial {c.tipo.toLowerCase()}</h2>
        <p className="mt-6 text-xl font-semibold">{c.nombre}</p>
        <p className="mt-1">{c.domicilio}</p>
        <p className="mt-1">Rubro: {c.rubro}</p>
        <p className="mt-4">{c.vence_el ? `Válida hasta el ${fechaCalendario(c.vence_el)}` : 'Sin vencimiento'}</p>
        <div
          className="mx-auto mt-6 w-48 [&>svg]:h-auto [&>svg]:w-full"
          role="img"
          aria-label="Código QR para verificar la habilitación"
          dangerouslySetInnerHTML={{ __html: c.qr_svg }}
        />
        <p className="mt-2 font-mono text-lg">{c.codigo}</p>
        <p className="mt-2 text-xs text-suave">
          Escaneá el código o entrá a {c.url_verificacion.split('?')[0]} para verificar que esté vigente.
        </p>
        <p className="mt-6 text-xs text-suave">{NOMBRE_SISTEMA}</p>
      </article>
    </div>
  );
}
