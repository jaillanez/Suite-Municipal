import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { fechaInicial, type NormaApi, type VigentesApi } from '@/lib/rentas';

import { accesoRentas, leer } from '../../datos';
import { Formulario } from './Formulario';

export const metadata: Metadata = { title: 'Nueva liquidación · Rentas' };

export default async function NuevaLiquidacion() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { hoy, rubros } = acceso.datos;
  if (rubros.length === 0) {
    return <Aviso>Tu oficina no tiene aranceles para liquidar. Los asigna un administrador en Configuración.</Aviso>;
  }
  const generico = 'No pudimos cargar los aranceles.';
  const [vigentes, normas] = await Promise.all([
    leer<VigentesApi>(`/api/v1/rentas/vigentes?fecha=${hoy}`, generico),
    leer<NormaApi[]>('/api/v1/rentas/normas', generico),
  ]);
  if (!vigentes.ok || !normas.ok) return <Aviso>{generico}</Aviso>;
  const aranceles = vigentes.datos.valores.filter((v) => v.es_arancel && v.valor !== null && rubros.includes(v.grupo));
  if (aranceles.length === 0) {
    const desde = fechaInicial(normas.datos, hoy);
    return (
      <Aviso>
        {desde > hoy
          ? `Los valores cargados rigen desde el ${fechaCalendario(desde)}. Hasta ese día no se puede liquidar; para saber cuánto va a salir, usá la calculadora.`
          : 'No hay valores vigentes para los aranceles de tu oficina.'}
      </Aviso>
    );
  }
  const sinConfirmar = normas.datos.filter((n) => !n.confirmada && aranceles.some((a) => a.norma_id === n.id));
  return (
    <div className="space-y-4">
      <Link href="/rentas/liquidaciones" className="text-sm text-marca-700 underline">
        Volver a Liquidaciones
      </Link>
      <h2 className="text-lg font-semibold">Nueva liquidación</h2>
      {sinConfirmar.length > 0 && (
        <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {sinConfirmar.map((n) => n.nombre).join(' y ')} todavía no está confirmada en «Valores de la OTA»: controlá los
          importes antes de emitir.
        </p>
      )}
      <Formulario hoy={hoy} grupos={vigentes.datos.grupos} aranceles={aranceles} />
    </div>
  );
}

function Aviso({ children }: { children: React.ReactNode }) {
  return (
    <div className="space-y-3">
      <Link href="/rentas/liquidaciones" className="text-sm text-marca-700 underline">
        Volver a Liquidaciones
      </Link>
      <p className="rounded-md border border-borde bg-white p-4 text-sm">{children}</p>
    </div>
  );
}
