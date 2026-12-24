import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import type { FichaPersonaApi, InmuebleSuyoApi } from '@/lib/rentas';

import { Accion } from '../../../../presupuesto/Accion';
import { confirmarInmueble, quitarInmueble } from '../../../acciones';
import { accesoRentas, leer } from '../../../datos';
import { Impagas } from '../../Impagas';
import { elegida, type Pestana, Pestanas } from '../../Pestanas';
import { CAJA, Comercios, Parte, Planes, Tramites, Vacio } from '../../Listas';

export const metadata: Metadata = { title: 'Contribuyente · Rentas' };

const LISTA = 'divide-y divide-borde text-sm';

export default async function Persona({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ ver?: string | string[] }>;
}) {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve_contribuyentes) return null;
  const { id } = await params;
  const r = await leer<FichaPersonaApi>(
    `/api/v1/rentas/contribuyentes/personas/${encodeURIComponent(id)}`,
    'No pudimos cargar la ficha.',
  );
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const f = r.datos;
  const impagas = f.planes.reduce((n, p) => n + p.impagas, 0);
  const pendientes = f.tramites.filter((t) => t.estado === 'pendiente').length;
  const pestanas: Pestana[] = [
    { clave: 'inmuebles', titulo: 'Inmuebles', cantidad: f.inmuebles.length },
    ...(f.comercios ? [{ clave: 'comercios', titulo: 'Comercios', cantidad: f.comercios.length }] : []),
    { clave: 'tramites', titulo: 'Trámites y certificados', cantidad: f.tramites.length },
    { clave: 'planes', titulo: 'Planes', cantidad: f.planes.length },
    { clave: 'pagos', titulo: 'Pagos', cantidad: f.pagos.length },
    { clave: 'movimientos', titulo: 'Movimientos', cantidad: f.movimientos.length },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="space-y-5">
      <section aria-labelledby="t-persona" className={CAJA}>
        <h2 id="t-persona" className="text-lg font-semibold">
          {f.nombre}
        </h2>
        <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-3">
          <Dato etiqueta="DNI o CUIT" valores={[f.documento]} />
          <Dato etiqueta="Teléfono" valores={f.telefonos} />
          <Dato etiqueta="Correo" valores={f.correos} />
        </dl>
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
      </section>

      <Pestanas base={`/rentas/contribuyentes/personas/${f.id}`} pestanas={pestanas} actual={ver} />

      {ver === 'inmuebles' && (
        <Parte id="t-inmuebles" titulo="Inmuebles">
          {f.inmuebles.length === 0 ? (
            <Vacio>No hay ninguno vinculado a su DNI o CUIT.</Vacio>
          ) : (
            <ul className={LISTA}>
              {f.inmuebles.map((i) => (
                <Inmueble key={i.nomenclatura} inmueble={i}>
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
                  <Inmueble key={i.nomenclatura} inmueble={i}>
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

      {ver === 'comercios' && f.comercios && (
        <Parte id="t-comercios" titulo="Comercios">
          <Comercios comercios={f.comercios} />
        </Parte>
      )}

      {ver === 'tramites' && (
        <Parte id="t-tramites" titulo="Trámites y certificados">
          <Tramites tramites={f.tramites} />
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
    </div>
  );
}

function Dato({ etiqueta, valores }: { etiqueta: string; valores: string[] }) {
  if (valores.length === 0) return null;
  return (
    <div className="min-w-0">
      <dt className="text-suave">{etiqueta}</dt>
      {valores.map((v) => (
        <dd key={v} className="break-words">
          {v}
        </dd>
      ))}
    </div>
  );
}

function Inmueble({ inmueble: i, children }: { inmueble: InmuebleSuyoApi; children: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <Link
          href={`/rentas/contribuyentes/${i.nomenclatura}`}
          prefetch={false}
          className="font-medium text-marca-700 underline"
        >
          {i.domicilio || i.nomenclatura}
        </Link>
        <p className="text-suave">
          Nomenclatura {i.nomenclatura}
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
          <p className="text-suave">Sin el detalle de cuotas</p>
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
