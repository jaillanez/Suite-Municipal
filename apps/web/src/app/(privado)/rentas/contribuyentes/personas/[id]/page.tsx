import type { Metadata } from 'next';
import Link from 'next/link';

import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import type {
  DatosContribuyenteApi,
  FichaPersonaApi,
  InmuebleSuyoApi,
  PorUnirApi,
  RegistroApi,
} from '@/lib/rentas';

import { Accion } from '../../../../presupuesto/Accion';
import {
  confirmarInmueble,
  crearComercio,
  crearInmueble,
  guardarContribuyente,
  quitarInmueble,
  vincularInmueble,
} from '../../../acciones';
import { accesoRentas, leer } from '../../../datos';
import { Texto } from '../../Campos';
import { CamposComercio } from '../../FormComercio';
import { CamposContribuyente } from '../../FormContribuyente';
import { CamposInmueble } from '../../FormInmueble';
import { Impagas } from '../../Impagas';
import { elegida, type Pestana, Pestanas } from '../../Pestanas';
import { CAJA, Comercios, Parte, Planes, Tramites, Vacio } from '../../Listas';
import { Baja, Cambios, DadoDeBaja, Datos, Documentacion, type Duenio } from '../../Registro';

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
  const url = `/api/v1/rentas/contribuyentes/personas/${encodeURIComponent(id)}`;
  const [r, g] = await Promise.all([
    leer<FichaPersonaApi>(url, 'No pudimos cargar la ficha.'),
    leer<RegistroApi<DatosContribuyenteApi> & { por_unir: PorUnirApi[] }>(
      `${url}/registro`,
      'No pudimos cargar los datos del contribuyente.',
    ),
  ]);
  if (!r.ok || !g.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.ok ? (g.ok ? '' : g.mensaje) : r.mensaje}
      </p>
    );
  }
  const f = r.datos;
  const { datos: d, documentos, cambios, por_unir, puede_editar } = g.datos;
  const duenio: Duenio = { que: 'persona', cual: f.id };
  // Lo que todavía no cargó Rentas se propone con lo que ya se sabe.
  const valores = d.version
    ? d
    : {
        ...d,
        nombre: f.nombre === 'Sin nombre cargado' ? '' : f.nombre,
        celular: f.telefonos[0] ?? '',
        correo: f.correos[0] ?? '',
      };
  const impagas = f.planes.reduce((n, p) => n + p.impagas, 0);
  const pendientes = f.tramites.filter((t) => t.estado === 'pendiente').length;
  const pestanas: Pestana[] = [
    { clave: 'inmuebles', titulo: 'Inmuebles', cantidad: f.inmuebles.length },
    { clave: 'comercios', titulo: 'Comercios', cantidad: f.comercios.length },
    { clave: 'tramites', titulo: 'Trámites y certificados', cantidad: f.tramites.length },
    { clave: 'planes', titulo: 'Planes', cantidad: f.planes.length },
    { clave: 'pagos', titulo: 'Pagos', cantidad: f.pagos.length },
    { clave: 'movimientos', titulo: 'Movimientos', cantidad: f.movimientos.length },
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
            ['Domicilio', d.domicilio],
            ['Representante', d.representante],
            ['Observaciones', d.observaciones],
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
        {puede_editar && (
          <div className="mt-4 flex flex-wrap gap-2">
            <Accion
              accion={guardarContribuyente}
              ocultos={{ persona: f.id, version: String(d.version) }}
              texto={d.version ? 'Modificar' : 'Completar sus datos'}
              titulo="Datos del contribuyente"
              textoConfirmar="Guardar"
              ancho="44rem"
            >
              <CamposContribuyente valor={valores} />
            </Accion>
            {d.version > 0 && <Baja duenio={duenio} nombre={f.nombre} bajaEl={d.baja_el} />}
          </div>
        )}
      </section>

      <Pestanas base={`/rentas/contribuyentes/personas/${f.id}`} pestanas={pestanas} actual={ver} />

      {ver === 'inmuebles' && (
        <Parte id="t-inmuebles" titulo="Inmuebles">
          {puede_editar && (
            <div className="mb-4 flex flex-wrap gap-2">
              <Accion
                accion={crearInmueble}
                ocultos={{ persona: f.id }}
                texto="Nuevo inmueble"
                titulo="Nuevo inmueble"
                textoConfirmar="Guardar"
                variante="principal"
                ancho="44rem"
              >
                <CamposInmueble nueva />
              </Accion>
              <Accion
                accion={vincularInmueble}
                ocultos={{ persona: f.id }}
                texto="Vincular uno ya cargado"
                titulo="Vincular un inmueble ya cargado"
                textoConfirmar="Vincular"
              >
                <div className="mt-4">
                  <Texto id="v-nomenclatura" name="nomenclatura" etiqueta="Nomenclatura catastral" maximo={30} modo="numeric" />
                </div>
              </Accion>
            </div>
          )}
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

      {ver === 'comercios' && (
        <Parte id="t-comercios" titulo="Comercios">
          {puede_editar && (
            <div className="mb-4">
              <Accion
                accion={crearComercio}
                ocultos={{ persona: f.id }}
                texto="Nuevo comercio"
                titulo="Nuevo comercio"
                textoConfirmar="Guardar"
                variante="principal"
                ancho="44rem"
              >
                <CamposComercio porUnir={por_unir} />
              </Accion>
            </div>
          )}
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
