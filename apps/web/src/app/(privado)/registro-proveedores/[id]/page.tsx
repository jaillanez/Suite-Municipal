import { ArrowLeft } from 'lucide-react';
import type { Metadata } from 'next';
import Link from 'next/link';

import { DatosProveedor, EstadoProveedorEtiqueta, ListaArchivos } from '@/components/proveedores/Ficha';
import { ErrorApi, llamarApi, type ProveedorDetalleApi } from '@/lib/api';
import { fechaHora } from '@/lib/fechas';
import { sesionActual } from '@/lib/sesion-actual';

import { CambiarEstado } from './CambiarEstado';

export const metadata: Metadata = { title: 'Proveedor' };

export default async function DetalleProveedor({ params }: { params: Promise<{ id: string }> }) {
  const [resultado, { id }] = await Promise.all([sesionActual(), params]);
  if (resultado.tipo !== 'ok') return null;

  let p: ProveedorDetalleApi | null = null;
  let error: string | null = null;
  try {
    p = await llamarApi<ProveedorDetalleApi>(`/api/v1/proveedores/${encodeURIComponent(id)}`);
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar el proveedor.';
  }

  return (
    <div className="mx-auto max-w-4xl">
      <Link href="/registro-proveedores" className="inline-flex items-center gap-1 text-sm text-marca-700">
        <ArrowLeft aria-hidden className="size-4" />
        Volver al registro
      </Link>
      {error || !p ? (
        <p role="alert" className="mt-4 rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      ) : (
        <>
          <div className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h1 className="text-2xl font-semibold">{p.datos.razon_social}</h1>
              <p className="text-suave">CUIT {p.datos.cuit_formateado}</p>
            </div>
            <EstadoProveedorEtiqueta estado={p.estado} etiqueta={p.estado_etiqueta} />
          </div>
          {p.motivo && (
            <div className="mt-3 rounded-md border border-borde bg-white p-3 text-sm">
              <p className="font-medium">Motivo informado al proveedor</p>
              <p className="mt-1 whitespace-pre-line">{p.motivo}</p>
            </div>
          )}
          <p className="mt-2 text-xs text-suave">
            Presentada el {fechaHora(p.presentada_en)}. Último cambio: {fechaHora(p.actualizado_en)}.
          </p>

          {p.pasos.length > 0 && (
            <section aria-labelledby="t-acciones" className="mt-5 rounded-lg border border-borde bg-white p-4">
              <h2 id="t-acciones" className="font-semibold">
                Revisión
              </h2>
              <p className="mt-1 text-sm text-suave">
                Cada paso le avisa al proveedor por correo y queda registrado con tu usuario.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                {p.pasos.map((paso) => (
                  <CambiarEstado key={paso.estado} proveedorId={p.id} paso={paso} />
                ))}
              </div>
            </section>
          )}

          <DatosProveedor datos={p.datos} rubros={p.rubros} />

          <section aria-labelledby="t-papeles" className="mt-6 rounded-lg border border-borde bg-white">
            <h2 id="t-papeles" className="border-b border-borde px-4 py-3 font-semibold">
              Papeles presentados
            </h2>
            <ListaArchivos
              archivos={p.archivos}
              enlace={(a) => `/registro-proveedores/${p.id}/archivos/${a.id}`}
            />
          </section>
        </>
      )}
    </div>
  );
}
