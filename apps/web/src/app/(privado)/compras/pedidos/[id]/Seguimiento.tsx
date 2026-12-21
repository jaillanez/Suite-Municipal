import { espera, type SeguimientoApi } from '@/lib/compras';
import { nombreOficina, type OficinaApi } from '@/lib/expedientes';
import { pesos } from '@/lib/presupuesto';

import { BarraCircuito } from '../../../expedientes/[id]/Circuito';

function Importe({ nombre, valor, nota }: { nombre: string; valor: string | null; nota?: string }) {
  return (
    <div>
      <dt className="text-suave">{nombre}</dt>
      <dd className={valor === null ? 'text-suave' : 'font-medium'}>{valor === null ? 'Todavía no' : pesos(valor)}</dd>
      {nota && <dd className="text-xs text-suave">{nota}</dd>}
    </div>
  );
}

const cargado = (v: string) => (Number(v) > 0 ? v : null);

/** La compra de punta a punta: etapas, qué falta y quién lo hace, importes y presupuesto. */
export function Seguimiento({ datos, oficinas }: { datos: SeguimientoApi; oficinas: OficinaApi[] }) {
  const { fila, partida, necesidad } = datos;
  const of = (c: string) => nombreOficina(oficinas, c);
  const terminada = fila.grupo === 'terminada';
  const archivada = terminada && datos.etapas.some((e) => e.estado !== 'hecha');
  return (
    <div className="space-y-4">
      <BarraCircuito etapas={datos.etapas} />
      <div className="grid gap-4 lg:grid-cols-3">
        <section aria-labelledby="t-falta" className="rounded-lg border border-borde bg-white p-4">
          <h2 id="t-falta" className="font-semibold">
            {terminada ? 'Terminada' : 'Qué falta'}
          </h2>
          <p className="mt-2 text-sm">
            {archivada ? 'El expediente está archivado: la compra no siguió hasta el pago.' : fila.paso}
          </p>
          {!terminada && (
            <>
              {fila.paso_oficina && (
                <p className="mt-1 text-sm">
                  Lo hace <strong>{of(fila.paso_oficina)}</strong>.
                </p>
              )}
              <p className={`mt-2 text-sm ${fila.demorado ? 'font-medium text-error' : 'text-suave'}`}>
                {fila.en_pase_a
                  ? `Va en pase a ${of(fila.en_pase_a)}, sin recibir: `
                  : `El expediente está en ${of(fila.expediente_en)}: `}
                {espera(fila.dias)}
                {fila.demorado && ' (demorado)'}.
              </p>
            </>
          )}
        </section>
        <section aria-labelledby="t-importes" className="rounded-lg border border-borde bg-white p-4 lg:col-span-2">
          <h2 id="t-importes" className="font-semibold">
            Importes
          </h2>
          <dl className="mt-2 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
            <Importe nombre="Estimado" valor={fila.valor_estimado} />
            <Importe nombre="Adjudicado" valor={fila.adjudicado} nota={fila.proveedores.join(', ')} />
            <Importe nombre="Imputado (preventiva)" valor={datos.preventiva} />
            <Importe nombre="Facturado" valor={cargado(datos.facturado)} />
            <Importe nombre="Orden de pago" valor={datos.ordenado} />
            <Importe
              nombre="Pagado"
              valor={cargado(fila.pagado)}
              nota={Number(datos.retenido) > 0 ? `Incluye ${pesos(datos.retenido)} de retenciones` : undefined}
            />
          </dl>
        </section>
      </div>
      {(partida || necesidad) && (
        <section aria-labelledby="t-presupuesto" className="rounded-lg border border-borde bg-white p-4">
          <h2 id="t-presupuesto" className="font-semibold">
            En el presupuesto
          </h2>
          <dl className="mt-2 grid gap-3 text-sm sm:grid-cols-2">
            {necesidad && (
              <div>
                <dt className="text-suave">Necesidad aprobada {necesidad.anio}</dt>
                <dd>
                  {necesidad.descripcion} ({pesos(necesidad.costo_total)})
                </dd>
              </div>
            )}
            {partida && (
              <div>
                <dt className="text-suave">Partida sugerida</dt>
                <dd>
                  {partida.codigo_formateado} {partida.descripcion}
                </dd>
                <dd className="text-suave">
                  {partida.saldo === null
                    ? 'Sin crédito cargado este año.'
                    : `Saldo hoy: ${pesos(partida.saldo)} de ${pesos(partida.credito_vigente)}.`}
                </dd>
              </div>
            )}
          </dl>
        </section>
      )}
    </div>
  );
}
