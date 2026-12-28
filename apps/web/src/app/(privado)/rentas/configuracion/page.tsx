import type { Metadata } from 'next';
import { Fragment } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';
import { fechaHora } from '@/lib/fechas';
import type { ConfigRentasApi } from '@/lib/rentas';

import { Accion } from '../../presupuesto/Accion';
import { guardarConfiguracion } from '../acciones';
import { accesoRentas, leer } from '../datos';

export const metadata: Metadata = { title: 'Configuración · Rentas' };

const ETIQUETA = 'mt-4 block text-sm font-medium';

const REDONDEO: Record<ConfigRentasApi['redondeo'], string> = {
  al_final: 'Al final, después de las bonificaciones. Ej.: $ 15.200 menos 20 % y menos 10 % da $ 10.900',
  antes: 'Antes de las bonificaciones. Ej.: $ 15.200 menos 20 % y menos 10 % da $ 10.944',
};
const BALDIO: Record<ConfigRentasApi['orden_baldio'], string> = {
  tope_primero: 'La mitad del descuento total. Ej.: 20 % y 10 % descuentan 28 %, queda 14 %',
  mitad_primero: 'La mitad de cada una. Ej.: 20 % y 10 % pasan a 10 % y 5 %, descuentan 14,5 %',
};
const TOPE = {
  no: 'No: se descuentan todas las que correspondan, una sobre el resultado de la otra',
  si: 'Sí: entre todas no descuentan más que el tope cargado en «Valores de la OTA»',
};

const DE_COMERCIO: ['comercio_carga' | 'comercio_ve_deuda', string][] = [
  ['comercio_carga', 'Carga y modifica contribuyentes y comercios'],
  ['comercio_ve_deuda', 'Ve cuotas, planes, liquidaciones y pagos'],
];

