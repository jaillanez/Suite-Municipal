import type { Metadata } from 'next';
import Link from 'next/link';

import { CLASE_CAMPO } from '@/components/Modal';
import { type CuentaBancoApi, primeroDelMes } from '@/lib/bancos';
import {
  type PendientesApi,
  type PendientesColectoresApi,
  type PendientesPartesApi,
  type PendientesTarjetasApi,
  periodo,
} from '@/lib/diario';
import { fechaCalendario } from '@/lib/fechas';

import { Error, FiltroPeriodo, SinAcceso } from '../Filtros';
import { accesoDiario, leer } from '../datos-diario';
import { pasarAlDiario, pasarColectoresAlDiario, pasarPartesAlDiario, pasarTarjetasAlDiario } from '../acciones-diario';
import { PasarAlDiario } from './PasarAlDiario';

export const metadata: Metadata = { title: 'Asientos de Tesorería' };

export default async function DesdeTesoreria({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | undefined>>;
}) {
  const acceso = await accesoDiario();
  if (!acceso.ok || !acceso.datos.ve) return <SinAcceso acceso={acceso} />;
  const q = await searchParams;
  const hoy = acceso.datos.hoy;
  const { desde, hasta } = periodo(hoy, q.desde ?? primeroDelMes(hoy), q.hasta);
  const cuentas = await leer<CuentaBancoApi[]>('/api/v1/bancos/cuentas', 'No pudimos cargar las cuentas bancarias.');
  const elegida = q.cuenta ?? '';
  const t = await leer<PendientesTarjetasApi>(
    `/api/v1/contabilidad/tesoreria/tarjetas?desde=${desde}&hasta=${hasta}`,
    'No pudimos armar los asientos de los cobros con tarjeta.',
  );
  const col = await leer<PendientesColectoresApi>(
    `/api/v1/contabilidad/tesoreria/colectores?desde=${desde}&hasta=${hasta}`,
    'No pudimos armar los asientos de las rendiciones de colectores.',
  );
  const pt = await leer<PendientesPartesApi>(
    `/api/v1/contabilidad/tesoreria/partes?desde=${desde}&hasta=${hasta}`,
    'No pudimos armar los asientos de los partes de transferencias y QR.',
  );
  const p = elegida
    ? await leer<PendientesApi>(
        `/api/v1/contabilidad/tesoreria/pendientes?cuenta_id=${encodeURIComponent(elegida)}&desde=${desde}&hasta=${hasta}`,
        'No pudimos armar los asientos propuestos.',
      )
    : null;
  return (
    <section aria-labelledby="t-tes" className="space-y-4">
      <div>
        <h2 id="t-tes" className="text-lg font-semibold">
          Asientos de Tesorería
        </h2>
        <p className="text-sm text-suave">
          Los asientos que propone el libro banco de cada cuenta (cobros, pagos a proveedores con sus retenciones,
          débitos y créditos del banco, transferencias entre cuentas), armados con los vínculos contables de{' '}
          <Link href="/tesoreria/configuracion" className="underline">
            Tesorería → Configuración
          </Link>
          . Contaduría los revisa y los pasa al libro diario con la fecha del movimiento.
        </p>
      </div>
      {!cuentas.ok ? (
        <Error mensaje={cuentas.mensaje} />
      ) : (
        <FiltroPeriodo desde={desde} hasta={hasta}>
          <div className="min-w-64 flex-1">
            <label htmlFor="f-cuenta" className="block text-sm font-medium">
              Cuenta bancaria
            </label>
            <select id="f-cuenta" name="cuenta" defaultValue={elegida} required className={CLASE_CAMPO}>
              <option value="">Elegí la cuenta…</option>
              {cuentas.datos.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.banco} n.º {c.numero}
                  {c.activa ? '' : ' (dada de baja)'}
                </option>
              ))}
            </select>
          </div>
        </FiltroPeriodo>
      )}
      {p === null ? (
        <p className="text-sm text-suave">Elegí una cuenta bancaria y el período.</p>
      ) : !p.ok ? (
        <Error mensaje={p.mensaje} />
      ) : (
        <>
          {p.datos.movimiento_anulado.length > 0 && (
            <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
              Tesorería anuló movimientos que ya estaban en el diario. Anulá estos asientos en el{' '}
              <Link href="/contabilidad/diario" className="underline">
                libro diario
              </Link>
              : n.º {p.datos.movimiento_anulado.map((x) => x.numero).join(', ')}.
            </div>
          )}
          {p.datos.faltan.length > 0 && (
            <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
              Falta vincular la cuenta contable de: {p.datos.faltan.join(', ')}. Esos asientos no se pueden pasar hasta
              vincularlos en{' '}
              <Link href="/tesoreria/configuracion" className="underline">
                Tesorería → Configuración
              </Link>
              .
            </div>
          )}
          <p className="text-sm">
            <strong>{p.datos.cuenta}</strong>, del {fechaCalendario(desde)} al {fechaCalendario(hasta)}:{' '}
            {p.datos.propuestos.length} movimientos,{' '}
            {p.datos.propuestos.filter((x) => x.en_diario).length} ya en el diario.
          </p>
          <PasarAlDiario
            items={p.datos.propuestos.map((x) => ({
              ...x,
              id: x.movimiento_id,
              detalle: `${x.tipo}${x.conciliado ? ' · conciliado con el banco' : ' · todavía no está en el banco'}`,
            }))}
            ocultos={{ cuenta_id: elegida, desde, hasta }}
            campo="movimiento"
            accion={pasarAlDiario}
            vacio="No hay movimientos en este período."
            registra={acceso.datos.registra}
          />
          {p.datos.sin_asiento.length > 0 && (
            <p className="text-xs text-suave">
              Sin asiento acá (sale con la cuenta del municipio que mandó la transferencia o con el parte de Tesorería en que se confirmó): {p.datos.sin_asiento.join('; ')}.
            </p>
          )}
        </>
      )}
      <section aria-labelledby="t-parte" className="space-y-3 border-t border-borde pt-4">
        <div>
          <h3 id="t-parte" className="font-semibold">
            Partes de transferencias y QR del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
          </h3>
          <p className="text-sm text-suave">
            Lo cobrado por transferencia o QR según el parte de Tesorería (en{' '}
            <Link href="/tesoreria/parte" className="underline">
              Tesorería → Parte diario
            </Link>
            ): Debe el banco por los créditos confirmados (y la comisión si el banco acreditó el neto), Haber cada ramo.
            Se pasa cuando lo confirmado suma lo del parte.
          </p>
        </div>
        {!pt.ok ? (
          <Error mensaje={pt.mensaje} />
        ) : (
          <>
            {pt.datos.parte_anulado.length > 0 && (
              <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
                Tesorería anuló partes que ya estaban en el diario. Anulá estos asientos en el{' '}
                <Link href="/contabilidad/diario" className="underline">
                  libro diario
                </Link>
                : n.º {pt.datos.parte_anulado.map((x) => x.numero).join(', ')}.
              </div>
            )}
            {pt.datos.faltan.length > 0 && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Falta vincular la cuenta contable de: {pt.datos.faltan.join(', ')}. Se vinculan en{' '}
                <Link href="/tesoreria/configuracion" className="underline">
                  Tesorería → Configuración
                </Link>
                .
              </div>
            )}
            <PasarAlDiario
              items={pt.datos.propuestos.map((x) => ({
                ...x,
                id: x.parte_id,
                detalle: x.aviso || 'Cierra con el banco',
                balanceado: true,
              }))}
              ocultos={{ desde, hasta }}
              campo="parte"
              accion={pasarPartesAlDiario}
              vacio="No hay partes de transferencias o QR en este período."
              registra={acceso.datos.registra}
            />
          </>
        )}
      </section>
      <section aria-labelledby="t-tarj" className="space-y-3 border-t border-borde pt-4">
        <div>
          <h3 id="t-tarj" className="font-semibold">
            Cobros con tarjeta del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
          </h3>
          <p className="text-sm text-suave">
            Lo cobrado con tarjeta cada día (lo carga Tesorería desde el parte, en{' '}
            <Link href="/tesoreria/tarjetas" className="underline">
              Tesorería → Tarjetas
            </Link>
            ): Debe la cuenta puente de la tarjeta, Haber el recurso del ramo. La acreditación de la procesadora sale
            arriba, con el movimiento de la cuenta bancaria.
          </p>
        </div>
        {!t.ok ? (
          <Error mensaje={t.mensaje} />
        ) : (
          <>
            {t.datos.cobro_anulado.length > 0 && (
              <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
                Tesorería anuló cobros con tarjeta que ya estaban en el diario. Anulá estos asientos en el{' '}
                <Link href="/contabilidad/diario" className="underline">
                  libro diario
                </Link>
                : n.º {t.datos.cobro_anulado.map((x) => x.numero).join(', ')}.
              </div>
            )}
            {t.datos.faltan.length > 0 && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Falta vincular la cuenta contable de: {t.datos.faltan.join(', ')}. Se vinculan en{' '}
                <Link href="/tesoreria/configuracion" className="underline">
                  Tesorería → Configuración
                </Link>
                .
              </div>
            )}
            <PasarAlDiario
              items={t.datos.propuestos.map((x) => ({
                ...x,
                id: x.cobro_id,
                detalle: 'Cobro con tarjeta',
                balanceado: true,
              }))}
              ocultos={{ desde, hasta }}
              campo="cobro"
              accion={pasarTarjetasAlDiario}
              vacio="No hay cobros con tarjeta en este período."
              registra={acceso.datos.registra}
            />
          </>
        )}
      </section>
      <section aria-labelledby="t-col" className="space-y-3 border-t border-borde pt-4">
        <div>
          <h3 id="t-col" className="font-semibold">
            Rendiciones de colectores del {fechaCalendario(desde)} al {fechaCalendario(hasta)}
          </h3>
          <p className="text-sm text-suave">
            Lo que entregaron los colectores en efectivo o con tarjeta (lo carga Tesorería en{' '}
            <Link href="/tesoreria/colectores" className="underline">
              Tesorería → Colectores
            </Link>
            ): Debe el efectivo o la cuenta puente, Haber el recurso del ramo, por todo lo cobrado. Las depositadas en el
            banco salen arriba, con el movimiento de la cuenta.
          </p>
        </div>
        {!col.ok ? (
          <Error mensaje={col.mensaje} />
        ) : (
          <>
            {col.datos.rendicion_anulada.length > 0 && (
              <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900">
                Tesorería anuló rendiciones que ya estaban en el diario. Anulá estos asientos en el{' '}
                <Link href="/contabilidad/diario" className="underline">
                  libro diario
                </Link>
                : n.º {col.datos.rendicion_anulada.map((x) => x.numero).join(', ')}.
              </div>
            )}
            {col.datos.faltan.length > 0 && (
              <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                Falta vincular la cuenta contable de: {col.datos.faltan.join(', ')}. Se vinculan en{' '}
                <Link href="/tesoreria/configuracion" className="underline">
                  Tesorería → Configuración
                </Link>
                .
              </div>
            )}
            <PasarAlDiario
              items={col.datos.propuestos.map((x) => ({
                ...x,
                id: x.rendicion_id,
                detalle: 'Rendición de colector',
                balanceado: true,
              }))}
              ocultos={{ desde, hasta }}
              campo="rendicion"
              accion={pasarColectoresAlDiario}
              vacio="No hay rendiciones en efectivo o con tarjeta en este período."
              registra={acceso.datos.registra}
            />
          </>
        )}
      </section>
    </section>
  );
}
