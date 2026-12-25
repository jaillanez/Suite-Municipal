'use client';

import { useState } from 'react';

import {
  CATEGORIAS_INMUEBLE,
  type DatosInmuebleApi,
  DISTRITOS,
  type ListasApi,
  SUBDIVISIONES,
  TIPOS_INMUEBLE,
} from '@/lib/rentas';

import { guardarInmueble } from '../acciones';
import { conComa, Grupo, Marca, Observaciones, Opciones, Texto } from './Campos';
import { CamposDomicilio } from './CamposDomicilio';
import { Formulario } from './Formulario';
import { Ubicacion } from './Ubicacion';

const CATEGORIAS = Object.fromEntries(Object.entries(CATEGORIAS_INMUEBLE).map(([c, que]) => [c, `${c}: ${que}`]));

/** Con `persona` es uno nuevo a su nombre; si no, se modifica el de `nomenclatura`, que no cambia. */
export function FormInmueble({
  persona,
  nomenclatura = '',
  valor,
  informe,
  listas,
}: {
  persona?: { id: string; nombre: string };
  nomenclatura?: string;
  valor?: DatosInmuebleApi | null;
  /** Cómo figura en los informes, para no tener que buscarlo. */
  informe?: { domicilio: string; barrio: string };
  listas: ListasApi;
}) {
  const [tipo, setTipo] = useState(valor?.tipo ?? '');
  const [ph, setPh] = useState(valor?.propiedad_horizontal ?? false);
  const [subdivision, setSubdivision] = useState(valor?.subdivision ?? '');
  const base = '/rentas/contribuyentes';
  return (
    <Formulario
      titulo={persona ? `Nuevo inmueble de ${persona.nombre}` : `Inmueble ${nomenclatura}`}
      accion={guardarInmueble}
      ocultos={persona ? { persona: persona.id } : { nomenclatura, version: String(valor?.version ?? 0) }}
      volver={persona ? `${base}/personas/${persona.id}?ver=inmuebles` : `${base}/${nomenclatura}`}
    >
      {persona && (
        <Grupo titulo="Qué inmueble es">
          <Texto
            id="i-nomenclatura"
            name="nomenclatura"
            etiqueta="Nomenclatura catastral"
            maximo={30}
            modo="numeric"
            obligatorio
            ayuda="12 o 15 números."
          />
        </Grupo>
      )}
      <Grupo titulo="Domicilio">
        {!valor && informe?.domicilio && (
          <p className="text-sm text-suave sm:col-span-full">En el informe figura «{informe.domicilio}».</p>
        )}
        <CamposDomicilio nombre="partes" valor={valor?.partes ?? { barrio: informe?.barrio ?? '' }} listas={listas} local />
        <Opciones id="i-distrito" name="distrito" etiqueta="Distrito" opciones={DISTRITOS} valor={valor?.distrito ?? ''} />
      </Grupo>
      <Grupo titulo="Para la tasa">
        <Opciones
          id="i-tipo"
          name="tipo"
          etiqueta="Edificado o baldío"
          opciones={TIPOS_INMUEBLE}
          valor={tipo}
          alCambiar={setTipo}
        />
        <div className="lg:col-span-2">
          <Opciones id="i-categoria" name="categoria" etiqueta="Categoría" opciones={CATEGORIAS} valor={valor?.categoria ?? ''} />
        </div>
        <Marca name="propiedad_horizontal" marcada={ph} alCambiar={setPh}>
          Propiedad horizontal (PH)
        </Marca>
        {!ph && tipo !== 'baldio' && (
          <Texto
            id="i-excedentes"
            name="unidades_excedentes"
            etiqueta="Unidades funcionales de más"
            valor={valor?.unidades_excedentes ? String(valor.unidades_excedentes) : ''}
            maximo={4}
            entero
            ayuda="Sin subdividir. Por ejemplo, 3 departamentos en un lote: 2 de más."
          />
        )}
        <Opciones
          id="i-subdivision"
          name="subdivision"
          etiqueta="Subdivisión"
          opciones={SUBDIVISIONES}
          valor={subdivision}
          vacio="No"
          alCambiar={setSubdivision}
        />
        {subdivision && (
          <Texto
            id="i-resultantes"
            name="unidades_resultantes"
            etiqueta="Unidades resultantes"
            valor={valor?.unidades_resultantes ? String(valor.unidades_resultantes) : ''}
            maximo={5}
            entero
          />
        )}
        <Texto
          id="i-consorcio"
          name="consorcio"
          etiqueta="Consorcio que cobra la tasa"
          valor={valor?.consorcio}
          maximo={200}
          ayuda="Solo si es agente de percepción."
        />
        <Opciones
          id="i-cloaca"
          name="cloaca"
          etiqueta="Red cloacal"
          opciones={{ si: 'Tiene', no: 'No tiene' }}
          valor={valor?.cloaca == null ? '' : valor.cloaca ? 'si' : 'no'}
        />
      </Grupo>
      <Grupo titulo="Superficie y uso">
        <Texto
          id="i-superficie"
          name="superficie"
          etiqueta="Superficie del terreno, en m²"
          valor={conComa(valor?.superficie)}
          maximo={15}
          modo="decimal"
        />
        <Texto
          id="i-cubierta"
          name="superficie_cubierta"
          etiqueta="Superficie cubierta, en m²"
          valor={conComa(valor?.superficie_cubierta)}
          maximo={15}
          modo="decimal"
        />
        <Marca name="vivienda_unica" marcada={valor?.vivienda_unica ?? false}>
          Es la primera y única vivienda del titular
        </Marca>
      </Grupo>
      <Grupo titulo="Ubicación y otros datos">
        <Ubicacion valor={valor ?? undefined} />
        <Observaciones id="i-obs" valor={valor?.observaciones} />
      </Grupo>
    </Formulario>
  );
}
