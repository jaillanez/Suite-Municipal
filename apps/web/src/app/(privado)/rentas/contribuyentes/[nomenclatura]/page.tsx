import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import {
  CATEGORIAS_INMUEBLE,
  type CuotaApi,
  type DatosInmuebleApi,
  type DelInmuebleApi,
  DISTRITOS,
  type FichaInmuebleApi,
  porAnio,
  type RegistroApi,
  SUBDIVISIONES,
  TIPOS_INMUEBLE,
} from '@/lib/rentas';

import { Accion } from '../../../presupuesto/Accion';
import { cargarTitular } from '../../acciones';
import { accesoRentas, leer } from '../../datos';
import { EnlaceRegistro } from '../EnlaceRegistro';
import { elegida, type Pestana, Pestanas } from '../Pestanas';
import {
  Baja,
  Cambios,
  DadoDeBaja,
  Datos,
  DatosPorGrupo,
  Documentacion,
  type Duenio,
  Falta,
  metros,
  siNo,
} from '../Registro';
import { VerEnMapa } from '../VerEnMapa';
import { CAJA, Comercios, Parte, Planes, Tramites, Vacio } from '../Listas';

export const metadata: Metadata = { title: 'Inmueble' };

export default async function Inmueble({
  params,
  searchParams,
}: {
  params: Promise<{ nomenclatura: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_registro) return null;
  const { nomenclatura } = await params;
  const url = `/api/v1/rentas/contribuyentes/inmuebles/${encodeURIComponent(nomenclatura)}`;
  const [r, m, g] = await Promise.all([
    leer<FichaInmuebleApi>(url, 'No pudimos cargar el inmueble.'),
    leer<DelInmuebleApi>(`${url}/movimientos`, 'No pudimos cargar los trámites del inmueble.'),
    leer<RegistroApi<DatosInmuebleApi | null>>(`${url}/registro`, 'No pudimos cargar los datos del inmueble.'),
  ]);
  if (!r.ok || !g.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.ok ? (g.ok ? '' : g.mensaje) : r.mensaje}
      </p>
    );
  }
  const { inmueble: i, planes, cuotas, cuenta_al } = r.datos;
  const { ve_deuda } = acceso.datos;
  const plan = planes[0];
  const { datos: d, falta, documentos, cambios, puede_editar } = g.datos;
  const duenio: Duenio = { que: 'inmueble', cual: r.datos.nomenclatura };
  const deInforme = i?.domicilio ?? plan?.domicilio;
  const datos: [string, React.ReactNode][] = [
    ['Nomenclatura', r.datos.nomenclatura],
    ['Domicilio', d?.partes.linea || deInforme],
    // Lo cargado en 1908 manda; lo del informe queda a la vista si es distinto.
    ['Domicilio en el informe', d?.partes.linea && deInforme !== d.partes.linea ? deInforme : ''],
    ['Barrio', !d?.partes.barrio && i?.barrio],
    ['Categoría', d?.categoria && `${d.categoria}${d.propiedad_horizontal ? ' PH' : ''}`],
    ['Edificado o baldío', d && TIPOS_INMUEBLE[d.tipo]],
    ['Ubicación', d?.latitud && d.longitud && <VerEnMapa key="u" latitud={d.latitud} longitud={d.longitud} />],
    ['Parcela', i?.parcela],
    ['Alta', i?.alta ? fechaCalendario(i.alta) : undefined],
    ['Baja', i?.baja ? fechaCalendario(i.baja) : undefined],
  ];
  const al = i?.al ?? plan?.al;
  const pestanas: Pestana[] = [
    ...(ve_deuda
      ? [
          { clave: 'cuotas', titulo: 'Cuotas', cantidad: cuotas.length },
          { clave: 'planes', titulo: 'Planes', cantidad: planes.length },
        ]
      : []),
    ...(ve_deuda && m.ok ? [{ clave: 'tramites', titulo: 'Trámites y certificados', cantidad: m.datos.tramites.length }] : []),
    ...(m.ok ? [{ clave: 'comercios', titulo: 'Comercios', cantidad: m.datos.comercios.length }] : []),
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'documentos', titulo: 'Documentación', cantidad: documentos.length },
    { clave: 'cambios', titulo: 'Cambios', cantidad: cambios.length },
  ];
  // Sin su cuenta corriente, abre en los planes si tiene.
  const ver = elegida(pestanas, (await searchParams).ver, !ve_deuda ? 'datos' : cuenta_al === null && planes.length > 0 ? 'planes' : 'cuotas');
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-titular" className={CAJA}>
        <h2 id="t-titular" className="text-lg font-semibold">
          {i?.titular || plan?.titular || (m.ok && m.datos.titulares[0]?.nombre) || 'Sin titular'}
        </h2>
        <DadoDeBaja el={d?.baja_el ?? null} motivo={d?.motivo_baja ?? ''} />
        <Datos datos={datos} />
        {al && (
          <p className="mt-3 text-xs text-suave">
            {d ? 'Informe' : 'Datos'} al {fechaCalendario(al)}.
            {!i && ' Salen del plan de pago: el inmueble no está en los padrones subidos.'}
          </p>
        )}
        <Falta falta={falta} />
        {puede_editar && (
          <div className="mt-4 flex flex-wrap gap-2">
            <EnlaceRegistro a={`${r.datos.nomenclatura}/editar`} className={CLASE_BOTON_SECUNDARIO}>
              {d ? 'Modificar' : 'Completar sus datos'}
            </EnlaceRegistro>
            {d && <Baja duenio={duenio} nombre={`Inmueble ${r.datos.nomenclatura}`} bajaEl={d.baja_el} />}
          </div>
        )}
        {m.ok && <Titulares nomenclatura={r.datos.nomenclatura} datos={m.datos} />}
      </section>
      <Pestanas base={r.datos.nomenclatura} pestanas={pestanas} actual={ver} />
      {ver === 'cuotas' && (
        <Parte id="t-cuotas" titulo="Cuotas">
          {cuenta_al === null ? (
            <div className="space-y-2 text-sm">
              <p>Falta subir la cuenta corriente de este inmueble. Por eso no se ve el detalle de sus cuotas.</p>
              <p>
                Es el informe «vista completa» de la cuenta corriente, del sistema actual de Rentas, para la nomenclatura{' '}
                {r.datos.nomenclatura}.{' '}
                {acceso.datos.opera ? (
                  <>
                    Se sube en{' '}
                    <Link href="/rentas/contribuyentes/informes" className="text-marca-700 underline">
                      Informes subidos
                    </Link>
                    .
                  </>
                ) : (
                  'Lo sube la oficina de Rentas.'
                )}
              </p>
            </div>
          ) : (
            <Cuenta cuotas={cuotas} al={cuenta_al} />
          )}
        </Parte>
      )}
      {ver === 'planes' && (
        <Parte id="t-planes" titulo="Planes">
          {planes.length === 0 ? <Vacio>No figura en los informes de planes.</Vacio> : <Planes planes={planes} abreFicha />}
        </Parte>
      )}
      {ver === 'tramites' && m.ok && (
        <Parte id="t-tramites" titulo="Trámites y certificados">
          <Tramites tramites={m.datos.tramites} conNombre enlaza={acceso.datos.ve} />
        </Parte>
      )}
      {ver === 'datos' && (
        <Parte id="t-datos" titulo="Datos">
          <DatosPorGrupo
            grupos={
              d
                ? [
                    [
                      'Domicilio',
                      [
                        ['Domicilio', d.partes.linea],
                        ['Distrito', DISTRITOS[d.distrito]],
                      ],
                    ],
                    [
                      'Para la tasa',
                      [
                        ['Edificado o baldío', TIPOS_INMUEBLE[d.tipo]],
                        ['Categoría', d.categoria && `${d.categoria}: ${CATEGORIAS_INMUEBLE[d.categoria]}`],
                        ['Propiedad horizontal', d.propiedad_horizontal && 'Sí'],
                        ['Unidades funcionales de más', d.unidades_excedentes || ''],
                        ['Subdivisión', SUBDIVISIONES[d.subdivision]],
                        ['Unidades resultantes', d.unidades_resultantes],
                        ['Consorcio que cobra la tasa', d.consorcio],
                        ['Red cloacal', siNo(d.cloaca)],
                      ],
                    ],
                    [
                      'Superficie y uso',
                      [
                        ['Superficie del terreno', metros(d.superficie)],
                        ['Superficie cubierta', metros(d.superficie_cubierta)],
                        ['Primera y única vivienda', d.vivienda_unica && 'Sí'],
                      ],
                    ],
                    ['Otros datos', [['Observaciones', d.observaciones]]],
                  ]
                : []
            }
          />
        </Parte>
      )}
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
      {ver === 'comercios' && m.ok && (
        <Parte id="t-comercios" titulo="Comercios">
          <Comercios comercios={m.datos.comercios} />
        </Parte>
      )}
      {!m.ok && (
        <p role="alert" className="text-sm text-error">
          {m.mensaje}
        </p>
      )}
    </div>
  );
}

