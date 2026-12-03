import { nombreOficina, type OficinaApi } from '@/lib/expedientes';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { estadoPaso, PASOS, type AccesoGastoApi, type EstadoGastoApi, type FormaApi, type SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import {
  AnularPreventiva,
  DarFactibilidad,
  Dictaminar,
  EmitirPreventiva,
  Intervenir,
  RegistrarDecreto,
} from './Formularios';

const MARCA = {
  hecho: 'border-exito bg-green-50 text-exito',
  actual: 'border-amber-400 bg-amber-50 text-amber-900',
  pendiente: 'border-borde bg-white text-suave',
} as const;

/** Sección «Autorización del gasto» del pedido: los cinco pasos, lo hecho y el botón del paso que
 *  le toca a la oficina del usuario. */
export function Tramite({
  estado,
  acceso,
  oficinas,
  formas,
  saldos,
  numeros,
  hoy,
}: {
  estado: EstadoGastoApi;
  acceso: AccesoGastoApi;
  oficinas: OficinaApi[];
  formas: FormaApi[];
  saldos: SaldoApi[];
  numeros: { preventiva: number; intervencion: number };
  hoy: string;
}) {
  const of = (c: string) => nombreOficina(oficinas, c);
  const { preventiva: p, acciones } = estado;
  const ultimaIntervencion = estado.intervenciones.at(-1);
  const ultimoDictamen = estado.dictamenes.at(-1);
  const hayAccion = Object.values(acciones).some(Boolean);
  return (
    <section aria-labelledby="t-gasto" className="rounded-lg border border-borde bg-white p-4">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
        <h2 id="t-gasto" className="font-semibold">
          Autorización del gasto
        </h2>
        <p
          role="status"
          className={`self-start rounded px-2 py-0.5 text-xs font-medium ${estado.paso === 'autorizado' ? 'bg-green-50 text-exito' : 'bg-amber-50 text-amber-900'}`}
        >
          {estado.paso_etiqueta}
        </p>
      </div>

      <ol className="mt-4 grid gap-2 sm:grid-cols-5">
        {PASOS.map((paso, n) => {
          const e = estadoPaso(paso.paso, estado.paso);
          return (
            <li key={paso.paso} className={`rounded-md border px-3 py-2 text-sm ${MARCA[e]}`}>
              <span className="block font-medium">
                {n + 1}. {paso.titulo}
              </span>
              <span className="block text-xs">{of(String(acceso[paso.oficina]))}</span>
              <span className="sr-only">
                {e === 'hecho' ? 'Hecho' : e === 'actual' ? 'Falta este paso' : 'Pendiente'}
              </span>
            </li>
          );
        })}
      </ol>

      {hayAccion && (
        <div className="mt-4 flex flex-wrap gap-2">
          {acciones.preventiva && (
            <EmitirPreventiva estado={estado} formas={formas} saldos={saldos} numero={numeros.preventiva} />
          )}
          {acciones.factibilidad && <DarFactibilidad estado={estado} />}
          {acciones.intervencion && <Intervenir estado={estado} numero={numeros.intervencion} />}
          {acciones.dictamen && <Dictaminar estado={estado} />}
          {acciones.decreto && <RegistrarDecreto estado={estado} hoy={hoy} />}
          {acciones.anular && <AnularPreventiva estado={estado} />}
        </div>
      )}
      {!hayAccion && estado.paso !== 'autorizado' && (
        <p className="mt-4 text-sm text-suave">
          Este paso lo hace{' '}
          {of(String(acceso[PASOS.find((x) => x.paso === estado.paso)?.oficina ?? 'oficina_contaduria']))} cuando recibe
          el expediente.
        </p>
      )}

      {p && (
        <div className="mt-5 space-y-4 text-sm">
          <div>
            <h3 className="font-medium">
              Preventiva n.º {p.numero}/{p.anio} del {fechaCalendario(p.fecha)}
            </h3>
            <p className="text-suave">
              {p.forma_contratacion} · emitida por {p.creada_por}
              {p.factibilidad_en &&
                ` · factibilidad financiera de ${p.factibilidad_por} el ${fechaHora(p.factibilidad_en)}`}
            </p>
            <div className="mt-2 overflow-x-auto rounded-md border border-borde">
              <table className="w-full">
                <caption className="sr-only">Partidas de la preventiva con su saldo al emitirla</caption>
                <thead className="bg-fondo text-left">
                  <tr>
                    <th scope="col" className="px-3 py-2">
                      Partida
                    </th>
                    <th scope="col" className="px-3 py-2 text-right">
                      Saldo
                    </th>
                    <th scope="col" className="px-3 py-2 text-right">
                      Importe
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-borde">
                  {p.lineas.map((l) => (
                    <tr key={l.partida}>
                      <td className="px-3 py-2">
                        {l.partida_formateada} · {l.descripcion}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(l.saldo_previo)}</td>
                      <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(l.importe)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="bg-fondo font-medium">
                  <tr>
                    <th scope="row" colSpan={2} className="px-3 py-2 text-left">
                      Total
                    </th>
                    <td className="px-3 py-2 text-right whitespace-nowrap">{pesos(p.importe)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>

          {estado.intervenciones.length > 0 && (
            <div>
              <h3 className="font-medium">Auditoría Municipal</h3>
              <ul className="mt-1 space-y-2">
                {estado.intervenciones.map((i) => (
                  <li key={`${i.anio}-${i.numero}`}>
                    Intervención n.º {i.numero} del {fechaCalendario(i.fecha)}:{' '}
                    <span className={i.resultado === 'observada' ? 'font-medium text-error' : 'font-medium text-exito'}>
                      {i.resultado_etiqueta}
                    </span>
                    {i.observaciones && <span className="block whitespace-pre-line text-suave">{i.observaciones}</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {estado.dictamenes.length > 0 && (
            <div>
              <h3 className="font-medium">Asesoría Letrada</h3>
              <ul className="mt-1 space-y-2">
                {estado.dictamenes.map((d, n) => (
                  <li key={n}>
                    Dictamen del {fechaCalendario(d.fecha)}:{' '}
                    <span className={d.conforme ? 'font-medium text-exito' : 'font-medium text-error'}>
                      {d.conforme ? 'corresponde continuar' : 'no corresponde continuar'}
                    </span>
                    <span className="block whitespace-pre-line text-suave">{d.texto}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {estado.decreto && (
            <div>
              <h3 className="font-medium">
                Decreto n.º {estado.decreto.numero}/{estado.decreto.anio} del {fechaCalendario(estado.decreto.fecha)}
              </h3>
              <p className="text-suave">{estado.decreto.texto}</p>
            </div>
          )}
          {ultimaIntervencion?.resultado === 'observada' && (
            <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
              Auditoría observó el trámite: corregí lo indicado y volvé a darle pase a Auditoría para una nueva
              intervención.
            </p>
          )}
          {ultimoDictamen && !ultimoDictamen.conforme && estado.paso === 'dictamen' && (
            <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
              Asesoría Letrada entendió que no corresponde continuar. Se puede corregir y pedir un nuevo dictamen.
            </p>
          )}
        </div>
      )}

      {estado.anuladas.length > 0 && (
        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-suave">Preventivas anuladas ({estado.anuladas.length})</summary>
          <ul className="mt-2 space-y-1">
            {estado.anuladas.map((a) => (
              <li key={a.id}>
                n.º {a.numero}/{a.anio} por {pesos(a.importe)}: anulada por {a.anulada_por}. {a.motivo_anulacion}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
