import type { Metadata } from 'next';

import { CLASE_CAMPO } from '@/lib/clases';
import { API_COMERCIO, type DescargoApi, type InspectorApi, type ItemControlApi } from '@/lib/comercio';
import { fechaHora } from '@/lib/fechas';

import { accesoHabilitaciones, leer } from '../../../habilitaciones/datos';
import { Accion } from '../../../presupuesto/Accion';
import { CAJA, Vacio } from '../../../rentas/contribuyentes/Listas';
import { Pestanas, elegida } from '../../../rentas/contribuyentes/Pestanas';
import { Problema } from '../../../rentas/contribuyentes/Problema';
import { anularCredencial, guardarControl, guardarDescargo, guardarInspector } from '../../acciones';
import { PorPaginas } from '@/components/PorPaginas';

export const metadata: Metadata = { title: 'Inspectores · Comercio' };

const ETIQUETA = 'mt-4 block text-sm font-medium';
const TILDE = 'mt-3 flex items-center gap-2 text-sm';

export default async function Inspectores({ searchParams }: { searchParams: Promise<{ ver?: string | string[] }> }) {
  const acceso = await accesoHabilitaciones();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera } = acceso.datos;
  const [inspectores, control, descargo] = await Promise.all([
    leer<InspectorApi[]>(`${API_COMERCIO}/inspectores`, 'No pudimos cargar los inspectores.'),
    leer<ItemControlApi[]>(`${API_COMERCIO}/control`, 'No pudimos cargar la lista de control.'),
    leer<DescargoApi>(`${API_COMERCIO}/descargo`, 'No pudimos cargar los datos del acta.'),
  ]);
  const pestanas = [
    { clave: 'inspectores', titulo: 'Inspectores', cantidad: inspectores.ok ? inspectores.datos.length : undefined },
    { clave: 'control', titulo: 'Qué se controla', cantidad: control.ok ? control.datos.length : undefined },
    { clave: 'acta', titulo: 'Acta y celular' },
  ];
  const ver = elegida(pestanas, (await searchParams).ver);
  return (
    <div className="space-y-5 text-sm">
      <Pestanas base="/comercio/inspecciones/inspectores" pestanas={pestanas} actual={ver} nombre="Secciones de inspectores" />

      {ver === 'inspectores' && (
        <section aria-labelledby="t-inspectores" className={CAJA}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 id="t-inspectores" className="text-base font-semibold">
              Inspectores
            </h2>
            {opera && (
              <Accion
                accion={guardarInspector}
                ocultos={{ inspector: '' }}
                texto="Agregar inspector"
                titulo="Agregar un inspector"
                variante="principal"
                textoConfirmar="Agregar"
              >
                <CamposInspector />
              </Accion>
            )}
          </div>
          {!inspectores.ok ? (
            <Problema mensaje={inspectores.mensaje} />
          ) : inspectores.datos.length === 0 ? (
            <Vacio>Todavía no hay inspectores.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={inspectores.datos.map((i) => (
                <li key={i.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <p className="font-medium">{i.nombre}</p>
                    <p className="break-all text-suave">{i.email || 'Falta el correo con el que ingresa: no puede recibir rutas'}</p>
                    <p className="text-xs text-suave">
                      {!i.activo
                        ? 'Dado de baja'
                        : i.credencial_vence_en
                          ? `Credencial hasta el ${fechaHora(i.credencial_vence_en)}`
                          : 'Todavía no abrió su credencial'}
                    </p>
                  </div>
                  {opera && (
                    <div className="flex gap-2">
                      {i.credencial_vence_en && (
                        <Accion
                          accion={anularCredencial}
                          ocultos={{ inspector: i.id }}
                          texto="Anular credencial"
                          titulo="Anular la credencial"
                          descripcion="El código QR que circula deja de valer. Al volver a abrirla, recibe uno nuevo."
                          variante="peligro"
                          accesible={i.nombre}
                        />
                      )}
                      <Accion
                        accion={guardarInspector}
                        ocultos={{ inspector: i.id }}
                        texto="Modificar"
                        titulo="Modificar el inspector"
                        accesible={i.nombre}
                        textoConfirmar="Guardar"
                      >
                        <CamposInspector i={i} />
                      </Accion>
                    </div>
                  )}
                </li>
              ))}
            />
          )}
        </section>
      )}

      {ver === 'control' && (
        <section aria-labelledby="t-control" className={CAJA}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 id="t-control" className="text-base font-semibold">
              Qué se controla en cada visita
            </h2>
            {opera && (
              <Accion
                accion={guardarControl}
                ocultos={{ item: '' }}
                texto="Agregar"
                titulo="Agregar a la lista de control"
                accesible="a la lista de control"
                textoConfirmar="Agregar"
              >
                <CamposControl orden={control.ok ? control.datos.length + 1 : 1} />
              </Accion>
            )}
          </div>
          {!control.ok ? (
            <Problema mensaje={control.mensaje} />
          ) : control.datos.length === 0 ? (
            <Vacio>La lista está vacía.</Vacio>
          ) : (
            <PorPaginas
              className="divide-y divide-borde"
              renglones={control.datos.map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-3 py-2">
                  <span className={c.activo ? '' : 'text-suave line-through'}>{c.texto}</span>
                  {opera && (
                    <Accion
                      accion={guardarControl}
                      ocultos={{ item: c.id }}
                      texto="Modificar"
                      titulo="Modificar el control"
                      accesible={c.texto}
                      textoConfirmar="Guardar"
                    >
                      <CamposControl c={c} orden={c.orden} />
                    </Accion>
                  )}
                </li>
              ))}
            />
          )}
        </section>
      )}

      {ver === 'acta' && (
        <section aria-labelledby="t-descargo" className={CAJA}>
          {!descargo.ok ? (
            <Problema mensaje={descargo.mensaje} />
          ) : (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 id="t-descargo" className="text-base font-semibold">
                  Dónde se presenta un descargo
                </h2>
                {opera && (
                  <Accion
                    accion={guardarDescargo}
                    ocultos={{}}
                    texto="Modificar"
                    titulo="Datos del acta y del celular"
                    accesible="los datos del acta"
                    textoConfirmar="Guardar"
                  >
                    {(
                      [
                        ['oficina', 'Oficina', 'Dirección de Comercio, calle y número'],
                        ['horario', 'Horario', 'Lunes a viernes de 7:30 a 13'],
                        ['contacto', 'Teléfono o correo', '264 4123456'],
                      ] as const
                    ).map(([campo, etiqueta, ejemplo]) => (
                      <div key={campo}>
                        <label htmlFor={`d-${campo}`} className={ETIQUETA}>
                          {etiqueta}
                        </label>
                        <input
                          id={`d-${campo}`}
                          name={campo}
                          maxLength={200}
                          defaultValue={descargo.datos[campo]}
                          placeholder={ejemplo}
                          className={CLASE_CAMPO}
                        />
                      </div>
                    ))}
                    <label htmlFor="d-horas" className={ETIQUETA}>
                      Horas que el celular del inspector puede estar sin conexión
                    </label>
                    <input
                      id="d-horas"
                      name="sin_senal_horas"
                      type="number"
                      min={1}
                      max={72}
                      required
                      defaultValue={descargo.datos.sin_senal_horas}
                      className={CLASE_CAMPO}
                    />
                    <p className="mt-1 text-xs text-suave">Pasado ese tiempo se borra el padrón del celular. Las visitas sin enviar quedan.</p>
                  </Accion>
                )}
              </div>
              <p>
                {[descargo.datos.oficina, descargo.datos.horario, descargo.datos.contacto].filter(Boolean).join(' · ') || 'Sin cargar'}
              </p>
              {(!descargo.datos.oficina || !descargo.datos.contacto) && (
                <p className="mt-1 text-amber-900">Hasta que se carguen la oficina y el contacto, los comerciantes no pueden firmar el acta.</p>
              )}
              <p className="mt-1 text-suave">Celular sin conexión: hasta {descargo.datos.sin_senal_horas} horas.</p>
            </>
          )}
        </section>
      )}

      </div>
  );
}

