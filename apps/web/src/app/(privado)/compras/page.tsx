import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { ErrorApi, llamarApi } from '@/lib/api';
import {
  consultaTablero,
  espera,
  FILTROS_TABLERO,
  type FilaTableroApi,
  type FiltrosTablero,
  type RubroApi,
  type TableroApi,
} from '@/lib/compras';
import { nombreOficina } from '@/lib/expedientes';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { parametro, type Parametros } from '../expedientes/datos';
import { accesoCompras, oficinas } from './datos';

export const metadata: Metadata = { title: 'Compras' };

const TODAS = 'todas';
const CAMPO = 'mt-1 w-full rounded-md border border-borde bg-white px-3 py-2';

const traer = (ver: string, filtros: FiltrosTablero, pagina: number) =>
  llamarApi<TableroApi>(`/api/v1/compras/tablero${consultaTablero(ver === TODAS ? '' : ver, filtros, pagina)}`);

export default async function Compras({ searchParams }: { searchParams: Promise<Parametros> }) {
  const resultado = await accesoCompras();
  if (!resultado.ok || !resultado.acceso.participa) return null;
  const p = await searchParams;
  const filtros: FiltrosTablero = {};
  for (const f of FILTROS_TABLERO) filtros[f] = parametro(p, f, 100);
  const buscando = FILTROS_TABLERO.some((f) => filtros[f]);
  const pagina = Math.max(1, Math.trunc(Number(parametro(p, 'pagina', 6))) || 1);
  let ver = parametro(p, 'ver', 20);

  const [todas, rubros] = await Promise.all([
    oficinas(),
    llamarApi<RubroApi[]>('/api/v1/compras/rubros').catch(() => []),
  ]);
  const of = (c: string) => nombreOficina(todas, c);

  let t: TableroApi | null = null;
  let error = '';
  try {
    if (ver || buscando) {
      ver ||= TODAS;
      t = await traer(ver, filtros, pagina);
    } else {
      // Al entrar se muestra lo que espera a la oficina de la persona; si no hay nada, todo.
      ver = 'te_toca';
      t = await traer(ver, filtros, pagina);
      if (t.te_toca === 0) {
        ver = TODAS;
        t = await traer(ver, filtros, pagina);
      }
    }
  } catch (e) {
    error = e instanceof ErrorApi ? e.message : 'No pudimos cargar las compras.';
  }

  const cuenta = t?.grupos.reduce((s, g) => s + g.cantidad, 0) ?? 0;
  const bandejas = t
    ? [
        { ver: 'te_toca', etiqueta: 'En tu oficina', cantidad: t.te_toca },
        ...(t.dias_parado === null
          ? []
          : [{ ver: 'demorados', etiqueta: `Demoradas (${t.dias_parado} días o más)`, cantidad: t.demorados }]),
        ...t.grupos.map((g) => ({ ver: g.grupo as string, etiqueta: g.etiqueta, cantidad: g.cantidad })),
        { ver: TODAS, etiqueta: 'Todas', cantidad: cuenta },
      ]
    : [];
  const elegida = bandejas.find((b) => b.ver === ver);

  return (
    <div className="space-y-5">
      <form role="search" aria-label="Buscar compras" className="rounded-lg border border-borde bg-white p-4">
        <input type="hidden" name="ver" value={TODAS} />
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label htmlFor="f-q" className="block text-sm font-medium">
              Buscar
            </label>
            <input
              id="f-q"
              name="q"
              type="search"
              maxLength={100}
              defaultValue={filtros.q}
              placeholder="Número de pedido o expediente, asunto, artículo o proveedor"
              className={CAMPO}
            />
          </div>
          <button type="submit" className="rounded-md bg-marca-600 px-4 py-2 font-medium text-white">
            Buscar
          </button>
          {buscando && (
            <Link href="/compras" className="self-center text-sm text-marca-700 underline">
              Limpiar
            </Link>
          )}
        </div>
        <details className="mt-3" open={FILTROS_TABLERO.some((f) => f !== 'q' && filtros[f])}>
          <summary className="cursor-pointer text-sm text-marca-700">Más filtros</summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <label htmlFor="f-oficina" className="block text-sm font-medium">
                Oficina que pide
              </label>
              <select id="f-oficina" name="oficina" defaultValue={filtros.oficina} className={CAMPO}>
                <option value="">Todas</option>
                {todas.map((o) => (
                  <option key={o.codigo} value={o.codigo}>
                    {o.nombre}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="f-rubro" className="block text-sm font-medium">
                Rubro
              </label>
              <select id="f-rubro" name="rubro" defaultValue={filtros.rubro} className={CAMPO}>
                <option value="">Todos</option>
                {rubros.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.nombre}
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="f-desde" className="block text-sm font-medium">
                  Pedido desde
                </label>
                <CampoFecha id="f-desde" name="desde" defaultValue={filtros.desde} className={CAMPO} />
              </div>
              <div>
                <label htmlFor="f-hasta" className="block text-sm font-medium">
                  Hasta
                </label>
                <CampoFecha id="f-hasta" name="hasta" defaultValue={filtros.hasta} className={CAMPO} />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="f-id" className="block text-sm font-medium">
                  Importe desde
                </label>
                <input
                  id="f-id"
                  name="importe_desde"
                  inputMode="decimal"
                  placeholder="$"
                  defaultValue={filtros.importe_desde}
                  className={CAMPO}
                />
              </div>
              <div>
                <label htmlFor="f-ih" className="block text-sm font-medium">
                  Importe hasta
                </label>
                <input
                  id="f-ih"
                  name="importe_hasta"
                  inputMode="decimal"
                  placeholder="$"
                  defaultValue={filtros.importe_hasta}
                  className={CAMPO}
                />
              </div>
            </div>
            <p className="self-end text-xs text-suave sm:col-span-2 lg:col-span-2">
              El importe es lo adjudicado o, si todavía no se adjudicó, el valor estimado.
            </p>
          </div>
        </details>
      </form>

      {error && (
        <p role="alert" className="rounded-md border border-borde bg-white p-4 text-error">
          {error}
        </p>
      )}

      {t && (
        <>
          <nav aria-label="Compras por etapa" className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {bandejas.map((b) => (
              <Link
                key={b.ver}
                href={`/compras${consultaTablero(b.ver, filtros)}`}
                aria-current={b.ver === ver ? 'page' : undefined}
                className={`rounded-lg border p-3 ${
                  b.ver === ver ? 'border-marca-600 bg-marca-50' : 'border-borde bg-white hover:bg-fondo'
                }`}
              >
                <span
                  className={`block text-2xl font-semibold ${
                    b.cantidad === 0 ? 'text-suave' : b.ver === 'demorados' ? 'text-error' : ''
                  }`}
                >
                  {b.cantidad}
                </span>
                <span className="block text-sm">{b.etiqueta}</span>
              </Link>
            ))}
          </nav>

          <section aria-labelledby="t-lista">
            <h2 id="t-lista" className="mb-2 font-semibold">
              {elegida?.etiqueta ?? 'Compras'} <span className="font-normal text-suave">({t.total})</span>
            </h2>
            {t.filas.length === 0 ? (
              <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">
                {buscando ? 'Ninguna compra coincide con la búsqueda.' : 'No hay compras en este grupo.'}
              </p>
            ) : (
              <ul className="divide-y divide-borde rounded-lg border border-borde bg-white">
                {t.filas.map((f) => (
                  <Fila key={f.id} f={f} of={of} />
                ))}
              </ul>
            )}
            {t.paginas > 1 && (
              <nav aria-label="Páginas" className="mt-3 flex items-center justify-between text-sm">
                {t.pagina > 1 ? (
                  <Link
                    href={`/compras${consultaTablero(ver, filtros, t.pagina - 1)}`}
                    className="text-marca-700 underline"
                  >
                    Anterior
                  </Link>
                ) : (
                  <span />
                )}
                <span className="text-suave">
                  Página {t.pagina} de {t.paginas}
                </span>
                {t.pagina < t.paginas ? (
                  <Link
                    href={`/compras${consultaTablero(ver, filtros, t.pagina + 1)}`}
                    className="text-marca-700 underline"
                  >
                    Siguiente
                  </Link>
                ) : (
                  <span />
                )}
              </nav>
            )}
          </section>
        </>
      )}

      <p className="text-sm text-suave">
        Para armar un pedido nuevo, abrí el expediente en{' '}
        <Link href="/expedientes" className="text-marca-700 underline">
          Expedientes
        </Link>{' '}
        y tocá «Armar pedido». Acá ves las compras de los expedientes que pasaron por tu oficina.
      </p>
    </div>
  );
}

function Fila({ f, of }: { f: FilaTableroApi; of: (codigo: string) => string }) {
  const importe = f.adjudicado ?? f.valor_estimado;
  const terminada = f.grupo === 'terminada';
  return (
    <li>
      <Link
        href={`/compras/pedidos/${f.id}`}
        className="flex flex-col gap-2 px-4 py-3 hover:bg-fondo sm:flex-row sm:justify-between"
      >
        <span className="min-w-0">
          <span className="block font-medium">
            Pedido n.º {f.numero}/{f.anio} · Expediente {f.expediente}
          </span>
          <span className="block text-sm">{f.asunto}</span>
          <span className="block text-sm text-suave">
            Pide {of(f.oficina_solicitante)}
            {f.rubro && ` · ${f.rubro}`} · {fechaCalendario(f.fecha)}
            {f.fecha_necesaria && !terminada && ` · se necesita para el ${fechaCalendario(f.fecha_necesaria)}`}
          </span>
          {!terminada && (
            <span className="mt-1 block text-sm">
              {f.paso}
              {f.paso_oficina && <span className="text-suave"> · {of(f.paso_oficina)}</span>}
            </span>
          )}
        </span>
        <span className="shrink-0 sm:max-w-60 sm:text-right">
          <span className="inline-block rounded bg-marca-50 px-2 py-0.5 text-xs font-medium text-marca-700">
            {f.grupo_etiqueta}
          </span>
          {importe && (
            <span className="block font-medium">
              {pesos(importe)}
              <span className="text-xs font-normal text-suave">{f.adjudicado ? ' adjudicado' : ' estimado'}</span>
            </span>
          )}
          {Number(f.pagado) > 0 && <span className="block text-sm text-exito">{pesos(f.pagado)} pagado</span>}
          {!terminada && (
            <span className={`block text-xs ${f.demorado ? 'font-medium text-error' : 'text-suave'}`}>
              {f.en_pase_a ? `En pase a ${of(f.en_pase_a)}` : `En ${of(f.expediente_en)}`}, {espera(f.dias)}
            </span>
          )}
        </span>
      </Link>
    </li>
  );
}
