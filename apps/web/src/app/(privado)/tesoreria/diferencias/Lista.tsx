'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import {
  type DiferenciaApi,
  type DiferenciasApi,
  type ItemDiferenciaApi,
  type OpcionesDiferenciaApi,
  type RevisionDiferenciaApi,
  nombrePeriodo,
  porPeriodo,
  restoDiferencia,
  sumar,
} from '@/lib/bancos';
import { fechaCalendario, fechaHora } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../presupuesto/Accion';
import {
  buscarParaDiferencias,
  cambiarDestinoDiferencias,
  conciliarDiferencias,
  deshacerRevision,
  pasarDiferenciasAlLibro,
} from '../acciones-fondos';

const OPCIONAL = <span className="font-normal text-suave">(opcional)</span>;

/** Los renglones del banco o los movimientos del libro de donde sale una diferencia. */
function Origen({ titulo, items }: { titulo: string; items: ItemDiferenciaApi[] }) {
  return (
    <div className="min-w-0">
      <p className="flex justify-between gap-2 font-medium">
        <span>
          {titulo} ({items.length})
        </span>
        <span className="whitespace-nowrap">{pesos(sumar(items.map((x) => x.importe)))}</span>
      </p>
      <ul className="mt-1 max-h-64 divide-y divide-borde overflow-y-auto">
        {items.map((x) => (
          <li key={x.id} className="flex justify-between gap-2 py-1">
            <span className="min-w-0 break-words">
              {fechaCalendario(x.fecha)} · {x.concepto}
              {x.comprobante ? ` · ${x.comprobante}` : ''}
            </span>
            <span className="whitespace-nowrap">{pesos(x.importe)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Fila({
  x,
  opera,
  marcada,
  alternar,
}: {
  x: DiferenciaApi;
  opera: boolean;
  marcada: boolean;
  alternar?: () => void;
}) {
  return (
    <li className={`p-3 ${marcada ? 'bg-marca-50' : ''}`}>
      <div className="flex items-start gap-3">
        {opera && alternar && (
          <input
            type="checkbox"
            checked={marcada}
            onChange={alternar}
            aria-label={`Marcar ${x.canal} del ${fechaCalendario(x.fecha)} por ${pesos(x.importe)}`}
            className="mt-1 size-4 print:hidden"
          />
        )}
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap justify-between gap-x-3">
            <span className="font-medium">
              {fechaCalendario(x.fecha)} · {x.canal}
            </span>
            <span className="font-semibold whitespace-nowrap">{pesos(x.importe)}</span>
          </p>
          <p className="text-xs text-suave">
            {x.clase_etiqueta} · {Number(x.importe) > 0 ? 'el libro tiene de más' : 'el banco tiene de más'}
            {x.automatico ? ' · conciliado automáticamente' : ''}
          </p>
          {x.nota && <p className="mt-1">Nota: {x.nota}</p>}
          <details className="mt-1">
            <summary className="cursor-pointer text-marca-700 underline">De dónde sale</summary>
            <div className="mt-2 grid gap-4 rounded-md border border-borde bg-white p-3 text-xs md:grid-cols-2">
              <Origen titulo="Banco" items={x.banco} />
              <Origen titulo="Libro" items={x.libro} />
              <p className="text-suave md:col-span-2">
                Conciliado por {x.conciliado_por} el {fechaHora(x.conciliado_en)}.{' '}
                <Link href={`/tesoreria/conciliaciones/${x.conciliacion_id}?estado=todos`} className="underline">
                  Ir a la conciliación
                </Link>
              </p>
            </div>
          </details>
        </div>
      </div>
    </li>
  );
}

export function ListaDiferencias({ datos }: { datos: DiferenciasApi }) {
  const [elegidas, setElegidas] = useState<string[]>([]);
  const marcadas = datos.pendientes.filter((x) => elegidas.includes(x.id));
  // Lo que ya se revisó o quedó fuera del filtro se desmarca (si después vuelve, vuelve sin marcar).
  if (marcadas.length !== elegidas.length) setElegidas(marcadas.map((x) => x.id));
  const ids = new Set(marcadas.map((x) => x.id));
  const total = sumar(marcadas.map((x) => x.importe));
  const alternar = (id: string) => setElegidas((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));
  const grupos = porPeriodo(datos.pendientes);
  return (
    <>
      {grupos.length === 0 && (
        <p className="rounded-md border border-borde bg-white p-4 text-sm text-suave">No hay diferencias para revisar.</p>
      )}
      {grupos.map(({ clave, items, total: suma }) => {
        const p = items[0];
        if (!p) return null;
        const todas = items.every((x) => ids.has(x.id));
        const nombre = `${p.cuenta}, ${nombrePeriodo(p.desde, p.hasta)}`;
        return (
          <section key={clave} aria-label={nombre} className="rounded-lg border border-borde bg-white text-sm">
            <header className="flex flex-wrap items-center justify-between gap-2 border-b border-borde bg-fondo px-3 py-2">
              <h3 className="font-semibold">
                {nombre}
                <span className="font-normal text-suave">
                  {' '}
                  · {items.length} {items.length === 1 ? 'diferencia' : 'diferencias'}
                  {p.periodo_cerrado ? ' · conciliación cerrada' : ''}
                </span>
              </h3>
              <span className="flex flex-wrap items-center gap-3">
                {datos.opera && (
                  <button
                    type="button"
                    className="underline print:hidden"
                    onClick={() =>
                      setElegidas((l) => [
                        ...l.filter((id) => !items.some((x) => x.id === id)),
                        ...(todas ? [] : items.map((x) => x.id)),
                      ])
                    }
                  >
                    {todas ? 'Desmarcar el período' : 'Marcar todo el período'}
                  </button>
                )}
                <span className="font-semibold whitespace-nowrap">{pesos(suma)}</span>
              </span>
            </header>
            <ul className="divide-y divide-borde">
              {items.map((x) => (
                <Fila key={x.id} x={x} opera={datos.opera} marcada={ids.has(x.id)} alternar={() => alternar(x.id)} />
              ))}
            </ul>
          </section>
        );
      })}
      {grupos.length > 1 && (
        <p className="flex justify-between px-3 text-sm font-semibold">
          <span>Total sin revisar</span>
          <span>{pesos(datos.total)}</span>
        </p>
      )}
      {marcadas.length > 0 && <Barra marcadas={marcadas} total={total} limpiar={() => setElegidas([])} />}
      {datos.revisadas.length > 0 && <Revisadas lista={datos.revisadas} />}
    </>
  );
}

function Barra({ marcadas, total, limpiar }: { marcadas: DiferenciaApi[]; total: string; limpiar: () => void }) {
  const ocultos = { diferencias: marcadas.map((x) => x.id).join(',') };
  const varias = new Set(marcadas.map((x) => x.cuenta_id)).size > 1;
  return (
    <div
      role="region"
      aria-label="Diferencias marcadas"
      className="sticky bottom-3 z-10 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-marca-600 bg-white p-3 text-sm shadow-lg print:hidden"
    >
      <p>
        {marcadas.length} {marcadas.length === 1 ? 'marcada' : 'marcadas'}: <strong>{pesos(total)}</strong>{' '}
        <button type="button" onClick={limpiar} className="ml-2 underline">
          Desmarcar
        </button>
      </p>
      {varias ? (
        <p className="text-amber-900">Marcá diferencias de una sola cuenta para seguir.</p>
      ) : (
        <div className="flex flex-wrap gap-2">
          {marcadas.every((x) => x.clase === 'comision' || x.puede_ser_comision) && (
            <Accion
              accion={cambiarDestinoDiferencias}
              ocultos={ocultos}
              texto="Cambiar destino"
              titulo="Cambiar destino"
              textoConfirmar="Guardar"
            >
              <Destino inicial={marcadas.every((x) => x.clase === 'comision') ? 'revisar' : 'comision'} />
            </Accion>
          )}
          <Accion
            accion={conciliarDiferencias}
            ocultos={ocultos}
            texto="Conciliar"
            titulo="Conciliar las diferencias marcadas"
            ancho="48rem"
          >
            <CamposConciliar marcadas={marcadas} total={total} />
          </Accion>
          <Accion
            accion={pasarDiferenciasAlLibro}
            ocultos={ocultos}
            texto="Pasar al libro"
            titulo="Pasar al libro"
            variante="principal"
            ancho="40rem"
          >
            <CamposLibro marcadas={marcadas} total={total} />
          </Accion>
        </div>
      )}
    </div>
  );
}

function Destino({ inicial }: { inicial: 'comision' | 'revisar' }) {
  return (
    <>
      <fieldset className="mt-3 space-y-2 text-sm">
        <legend className="font-medium">¿Qué es la diferencia?</legend>
        <label className="flex gap-2">
          <input type="radio" name="destino" value="comision" defaultChecked={inicial === 'comision'} />
          La comisión que descontó la empresa
        </label>
        <label className="flex gap-2">
          <input type="radio" name="destino" value="revisar" defaultChecked={inicial === 'revisar'} />
          Una diferencia para revisar
        </label>
      </fieldset>
      <Nota />
    </>
  );
}

function Nota() {
  return (
    <>
      <label htmlFor="df-nota" className="mt-3 block text-sm font-medium">
        Nota {OPCIONAL}
      </label>
      <input id="df-nota" name="nota" maxLength={200} className={CLASE_CAMPO} />
    </>
  );
}

/** Lo que el servidor ofrece para las marcadas. Se pide al abrir la ventana y al buscar. */
function useOpciones(marcadas: DiferenciaApi[], buscar: string) {
  const clave = marcadas.map((x) => x.id).join(',');
  const [r, setR] = useState<Awaited<ReturnType<typeof buscarParaDiferencias>> | null>(null);
  useEffect(() => {
    let vigente = true;
    const espera = setTimeout(
      () => {
        buscarParaDiferencias(clave.split(','), buscar)
          .catch(() => ({ ok: false as const, mensaje: 'No pudimos buscar en el banco y en el libro.' }))
          .then((x) => vigente && setR(x));
      },
      buscar ? 300 : 0,
    );
    return () => {
      vigente = false;
      clearTimeout(espera);
    };
  }, [clave, buscar]);
  return r;
}

function CamposConciliar({ marcadas, total }: { marcadas: DiferenciaApi[]; total: string }) {
  const cruzable = marcadas.some((x) => Number(x.importe) > 0) && marcadas.some((x) => Number(x.importe) < 0);
  const [modo, setModo] = useState<'sueltos' | 'cruzar'>(cruzable ? 'cruzar' : 'sueltos');
  const [buscar, setBuscar] = useState('');
  const [elegidos, setElegidos] = useState<OpcionesDiferenciaApi['candidatos']>([]);
  const r = useOpciones(marcadas, buscar);
  const candidatos = r?.ok ? r.datos.candidatos : [];
  // Lo elegido sigue a la vista aunque se busque otra cosa.
  const lista = [...elegidos, ...candidatos.filter((c) => !elegidos.some((e) => e.id === c.id))];
  const resto = modo === 'cruzar' ? total : restoDiferencia(total, elegidos);
  return (
    <div className="mt-3 space-y-3 text-sm">
      {cruzable && (
        <fieldset className="space-y-2">
          <legend className="font-medium">¿Con qué se concilian?</legend>
          <label className="flex gap-2">
            <input type="radio" name="modo" value="cruzar" checked={modo === 'cruzar'} onChange={() => setModo('cruzar')} />
            Entre sí: unas compensan a las otras
          </label>
          <label className="flex gap-2">
            <input type="radio" name="modo" value="sueltos" checked={modo === 'sueltos'} onChange={() => setModo('sueltos')} />
            Con algo suelto del banco o del libro
          </label>
        </fieldset>
      )}
      {modo === 'sueltos' && (
        <>
          <div>
            <label htmlFor="df-buscar" className="font-medium">
              Buscar por concepto o comprobante
            </label>
            <input
              id="df-buscar"
              type="search"
              value={buscar}
              onChange={(e) => setBuscar(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && e.preventDefault()}
              className={CLASE_CAMPO}
            />
            <p className="mt-1 text-xs text-suave">
              Lo que está sin conciliar en los períodos abiertos y puede explicar los {pesos(total)}. Primero lo más parecido.
            </p>
          </div>
          {r === null && <p role="status">Buscando…</p>}
          {r && !r.ok && (
            <p role="alert" className="text-error">
              {r.mensaje}
            </p>
          )}
          {r?.ok && lista.length === 0 && (
            <p>No hay nada suelto que la explique. Podés pasarla al libro o dejarla en la lista.</p>
          )}
          <ul className="max-h-72 divide-y divide-borde overflow-y-auto rounded-md border border-borde empty:hidden">
            {lista.map((c) => {
              const si = elegidos.some((e) => e.id === c.id);
              return (
                <li key={c.id}>
                  <label className="flex items-start gap-2 p-2">
                    <input
                      type="checkbox"
                      name={c.es_banco ? 'renglon_dif' : 'movimiento_dif'}
                      value={c.id}
                      checked={si}
                      onChange={() => setElegidos((l) => (si ? l.filter((e) => e.id !== c.id) : [...l, c]))}
                      className="mt-1"
                    />
                    <span className="min-w-0 flex-1 break-words">
                      <strong>{c.es_banco ? 'Banco' : 'Libro'}</strong> · {fechaCalendario(c.fecha)} · {c.concepto}
                      {c.comprobante ? ` · ${c.comprobante}` : ''}
                    </span>
                    <span className="whitespace-nowrap">{pesos(c.importe)}</span>
                  </label>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {(modo === 'cruzar' || elegidos.length > 0) && (
        <p role="status" className={Number(resto) === 0 ? 'text-exito' : 'text-amber-900'}>
          {Number(resto) === 0
            ? 'Queda explicada por completo.'
            : `Quedan ${pesos(resto)} sin explicar: siguen en la lista.`}
        </p>
      )}
      <Nota />
    </div>
  );
}

function CamposLibro({ marcadas, total }: { marcadas: DiferenciaApi[]; total: string }) {
  const [juntas, setJuntas] = useState(true);
  const r = useOpciones(marcadas, '');
  const ultima = marcadas.reduce((a, x) => (x.fecha > a ? x.fecha : a), '');
  const repetidos = marcadas.every((x) => x.clase === 'repetido');
  const cargadas = r?.ok && !repetidos ? r.datos.comisiones_cargadas : [];
  const que = (valor: string) => `${Number(valor) > 0 ? 'un egreso' : 'un ingreso'} de ${pesos(valor.replace('-', ''))}`;
  return (
    <div className="mt-3 space-y-3 text-sm">
      {marcadas.length > 1 && (
        <fieldset className="space-y-2">
          <legend className="font-medium">¿Cómo se agregan?</legend>
          <label className="flex gap-2">
            <input type="radio" name="juntas" value="si" checked={juntas} onChange={() => setJuntas(true)} />
            Todas juntas, en un solo movimiento
          </label>
          <label className="flex gap-2">
            <input type="radio" name="juntas" value="no" checked={!juntas} onChange={() => setJuntas(false)} />
            Por separado, un movimiento por cada una
          </label>
        </fieldset>
      )}
      {juntas ? (
        <>
          <p>
            {Number(total) === 0
              ? 'Lo marcado suma cero: no hay nada para agregar. Usá «Conciliar» y cruzalas entre sí.'
              : `Se agrega al libro ${que(total)}, ya conciliado.`}
          </p>
          <div>
            <label htmlFor="df-fecha" className="font-medium">
              Fecha del movimiento
            </label>
            <CampoFecha id="df-fecha" name="fecha" defaultValue={ultima} required className={CLASE_CAMPO} />
            <p className="mt-1 text-xs text-suave">Tiene que caer en una conciliación abierta de la cuenta.</p>
          </div>
        </>
      ) : (
        <p>Se agregan {marcadas.length} movimientos, ya conciliados, cada uno con la fecha de su diferencia.</p>
      )}
      <div>
        <label htmlFor="df-concepto" className="font-medium">
          Concepto {OPCIONAL}
        </label>
        <input id="df-concepto" name="concepto" maxLength={200} className={CLASE_CAMPO} />
        <p className="mt-1 text-xs text-suave">Si lo dejás vacío, dice de qué empresa y de qué fechas es.</p>
      </div>
      {r && !r.ok && (
        <p role="alert" className="text-error">
          {r.mensaje}
        </p>
      )}
      {r?.ok && r.datos.libro_anterior && (
        <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-amber-900">
          <p className="font-medium">El libro de esos meses viene del sistema anterior.</p>
          {repetidos ? (
            <p>
              Esto agrega la contrapartida del cobro cargado dos veces. Si ya la hicieron en ese sistema y está en el
              libro, no la agregues: conciliá la diferencia con ese movimiento. Si no, hacela también ahí, para que los
              dos libros sigan iguales.
            </p>
          ) : cargadas.length > 0 ? (
            <>
              <p>Ese sistema ya cargó estas comisiones. Si la diferencia está incluida ahí, no la agregues de nuevo:</p>
              <ul className="mt-1 max-h-40 list-disc overflow-y-auto pl-5">
                {cargadas.map((x) => (
                  <li key={x.id}>
                    {fechaCalendario(x.fecha)} · {x.concepto}: {pesos(x.importe)}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>En esos meses no encontramos comisiones cargadas por ese sistema.</p>
          )}
          <label className="mt-2 flex gap-2">
            <input type="checkbox" name="ya_revisado" value="si" required />
            {repetidos ? 'Ya revisé que la contrapartida no está en el libro' : 'Ya revisé que no está cargado en el libro'}
          </label>
        </div>
      )}
    </div>
  );
}

function Revisadas({ lista }: { lista: RevisionDiferenciaApi[] }) {
  return (
    <details className="rounded-lg border border-borde bg-white p-4 text-sm print:hidden">
      <summary className="cursor-pointer font-semibold">Ya revisadas ({lista.length})</summary>
      <ul className="mt-2 divide-y divide-borde">
        {lista.map((r) => (
          <li key={r.id} className="py-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <p className="font-medium">
                  {r.como_etiqueta}: {pesos(r.total)}
                  {Number(r.resto) !== 0 && ` (quedaron ${pesos(r.resto)})`}
                </p>
                <p className="text-xs text-suave">
                  {r.cuenta} · {r.revisado_por} el {fechaHora(r.revisado_en)}
                </p>
                {r.nota && <p>Nota: {r.nota}</p>}
              </div>
              {r.deshacible && (
                <Accion
                  accion={deshacerRevision}
                  ocultos={{ revision: r.id }}
                  texto="Deshacer"
                  accesible={`${r.como_etiqueta} ${pesos(r.total)}`}
                  titulo="Deshacer la revisión"
                  descripcion={
                    r.como === 'libro'
                      ? 'El movimiento agregado al libro se anula y las diferencias vuelven a la lista.'
                      : 'Las diferencias vuelven a la lista y lo que se usó para conciliarlas queda suelto.'
                  }
                />
              )}
            </div>
            <details className="mt-1">
              <summary className="cursor-pointer text-marca-700 underline">Ver el detalle</summary>
              {(r.banco.length > 0 || r.libro.length > 0) && (
                <div className="mt-2 grid gap-4 rounded-md border border-borde p-3 text-xs md:grid-cols-2">
                  {r.banco.length > 0 && <Origen titulo="Se concilió con el banco" items={r.banco} />}
                  {r.libro.length > 0 && (
                    <Origen titulo={r.como === 'libro' ? 'Se agregó al libro' : 'Se concilió con el libro'} items={r.libro} />
                  )}
                </div>
              )}
              <ul className="mt-2 divide-y divide-borde rounded-md border border-borde">
                {r.diferencias.map((x) => (
                  <Fila key={x.id} x={x} opera={false} marcada={false} />
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
    </details>
  );
}
