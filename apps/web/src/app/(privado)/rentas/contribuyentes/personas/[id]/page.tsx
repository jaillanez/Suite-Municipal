import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/lib/clases';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import { CONDICIONES_IVA, type InmuebleSuyoApi, NATURALEZAS } from '@/lib/rentas';

import { Accion } from '../../../../presupuesto/Accion';
import { confirmarInmueble, quitarInmueble, vincularInmueble } from '../../../acciones';
import { accesoRentas } from '../../../datos';
import { Texto } from '../../Campos';
import { EnlaceRegistro } from '../../EnlaceRegistro';
import { Impagas } from '../../Impagas';
import { CAJA, Comercios, Parte, Planes, Tramites, Vacio } from '../../Listas';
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
} from '../../Registro';
import { leerPersona } from './datos';

export const metadata: Metadata = { title: 'Contribuyente' };

const LISTA = 'divide-y divide-borde text-sm';

export default async function Persona({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_registro) return null;
  const { id } = await params;
  const [r, g] = await leerPersona(id);
  if (!r.ok || !g.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.ok ? (g.ok ? '' : g.mensaje) : r.mensaje}
      </p>
    );
  }
  const f = r.datos;
  const { datos: d, falta, documentos, cambios, puede_editar } = g.datos;
  const { opera, edita_inmuebles, edita_comercios } = acceso.datos;
  const base = `personas/${f.id}`;
  // Puede venir de un plan o un trámite, y se muestra arriba.
  const conContacto = f.telefonos.length + f.correos.length > 0;
  const duenio: Duenio = { que: 'persona', cual: f.id };
  const impagas = f.planes.reduce((n, p) => n + p.impagas, 0);
  const pendientes = f.tramites.filter((t) => t.estado === 'pendiente').length;
  const pestanas: Pestana[] = [
    { clave: 'inmuebles', titulo: 'Inmuebles', cantidad: f.inmuebles.length },
    { clave: 'comercios', titulo: 'Comercios', cantidad: f.comercios.length },
    ...(f.ve_deuda
      ? [
          { clave: 'tramites', titulo: 'Trámites y certificados', cantidad: f.tramites.length },
          { clave: 'planes', titulo: 'Planes', cantidad: f.planes.length },
          { clave: 'pagos', titulo: 'Pagos', cantidad: f.pagos.length },
        ]
      : []),
    { clave: 'movimientos', titulo: 'Movimientos', cantidad: f.movimientos.length },
    { clave: 'datos', titulo: 'Datos' },
    { clave: 'documentos', titulo: 'Documentación', cantidad: documentos.length },
    { clave: 'cambios', titulo: 'Cambios', cantidad: cambios.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-persona" className={CAJA}>
        <h2 id="t-persona" className="text-lg font-semibold">
          {f.nombre}
        </h2>
        <DadoDeBaja el={d.baja_el} motivo={d.motivo_baja} />
        <Datos
          datos={[
            ['DNI o CUIT', d.documento],
            ['Teléfono', f.telefonos.join('\n')],
            ['Correo', f.correos.join('\n')],
            ['Domicilio', d.real.linea],
            [
              'Condición ante el IVA',
              [CONDICIONES_IVA[d.condicion_iva], d.categoria_monotributo && `categoría ${d.categoria_monotributo}`]
                .filter(Boolean)
                .join(', '),
            ],
          ]}
        />
        {f.proveedor && (
          <p className="mt-3 text-sm">
            Proveedor del municipio:{' '}
            <Link href={`/registro-proveedores/${f.proveedor.id}`} prefetch={false} className="text-marca-700 underline">
              {f.proveedor.razon_social}
            </Link>{' '}
            ({f.proveedor.estado.toLowerCase()})
          </p>
        )}
        {(impagas > 0 || pendientes > 0) && (
          <p className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            {impagas > 0 && <Impagas n={impagas} />}
            {pendientes > 0 && (
              <span>{pendientes === 1 ? '1 liquidación sin pagar' : `${pendientes} liquidaciones sin pagar`}</span>
            )}
          </p>
        )}
        <Falta falta={falta.filter((x) => x !== 'Celular o correo' || !conContacto)} />
        {puede_editar && (
          <div className="mt-4 flex flex-wrap gap-2">
            <EnlaceRegistro a={`${base}/editar`} className={CLASE_BOTON_SECUNDARIO}>
              {d.version ? 'Modificar' : 'Completar sus datos'}
            </EnlaceRegistro>
            {opera && d.version > 0 && <Baja duenio={duenio} nombre={f.nombre} bajaEl={d.baja_el} />}
          </div>
        )}
      </section>

      <Pestanas base={base} pestanas={pestanas} actual={ver} />

      {ver === 'inmuebles' && (
        <Parte id="t-inmuebles" titulo="Inmuebles">
          {edita_inmuebles && (
            <div className="mb-4 flex flex-wrap gap-2">
              <EnlaceRegistro a={`${base}/inmueble-nuevo`} className={CLASE_BOTON_PRINCIPAL}>
                Nuevo inmueble
              </EnlaceRegistro>
              <Accion
                accion={vincularInmueble}
                ocultos={{ persona: f.id }}
                texto="Vincular uno ya cargado"
                titulo="Vincular un inmueble ya cargado"
                textoConfirmar="Vincular"
              >
                <div className="mt-4">
                  <Texto id="v-nomenclatura" name="nomenclatura" etiqueta="Nomenclatura catastral" maximo={30} modo="numeric" obligatorio />
                </div>
              </Accion>
            </div>
          )}
          {f.inmuebles.length === 0 ? (
            <Vacio>No hay ninguno vinculado a su DNI o CUIT.</Vacio>
          ) : (
            <ul className={LISTA}>
              {f.inmuebles.map((i) => (
                <Inmueble key={i.nomenclatura} inmueble={i} conCuotas={f.ve_deuda}>
                  {i.confirmado && f.puede_confirmar && (
                    <Accion
                      accion={quitarInmueble}
                      ocultos={{ persona: f.id, nomenclatura: i.nomenclatura }}
                      texto="No es suyo"
                      accesible={i.nomenclatura}
                      titulo="Quitar el inmueble de su ficha"
                      descripcion={`${f.nombre} deja de figurar como titular de ${i.nomenclatura}. Se puede volver a confirmar.`}
                      textoConfirmar="Quitar"
                    />
                  )}
                </Inmueble>
              ))}
            </ul>
          )}
          {f.posibles.length > 0 && (
            <div className="mt-4 rounded-md border border-dashed border-borde p-3">
              <h3 className="text-sm font-medium">Con un nombre parecido: ¿son suyos?</h3>
              <ul className={`mt-2 ${LISTA}`}>
                {f.posibles.map((i) => (
                  <Inmueble key={i.nomenclatura} inmueble={i} conCuotas={f.ve_deuda}>
                    {f.puede_confirmar && (
                      <Accion
                        accion={confirmarInmueble}
                        ocultos={{ persona: f.id, nomenclatura: i.nomenclatura }}
                        texto="Es suyo"
                        accesible={i.nomenclatura}
                        titulo="Confirmar el titular"
                        descripcion={`El inmueble ${i.nomenclatura}, a nombre de ${i.titular}, queda en la ficha de ${f.nombre}, ${f.documento}.`}
                        textoConfirmar="Confirmar"
                      />
                    )}
                  </Inmueble>
                ))}
              </ul>
            </div>
          )}
        </Parte>
      )}

      {ver === 'comercios' && (
        <Parte id="t-comercios" titulo="Comercios">
          {edita_comercios && (
            <div className="mb-4">
              <EnlaceRegistro a={`${base}/comercio-nuevo`} className={`${CLASE_BOTON_PRINCIPAL} inline-block`}>
                Nuevo comercio
              </EnlaceRegistro>
            </div>
          )}
          <Comercios comercios={f.comercios} />
        </Parte>
      )}

      {ver === 'tramites' && (
        <Parte id="t-tramites" titulo="Trámites y certificados">
          <Tramites tramites={f.tramites} enlaza={acceso.datos.ve} />
        </Parte>
      )}

      {ver === 'planes' && (
        <Parte id="t-planes" titulo="Planes">
          {f.planes.length === 0 ? <Vacio>No figura en los informes de planes.</Vacio> : <Planes planes={f.planes} />}
        </Parte>
      )}

      {ver === 'pagos' && (
        <Parte id="t-pagos" titulo="Pagos">
          {f.pagos.length === 0 ? (
            <Vacio>No hay pagos en la caja de 1908.</Vacio>
          ) : (
            <ul className={LISTA}>
              {f.pagos.map((p) => (
                <li key={p.recibo} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <p>
                      {fechaCalendario(p.fecha)} · Recibo {p.recibo} · {p.medio}
                    </p>
                    <ul className="text-suave">
                      {p.lineas.map((l, n) => (
                        <li key={n}>
                          {l.concepto}
                          {l.detalle && `: ${l.detalle}`}
                        </li>
                      ))}
                    </ul>
                  </div>
                  <p className="font-medium tabular-nums">{pesos(p.importe)}</p>
                </li>
              ))}
            </ul>
          )}
        </Parte>
      )}

      {ver === 'movimientos' && (
        <Parte id="t-movimientos" titulo="Movimientos">
          {f.movimientos.length === 0 ? (
            <Vacio>Todavía no tiene movimientos.</Vacio>
          ) : (
            <ol className={LISTA}>
              {f.movimientos.map((m, n) => (
                <li key={n} className="grid gap-x-4 py-2 sm:grid-cols-[6rem_7rem_1fr_auto]">
                  <span className="text-suave tabular-nums">{fechaCalendario(m.fecha)}</span>
                  <span className="font-medium">{m.que}</span>
                  <span className="min-w-0 break-words">{m.detalle}</span>
                  <span className="tabular-nums sm:text-right">{m.importe && pesos(m.importe)}</span>
                </li>
              ))}
            </ol>
          )}
        </Parte>
      )}

      {ver === 'datos' && (
        <Parte id="t-datos" titulo="Datos">
          <DatosPorGrupo
            grupos={[
              [
                'Quién es',
                [
                  ['DNI o CUIT', d.documento],
                  ['Apellido', d.apellido],
                  ['Nombres', d.nombres],
                  ['Razón social', d.razon_social],
                  ['Naturaleza jurídica', NATURALEZAS[d.naturaleza]],
                ],
              ],
              [
                'Situación impositiva',
                [
                  ['Condición ante el IVA', CONDICIONES_IVA[d.condicion_iva]],
                  ['Categoría de monotributo', d.categoria_monotributo],
                  ['Número de Ingresos Brutos', d.ingresos_brutos],
                  ['Tarjeta RIVA+', d.riva && 'Tiene'],
                ],
              ],
              [
                'Domicilios',
                [
                  ['Real', d.real.linea],
                  ['Fiscal', d.fiscal ? d.fiscal.linea : d.real.linea && 'El mismo que el real'],
                  ['Para avisos y boletas', d.avisos ? d.avisos.linea : d.real.linea && 'El mismo que el real'],
                ],
              ],
              [
                'Contacto',
                [
                  ['Celular', d.celular],
                  ['Otro teléfono', d.telefono],
                  ['Correo', d.correo],
                ],
              ],
              [
                'Representante o apoderado',
                [
                  ['Apellido y nombre', d.representante],
                  ['DNI o CUIT', d.representante_documento],
                  ['Cargo', d.representante_cargo],
                  ['Celular', d.representante_celular],
                  ['Correo', d.representante_correo],
                ],
              ],
              ['Otros datos', [['Observaciones', d.observaciones]]],
            ]}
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
    </div>
  );
}

function Inmueble({
  inmueble: i,
  conCuotas,
  children,
}: {
  inmueble: InmuebleSuyoApi;
  conCuotas: boolean;
  children: React.ReactNode;
}) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <EnlaceRegistro a={i.nomenclatura} className="font-medium text-marca-700 underline">
          {i.domicilio || i.nomenclatura}
        </EnlaceRegistro>
        <p className="text-suave">
          {i.categoria && `Categoría ${i.categoria} · `}Nomenclatura {i.nomenclatura}
          {i.titular && ` · a nombre de ${i.titular}`}
        </p>
        <p className="text-xs text-suave">{i.relaciones.join(' · ')}</p>
      </div>
      <div className="space-y-1 sm:text-right">
        {i.planes > 0 && (
          <p>
            {i.planes === 1 ? '1 plan' : `${i.planes} planes`} <Impagas n={i.impagas} />
          </p>
        )}
        {i.cuotas === null ? (
          conCuotas && <p className="text-suave">Sin el detalle de cuotas</p>
        ) : (
          <p>
            {i.cuotas} cuotas{i.sin_pago > 0 && `, ${i.sin_pago} sin fecha de pago`}
            {i.ultimo_pago && (
              <span className="block text-xs text-suave">Último pago: {fechaCalendario(i.ultimo_pago)}</span>
            )}
          </p>
        )}
        {children}
      </div>
    </li>
  );
}
