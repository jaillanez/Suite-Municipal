import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_SECUNDARIO } from '@/components/Modal';
import { pesos } from '@/lib/presupuesto';
import {
  CONDICIONES_IVA,
  MODALIDADES,
  REGIMENES_ESPECIALES,
  type RegistroComercioApi,
  TENENCIAS,
} from '@/lib/rentas';

import { accesoRentas, leer } from '../../../datos';
import { CAJA, Parte, Vacio } from '../../Listas';
import { elegida, type Pestana, Pestanas } from '../../Pestanas';
import {
  Baja,
  Cambios,
  DadoDeBaja,
  Datos,
  DatosPorGrupo,
  Documentacion,
  type Duenio,
  Falta,
  fecha,
  metros,
} from '../../Registro';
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
  const r = await leer<RegistroComercioApi>(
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
  const { datos: c, falta, encuadre, documentos, cambios, puede_editar } = r.datos;
  const duenio: Duenio = { que: 'comercio', cual: c.id };
  const pestanas: Pestana[] = [
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'habilitacion', titulo: 'Habilitación' },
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
            ['Domicilio', c.partes.linea],
            ['Cómo paga la Tasa Comercial', encuadre],
            ['Habilitación', r.datos.habilitacion?.estado ?? r.datos.estado_solicitud],
            ['Celular', c.celular],
            ['Correo', c.correo],
            ['Ubicación', c.latitud && c.longitud && <VerEnMapa key="u" latitud={c.latitud} longitud={c.longitud} />],
          ]}
        />
        <Falta falta={falta} />
        {puede_editar && (
          <div className="mt-4 flex flex-wrap gap-2">
            <Link href={`/rentas/contribuyentes/comercios/${c.id}/editar`} className={CLASE_BOTON_SECUNDARIO}>
              Modificar
            </Link>
            <Baja duenio={duenio} nombre={c.nombre} bajaEl={c.baja_el} />
          </div>
        )}
      </section>
      <Pestanas base={`/rentas/contribuyentes/comercios/${c.id}`} pestanas={pestanas} actual={ver} />
      {ver === 'datos' && (
        <Parte id="t-datos" titulo="Datos">
          <DatosPorGrupo
            grupos={[
              [
                'Qué comercio es',
                [
                  ['Nombre', c.nombre],
                  ['Rubro', c.rubro],
                  ['Número de comercio', c.numero],
                  ['Modalidad', MODALIDADES[c.modalidad]],
                  ['Inicio de actividades', fecha(c.inicio_el)],
                  ['Inscripción municipal', fecha(c.inscripto_el)],
                ],
              ],
              [
                'Domicilio y local',
                [
                  ['Domicilio', c.partes.linea],
                  [
                    'Inmueble',
                    c.nomenclatura && (
                      <Link
                        key="n"
                        href={`/rentas/contribuyentes/${c.nomenclatura}`}
                        prefetch={false}
                        className="text-marca-700 underline"
                      >
                        {c.nomenclatura}
                      </Link>
                    ),
                  ],
                  ['Superficie', metros(c.superficie)],
                  ['Cómo ocupa el local', TENENCIAS[c.tenencia]],
                  ['Galería o centro comercial', c.galeria],
                  ['La concesión vence el', fecha(c.concesion_hasta)],
                  ['La libreta sanitaria vence el', fecha(c.libreta_vence_el)],
                  ['Manipulación de alimentos vence el', fecha(c.manipulacion_vence_el)],
                ],
              ],
              [
                'Tasa Comercial',
                [
                  ['Cómo paga', encuadre],
                  ['Condición ante el IVA del contribuyente', CONDICIONES_IVA[c.titular_condicion_iva]],
                  ['Régimen especial', REGIMENES_ESPECIALES[c.regimen]],
                  ['Zona', c.zona],
                  ['Alumnos matriculados', c.alumnos],
                  ['Ingresos del mes', c.ingresos && pesos(c.ingresos)],
                  ['Mes declarado', c.ingresos_mes && `${c.ingresos_mes.slice(5, 7)}/${c.ingresos_mes.slice(0, 4)}`],
                  ['Fecha de la declaración jurada', fecha(c.declarado_el)],
                  ['Vende por temporada', c.estacional && 'Sí'],
                ],
              ],
              [
                'Vereda, estacionamiento y publicidad',
                [
                  ['Mesas y sillas en la vereda', metros(c.mesas_m2)],
                  ['Estacionamientos reservados', c.boxes || ''],
                  ['Carteles y publicidad', c.anuncios.map((a) => a.linea).join('\n')],
                ],
              ],
              ['Otros datos', [['Observaciones', c.observaciones]]],
            ]}
          />
        </Parte>
      )}
      {ver === 'habilitacion' && (
        <Parte id="t-habilitacion" titulo="Habilitación">
          <Habilitacion registro={r.datos} />
        </Parte>
      )}
      {ver === 'documentos' && (
        <Parte id="t-documentos" titulo="Documentación">
          <Documentacion duenio={duenio} documentos={documentos} edita={puede_editar} papeles={r.datos.papeles.map((x) => x.nombre)} />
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

/** Lo que lleva Habilitaciones; acá solo se consulta. */
function Habilitacion({ registro: r }: { registro: RegistroComercioApi }) {
  const h = r.habilitacion;
  const enTramite = r.datos.solicitud_id;
  if (enTramite && !r.estado_solicitud) {
    return (
      <Vacio>
        Está unido a su trámite de Habilitaciones. Para verlo, tu oficina tiene que figurar entre las que consultan
        Habilitaciones, en la Configuración de ese módulo.
      </Vacio>
    );
  }
  return (
    <div className="space-y-4 text-sm">
      {enTramite ? (
        <p>
          <Link
            href={h ? `/habilitaciones/${h.id}` : `/habilitaciones/solicitudes/${enTramite}`}
            prefetch={false}
            className="text-marca-700 underline"
          >
            Ver el trámite en Habilitaciones
          </Link>
        </p>
      ) : (
        <Vacio>No está unido a un trámite de Habilitaciones.</Vacio>
      )}
      <DatosPorGrupo
        grupos={[
          [
            'Estado',
            [
              ['Estado', h?.estado ?? r.estado_solicitud],
              ['Provisoria desde el', fecha(h?.provisoria_en)],
              ['Definitiva desde el', fecha(h?.definitiva_en)],
              ['Vence el', fecha(h?.vence_el)],
              ['Tiene que corregir', h?.observaciones],
              ['Plazo para corregir', fecha(h?.subsanar_hasta)],
              ['Decretos', h?.decretos.map((d) => `${d.numero}/${d.anio}, del ${fecha(d.fecha)}`).join('\n')],
            ],
          ],
          [
            'Inspecciones',
            (h?.inspecciones ?? []).map((i) => [
              `${fecha(i.fecha)}, ${i.inspector}`,
              [i.conforme ? 'Conforme' : 'No conforme', i.observaciones].filter(Boolean).join(': '),
            ]),
          ],
          [
            'Papeles',
            r.papeles.map((p) => [`${p.nombre}${p.obligatorio ? '' : ' (opcional)'}`, p.presentado ? 'Presentado' : 'Falta']),
          ],
          ['Requisitos de su rubro', r.requisitos.length ? [['Tiene que cumplir', r.requisitos.join('\n')]] : []],
        ]}
      />
    </div>
  );
}