function CamposInspector({ i }: { i?: InspectorApi }) {
  return (
    <>
      <label htmlFor="i-nombre" className={ETIQUETA}>
        Nombre y apellido
      </label>
      <input id="i-nombre" name="nombre" required maxLength={120} defaultValue={i?.nombre} className={CLASE_CAMPO} />
      <label htmlFor="i-email" className={ETIQUETA}>
        Correo con el que ingresa a 1908
      </label>
      <input id="i-email" name="email" type="email" required={!i} maxLength={254} defaultValue={i?.email} className={CLASE_CAMPO} />
      {i && (
        <label className={TILDE}>
          <input type="checkbox" name="activo" defaultChecked={i.activo} /> Trabaja como inspector
        </label>
      )}
    </>
  );
}

function CamposControl({ c, orden }: { c?: ItemControlApi; orden: number }) {
  return (
    <>
      <label htmlFor="c-texto" className={ETIQUETA}>
        Qué se controla
      </label>
      <input id="c-texto" name="texto" required maxLength={200} defaultValue={c?.texto} placeholder="Matafuegos al día" className={CLASE_CAMPO} />
      <label htmlFor="c-orden" className={ETIQUETA}>
        Orden
      </label>
      <input id="c-orden" name="orden" type="number" min={0} max={999} required defaultValue={orden} className={CLASE_CAMPO} />
      {c && (
        <label className={TILDE}>
          <input type="checkbox" name="activo" defaultChecked={c.activo} /> Se controla
        </label>
      )}
    </>
  );
}
