import type { DomicilioApi, ListasApi } from '@/lib/rentas';

import { Opciones, Texto } from './Campos';

const CARDINALES = { N: 'Norte', S: 'Sur', E: 'Este', O: 'Oeste' };

/** El domicilio por partes. `nombre` va delante de cada campo: «real.calle». */
export function CamposDomicilio({
  nombre,
  valor,
  listas,
  local = false,
}: {
  nombre: string;
  valor?: Partial<DomicilioApi> | null;
  listas: ListasApi;
  /** Dentro del departamento: sin localidad, provincia ni código postal. */
  local?: boolean;
}) {
  const campo = (parte: keyof DomicilioApi) => ({
    id: `${nombre}-${parte}`,
    name: `${nombre}.${parte}`,
    valor: valor?.[parte],
  });
  return (
    <>
      <Texto {...campo('calle')} etiqueta="Calle" maximo={120} lista={listas.calles} />
      <Texto {...campo('numero')} etiqueta="Número" maximo={20} />
      <Opciones {...campo('cardinal')} valor={valor?.cardinal ?? ''} etiqueta="Cardinal" opciones={CARDINALES} vacio="No lleva" />
      <Texto {...campo('barrio')} etiqueta="Barrio" maximo={120} lista={listas.barrios} />
      <Texto {...campo('manzana')} etiqueta="Manzana" maximo={20} />
      <Texto {...campo('casa')} etiqueta="Casa o lote" maximo={20} />
      <Texto {...campo('piso')} etiqueta="Piso" maximo={10} />
      <Texto {...campo('depto')} etiqueta="Departamento o local" maximo={20} />
      {!local && (
        <>
          <Texto {...campo('localidad')} etiqueta="Localidad" maximo={100} />
          <Texto {...campo('provincia')} etiqueta="Provincia" maximo={60} />
          <Texto {...campo('codigo_postal')} etiqueta="Código postal" maximo={8} />
        </>
      )}
    </>
  );
}
