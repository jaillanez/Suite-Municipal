import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { CONDICIONES, type DatosComercioApi, type PorUnirApi, type RegistroApi } from '@/lib/rentas';

import { Accion } from '../../../../presupuesto/Accion';
import { guardarComercio } from '../../../acciones';
import { accesoRentas, leer } from '../../../datos';
import { CamposComercio } from '../../FormComercio';
import { CAJA, Parte } from '../../Listas';
import { elegida, type Pestana, Pestanas } from '../../Pestanas';
import { Baja, Cambios, DadoDeBaja, Datos, Documentacion, type Duenio } from '../../Registro';
import { VerEnMapa } from '../../VerEnMapa';

export const metadata: Metadata = { title: 'Comercio · Rentas' };

export default async function Comercio({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const { id } = await params;
  const r = await leer<RegistroApi<DatosComercioApi> & { por_unir: PorUnirApi[] }>(
    `/api/v1/rentas/contribuyentes/comercios/${encodeURIComponent(id)}/registro`,
    'No pudimos cargar el comercio.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const { datos: c, documentos, cambios, puede_editar } = r.datos;
  const duenio: Duenio = { que: 'comercio', cual: c.id };
  const pestanas: Pestana[] = [
    { clave: 'documentos', titulo: 'Documentación', cantidad: documentos.length },
    { clave: 'cambios', titulo: 'Cambios', cantidad: cambios.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-comercio" className={CAJA}>
        <h2 id="t-comercio" className="text-lg font-semibold">
          {c.nombre}
        </h2>
        <DadoDeBaja el={c.baja_el} motivo={c.motivo_baja} />
        <Datos
          datos={[
            [
              'Contribuyente',
              <Link
                key="t"
                href={`/rentas/contribuyentes/personas/${c.titular_id}?ver=comercios`}
                prefetch={false}
                className="text-marca-700 underline"
              >
                {c.titular || 'Sin nombre cargado'}, {c.titular_documento}
              </Link>,
            ],
            ['Número de comercio', c.numero],
            ['Rubro', c.rubro],
            ['Domicilio', c.domicilio],
            ['Nomenclatura', c.nomenclatura],
            ['Condición ante ARCA', CONDICIONES[c.condicion]],
            ['Inicio de actividades', fechaCalendario(c.inicio_el)],
            ['Celular', c.celular],
            ['Correo', c.correo],
            ['Ubicación', c.latitud && c.longitud && <VerEnMapa key="u" latitud={c.latitud} longitud={c.longitud} />],
            ['Observaciones', c.observaciones],
          ]}
        />
        {puede_editar && (
          <div className="mt-4 flex flex-wrap gap-2">
            <Accion
              accion={guardarComercio}
              ocultos={{ comercio: c.id, version: String(c.version) }}
              texto="Modificar"
              titulo="Modificar el comercio"
              textoConfirmar="Guardar"
              ancho="44rem"
            >
              <CamposComercio valor={c} porUnir={r.datos.por_unir} />
            </Accion>
            <Baja duenio={duenio} nombre={c.nombre} bajaEl={c.baja_el} />
          </div>
        )}
      </section>
      <Pestanas base={`/rentas/contribuyentes/comercios/${c.id}`} pestanas={pestanas} actual={ver} />
      {ver === 'documentos' && (
        <Parte id="t-documentos" titulo="Documentación">
          <Documentacion duenio={duenio} documentos={documentos} edita={puede_editar} />
        </Parte>
      )}
      {ver === 'cambios' && (
        <Parte id="t-cambios" titulo="Cambios">
          <Cambios cambios={cambios} />
        </Parte>
      )}
    </div>
  );
}