function Titulares({ nomenclatura, datos }: { nomenclatura: string; datos: DelInmuebleApi }) {
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
      {datos.titulares.map((t) => (
        <EnlaceRegistro key={t.id} a={`personas/${t.id}`} className="text-marca-700 underline">
          Ver la ficha de {t.nombre}, {t.documento}
        </EnlaceRegistro>
      ))}
      {datos.puede_confirmar && (
        <Accion
          accion={cargarTitular}
          ocultos={{ nomenclatura }}
          texto={datos.titulares.length ? 'Agregar otro titular' : 'Cargar DNI o CUIT del titular'}
          titulo="Titular del inmueble"
          textoConfirmar="Guardar"
        >
          <label htmlFor="t-documento" className="text-sm font-medium">
            DNI o CUIT
          </label>
          <input
            id="t-documento"
            name="documento"
            required
            maxLength={20}
            inputMode="numeric"
            autoComplete="off"
            className={CLASE_CAMPO}
          />
        </Accion>
      )}
    </div>
  );
}

function Cuenta({ cuotas, al }: { cuotas: CuotaApi[]; al: string }) {
  const sinPago = cuotas.filter((c) => !c.pagada_el).length;
  return (
    <>
      <p className="text-sm">
        {cuotas.length} cuotas al {fechaCalendario(al)}.{' '}
        {sinPago === 0
          ? 'Todas tienen fecha de pago.'
          : sinPago === 1
            ? 'Hay 1 sin fecha de pago.'
            : `Hay ${sinPago} sin fecha de pago.`}
      </p>
      <div className="mt-3 divide-y divide-borde border-y border-borde text-sm">
        {porAnio(cuotas).map((a, n) => (
          <details key={a.anio} open={n === 0 || a.sinPago > 0}>
            <summary className="cursor-pointer py-2">
              <span className="font-medium">{a.anio}</span>{' '}
              <span className={a.sinPago ? 'text-error' : 'text-suave'}>
                {a.cuotas.length} cuotas{a.sinPago > 0 && `, ${a.sinPago} sin fecha de pago`}
              </span>
            </summary>
            <div className="mb-3 overflow-x-auto">
              <table className="w-full">
                <caption className="sr-only">Cuotas de {a.anio}</caption>
                <thead className="bg-fondo text-left text-suave">
                  <tr>
                    <th className="px-3 py-1.5 font-medium">Cuota</th>
                    <th className="px-3 py-1.5 text-right font-medium">Importe</th>
                    <th className="px-3 py-1.5 text-right font-medium">Bonificación</th>
                    <th className="px-3 py-1.5 font-medium">Vence</th>
                    <th className="px-3 py-1.5 font-medium">Pagada</th>
                  </tr>
                </thead>
                <tbody>
                  {a.cuotas.map((c) => (
                    <tr key={c.cuota} className="border-t border-borde">
                      <td className="px-3 py-1.5">{c.cuota}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap tabular-nums">{pesos(c.importe)}</td>
                      <td className="px-3 py-1.5 text-right whitespace-nowrap tabular-nums">
                        {Number(c.bonificacion) > 0 ? pesos(c.bonificacion) : ''}
                      </td>
                      <td className="px-3 py-1.5">{c.vence_el && fechaCalendario(c.vence_el)}</td>
                      <td className={`px-3 py-1.5 ${c.pagada_el ? '' : 'text-error'}`}>
                        {c.pagada_el ? fechaCalendario(c.pagada_el) : 'Sin fecha de pago'}
                        {c.plan && <span className="block text-xs text-suave">En el plan {c.plan}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        ))}
      </div>
    </>
  );
}
