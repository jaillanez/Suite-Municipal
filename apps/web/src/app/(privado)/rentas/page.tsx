import type { Metadata } from 'next';

import { fechaInicial, type NormaApi, type RegimenApi, type VigentesApi } from '@/lib/rentas';

import { Calculadora } from './Calculadora';
import { accesoRentas, leer } from './datos';

export const metadata: Metadata = { title: 'Calculadora · Rentas' };

export default async function PaginaCalculadora() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const generico = 'No pudimos cargar la calculadora.';
  const [normas, regimenes] = await Promise.all([
    leer<NormaApi[]>('/api/v1/rentas/normas', generico),
    leer<RegimenApi[]>('/api/v1/rentas/regimenes', generico),
  ]);
  const fecha = fechaInicial(normas.ok ? normas.datos : [], acceso.datos.hoy);
  const vigentes = await leer<VigentesApi>(`/api/v1/rentas/vigentes?fecha=${fecha}`, generico);
  if (!normas.ok || !regimenes.ok || !vigentes.ok) {
    const falla = [normas, regimenes, vigentes].find((r) => !r.ok);
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {falla && !falla.ok ? falla.mensaje : generico}
      </p>
    );
  }
  return (
    <Calculadora
      fecha={fecha}
      adelantada={fecha !== acceso.datos.hoy}
      regimenes={regimenes.datos}
      grupos={vigentes.datos.grupos}
      aranceles={vigentes.datos.valores.filter((v) => v.es_arancel)}
    />
  );
}