export default async function ConfiguracionRentas() {
  const acceso = await accesoRentas();
  if (!acceso.ok || !acceso.datos.ve) return null;
  const { opera, configura } = acceso.datos;
  const r = await leer<ConfigRentasApi>('/api/v1/rentas/configuracion', 'No pudimos cargar la configuración.');
  if (!r.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
        {r.mensaje}
      </p>
    );
  }
  const c = r.datos;
  const oficinas = Object.entries(c.oficinas);
  const nombre = (codigo: string) => (c.oficinas[codigo] ? `${c.oficinas[codigo]} (${codigo})` : codigo);
  const rubros = Object.entries(c.nombres_rubros);
  const oficinasDe = (g: string) => (c.rubros[g]?.length ? c.rubros[g].map(nombre).join(', ') : 'solo Rentas');
  return (
    <section className="rounded-lg border border-borde bg-white p-4" aria-labelledby="t-config">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="t-config" className="font-semibold">
            Oficinas y criterios de cálculo
          </h2>
          <p className="mt-1 text-xs text-suave">
            Último cambio: {fechaHora(c.actualizado_en)} ({c.actualizado_por})
          </p>
        </div>
        {opera && (
          <Accion
            accion={guardarConfiguracion}
            ocultos={{}}
            texto="Modificar configuración"
            titulo="Configuración de Rentas"
            variante="principal"
            textoConfirmar="Guardar"
            ancho="44rem"
          >
            {configura ? (
              <>
                <label htmlFor="c-oficina" className={ETIQUETA}>
                  Oficina de Rentas <span className="font-normal text-suave">(carga los valores)</span>
                </label>
                <select id="c-oficina" name="oficina_rentas" defaultValue={c.oficina_rentas} className={CLASE_CAMPO}>
                  <option value="">Ninguna (solo administradores)</option>
                  {oficinas.map(([codigo, n]) => (
                    <option key={codigo} value={codigo}>
                      {n} ({codigo})
                    </option>
                  ))}
                </select>
                <fieldset className="mt-4">
                  <legend className="text-sm font-medium">
                    Oficinas que solo consultan <span className="font-normal text-suave">(ven los valores y las liquidaciones, y calculan)</span>
                  </legend>
                  <div className="mt-1 grid gap-1 sm:grid-cols-2">
                    {oficinas.map(([codigo, n]) => (
                      <label key={codigo} className="flex items-center gap-2 text-sm">
                        <input
                          type="checkbox"
                          name="oficinas_consulta"
                          value={codigo}
                          defaultChecked={c.oficinas_consulta.includes(codigo)}
                        />
                        {n} ({codigo})
                      </label>
                    ))}
                  </div>
                </fieldset>
                <fieldset className="mt-4">
                  <legend className="text-sm font-medium">
                    Qué oficina liquida cada rubro{' '}
                    <span className="font-normal text-suave">(Rentas puede liquidar todos)</span>
                  </legend>
                  {rubros.map(([g, n]) => (
                    <details key={g} className="mt-1 rounded-md border border-borde px-3 py-2 text-sm">
                      <summary className="cursor-pointer">
                        {n}: <span className="text-suave">{oficinasDe(g)}</span>
                      </summary>
                      <input type="hidden" name="rubro" value={g} />
                      <div className="mt-2 grid gap-1 sm:grid-cols-2">
                        {oficinas.map(([codigo, o]) => (
                          <label key={codigo} className="flex items-center gap-2">
                            <input
                              type="checkbox"
                              name={`oficinas:${g}`}
                              value={codigo}
                              defaultChecked={c.rubros[g]?.includes(codigo)}
                            />
                            {o} ({codigo})
                          </label>
                        ))}
                      </div>
                    </details>
                  ))}
                </fieldset>
                <fieldset className="mt-4 text-sm">
                  <legend className="font-medium">
                    La oficina de Comercio <span className="font-normal text-suave">(comparte los contribuyentes con Rentas)</span>
                  </legend>
                  {DE_COMERCIO.map(([campo, etiqueta]) => (
                    <label key={campo} className="mt-1 flex items-center gap-2">
                      <input type="checkbox" name={campo} defaultChecked={c[campo]} />
                      {etiqueta}
                    </label>
                  ))}
                </fieldset>
              </>
            ) : (
              <>
                <input type="hidden" name="oficina_rentas" value={c.oficina_rentas} />
                {c.oficinas_consulta.map((o) => (
                  <input key={o} type="hidden" name="oficinas_consulta" value={o} />
                ))}
                {DE_COMERCIO.map(([campo]) => c[campo] && <input key={campo} type="hidden" name={campo} value="on" />)}
                {Object.entries(c.rubros).map(([g, lista]) => (
                  <Fragment key={g}>
                    <input type="hidden" name="rubro" value={g} />
                    {lista.map((o) => (
                      <input key={o} type="hidden" name={`oficinas:${g}`} value={o} />
                    ))}
                  </Fragment>
                ))}
                <p className="mt-3 text-sm text-suave">Las oficinas y lo que puede Comercio los elige un administrador.</p>
              </>
            )}
            <label htmlFor="c-dias" className={ETIQUETA}>
              Días para pagar una liquidación <span className="font-normal text-suave">(después vence y hay que hacer otra)</span>
            </label>
            <input
              id="c-dias"
              name="dias_vencimiento"
              inputMode="numeric"
              required
              maxLength={3}
              defaultValue={c.dias_vencimiento}
              className={`${CLASE_CAMPO} max-w-24`}
            />
            <Opciones
              nombre="redondeo"
              titulo="Cuándo se redondea a los $ 100 (artículo 3)"
              opciones={REDONDEO}
              elegida={c.redondeo}
            />
            <Opciones
              nombre="orden_baldio"
              titulo="Bonificaciones de un baldío (artículo 7)"
              opciones={BALDIO}
              elegida={c.orden_baldio}
            />
            <Opciones
              nombre="aplica_tope"
              titulo="Tope de las bonificaciones (artículo 7)"
              opciones={TOPE}
              elegida={c.aplica_tope ? 'si' : 'no'}
            />
          </Accion>
        )}
      </div>
      <dl className="mt-4 space-y-3 text-sm">
        <Dato titulo="Oficina de Rentas" valor={c.oficina_rentas ? nombre(c.oficina_rentas) : 'Ninguna (solo administradores)'} />
        <Dato
          titulo="Solo consultan"
          valor={c.oficinas_consulta.length ? c.oficinas_consulta.map(nombre).join(', ') : 'Ninguna'}
        />
        <Dato
          titulo="Oficinas que liquidan aranceles"
          valor={
            rubros
              .filter(([g]) => c.rubros[g]?.length)
              .map(([g, n]) => `${n}: ${oficinasDe(g)}`)
              .join('; ') || 'Solo Rentas'
          }
        />
        <Dato
          titulo="La oficina de Comercio"
          valor={DE_COMERCIO.map(([campo, etiqueta]) => `${etiqueta}: ${c[campo] ? 'sí' : 'no'}`).join('. ')}
        />
        <Dato titulo="Días para pagar una liquidación" valor={String(c.dias_vencimiento)} />
        <Dato titulo="Cuándo se redondea a los $ 100 (artículo 3)" valor={REDONDEO[c.redondeo]} />
        <Dato titulo="Bonificaciones de un baldío (artículo 7)" valor={BALDIO[c.orden_baldio]} />
        <Dato titulo="Tope de las bonificaciones (artículo 7)" valor={TOPE[c.aplica_tope ? 'si' : 'no']} />
      </dl>
      <p className="mt-4 text-sm text-suave">
        La ordenanza no fija cuántos días hay para pagar una liquidación: los tiene que confirmar Rentas.
      </p>
    </section>
  );
}

function Dato({ titulo, valor }: { titulo: string; valor: string }) {
  return (
    <div>
      <dt className="text-suave">{titulo}</dt>
      <dd>{valor}</dd>
    </div>
  );
}

function Opciones({
  nombre,
  titulo,
  opciones,
  elegida,
}: {
  nombre: string;
  titulo: string;
  opciones: Record<string, string>;
  elegida: string;
}) {
  return (
    <fieldset className="mt-5">
      <legend className="text-sm font-medium">{titulo}</legend>
      {Object.entries(opciones).map(([valor, texto]) => (
        <label key={valor} className="mt-2 flex items-start gap-2 text-sm">
          <input type="radio" name={nombre} value={valor} defaultChecked={valor === elegida} className="mt-1" />
          {texto}
        </label>
      ))}
    </fieldset>
  );
}
