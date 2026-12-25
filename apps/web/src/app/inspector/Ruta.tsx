'use client';

import { Check, ChevronRight, IdCard, RefreshCw, Search } from 'lucide-react';
import { useState } from 'react';

import { Dictado } from '@/components/Dictado';
import { CLASE_CAMPO } from '@/lib/clases';
import { ETIQUETA_PRECISION, type ParadaApi } from '@/lib/comercio';
import { fechaCalendario, fechaHora } from '@/lib/fechas';

import { enviar } from './red';
import type { Jornada, Situacion } from './useJornada';

export interface Marcado {
  resultado: string;
  conforme: boolean | null;
  observaciones: string;
}

const RAPIDOS = [
  ['no_estaba', 'No estaba'],
  ['cerrado', 'Cerrado'],
  ['no_corresponde', 'No corresponde'],
  ['no_ubicada', 'No se ubicó'],
] as const;

const BOTON = 'min-h-12 w-full rounded-md border border-borde bg-white px-3 font-medium disabled:opacity-60';
const BOTON_FUERTE = 'min-h-12 w-full rounded-md bg-marca-600 px-3 font-medium text-white disabled:opacity-60';

export function Ruta({
  jornada,
  situacion,
  ocupada,
  lista,
  ir,
  marcar,
  sincronizar,
  salir,
}: {
  jornada: Jornada;
  situacion: Situacion;
  ocupada: boolean;
  /** La página quedó guardada para abrirla sin señal. */
  lista: boolean;
  ir: (vista: string) => void;
  marcar: (parada: ParadaApi, m: Marcado) => Promise<void>;
  sincronizar: (todo?: boolean) => Promise<void>;
  salir: (form: HTMLFormElement) => Promise<void>;
}) {
  const { ruta, pendientes, ajenas, paquete } = jornada;
  const [abierta, setAbierta] = useState('');
  const [error, setError] = useState('');
  const [iniciando, setIniciando] = useState(false);
  const paradas = ruta?.paradas ?? [];
  const enCurso = ruta?.fila.estado === 'en_curso';
  const sinMandar = new Set(pendientes.map((e) => (e.tipo === 'marca' ? e.parada : '')));
  const conSenal = situacion === 'conectado';

  async function iniciar() {
    setIniciando(true);
    setError('');
    try {
      await enviar('POST', 'ruta/iniciar', undefined);
      await sincronizar();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo iniciar.');
    }
    setIniciando(false);
  }

  return (
    <>
      <div className="flex items-center justify-between gap-3 text-sm">
        <p className={conSenal ? 'text-suave' : 'font-medium text-amber-800'}>
          {situacion === 'sin-senal' ? 'Sin señal. Podés seguir trabajando.' : ''}
          {conSenal && paquete ? `Datos del ${fechaHora(paquete.bajadoEn)}${lista ? '. Funciona sin señal.' : ''}` : ''}
        </p>
        <button
          type="button"
          onClick={() => void sincronizar(true)}
          disabled={ocupada}
          className="inline-flex shrink-0 items-center gap-2 rounded-md border border-borde bg-white px-3 py-2 disabled:opacity-60"
        >
          <RefreshCw aria-hidden className={`size-4 ${ocupada ? 'animate-spin' : ''}`} />
          Actualizar
        </button>
      </div>

      {pendientes.length > 0 && (
        <section aria-labelledby="t-falta" className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">
          <div className="flex items-center justify-between gap-3">
            <h2 id="t-falta" className="font-semibold">
              {pendientes.length === 1 ? 'Falta mandar 1' : `Faltan mandar ${pendientes.length}`}
            </h2>
            <button
              type="button"
              onClick={() => void sincronizar(true)}
              disabled={ocupada}
              className="rounded-md border border-amber-400 bg-white px-3 py-2 font-medium disabled:opacity-60"
            >
              Reintentar
            </button>
          </div>
          <ul className="mt-2 space-y-1">
            {pendientes.map((e) => (
              <li key={e.clave}>
                {e.tipo === 'visita' ? (e.recibida ? 'Fotos de la visita' : 'Visita') : 'Resultado'}: {e.nombre}
                {e.error && <span className="block text-error">{e.error}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {ajenas > 0 && (
        <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm">
          En este celular hay {ajenas === 1 ? 'una visita o resultado' : `${ajenas} visitas o resultados`} de otro inspector sin
          mandar. Se mandan cuando esa persona ingrese acá.
        </p>
      )}

      {ruta && ruta.fila.estado === 'planificada' && (
        <section className="rounded-lg border border-borde bg-white p-4">
          <p>Para cargar resultados, iniciá la jornada. Después podés trabajar sin señal.</p>
          <button type="button" onClick={() => void iniciar()} disabled={iniciando || !conSenal} className={`mt-3 ${BOTON_FUERTE}`}>
            {iniciando ? 'Iniciando…' : 'Iniciar jornada'}
          </button>
          {!conSenal && <p className="mt-2 text-sm text-suave">Necesitás conexión para iniciar.</p>}
          {error && (
            <p role="alert" className="mt-2 text-sm text-error">
              {error}
            </p>
          )}
        </section>
      )}

      {!ruta ? (
        <p className="rounded-lg border border-dashed border-borde p-6 text-center">
          No tenés una ruta para hoy.
          <span className="mt-1 block text-sm text-suave">Cuando Comercio te asigne una, aparece acá.</span>
        </p>
      ) : (
        <section aria-labelledby="t-ruta">
          <h2 id="t-ruta" className="font-semibold">
            {ruta.fila.nombre || 'Ruta'} del {fechaCalendario(ruta.fila.fecha)}
          </h2>
          <p className="text-sm text-suave">
            {paradas.filter((p) => p.resultado).length} de {paradas.length} marcadas
          </p>
          <ol className="mt-3 space-y-2">
            {paradas.map((p, i) => (
              <li key={p.id} className="rounded-lg border border-borde bg-white">
                <button
                  type="button"
                  disabled={!enCurso}
                  aria-expanded={abierta === p.id}
                  onClick={() => setAbierta(abierta === p.id ? '' : p.id)}
                  className="flex w-full items-start gap-3 p-3 text-left"
                >
                  <span
                    aria-hidden
                    className={`flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                      p.resultado ? 'bg-exito text-white' : 'bg-marca-100 text-marca-900'
                    }`}
                  >
                    {p.resultado ? <Check className="size-4" /> : i + 1}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{p.nombre}</span>
                    <span className="block text-sm text-suave">{p.domicilio || 'Sin domicilio'}</span>
                    {p.motivo && (
                      <span className="mt-1 block text-sm">
                        {p.es_reclamo ? 'Reclamo: ' : ''}
                        {p.motivo}
                      </span>
                    )}
                    <span className="mt-1 block text-sm">
                      {p.resultado ? (
                        <span className="font-medium text-exito">
                          {p.resultado_etiqueta}
                          {p.conforme === true && ', conforme'}
                          {p.conforme === false && ', con observaciones'}
                        </span>
                      ) : (
                        <span className="text-suave">{ETIQUETA_PRECISION[p.precision] ?? ''}</span>
                      )}
                      {sinMandar.has(p.id) && <span className="text-amber-800"> · Sin mandar</span>}
                    </span>
                  </span>
                  {enCurso && (
                    <ChevronRight
                      aria-hidden
                      className={`mt-1 size-5 shrink-0 text-suave ${abierta === p.id ? 'rotate-90' : ''}`}
                    />
                  )}
                </button>
                {abierta === p.id && enCurso && (
                  <Acciones
                    parada={p}
                    relevar={() => ir(`visita/parada/${p.id}`)}
                    marcar={async (m) => {
                      try {
                        await marcar(p, m);
                        setAbierta('');
                      } catch {
                        setError('No se pudo guardar en el celular. Revisá que tenga espacio libre.');
                      }
                    }}
                  />
                )}
              </li>
            ))}
          </ol>
          {error && ruta.fila.estado !== 'planificada' && (
            <p role="alert" className="mt-2 text-sm text-error">
              {error}
            </p>
          )}
        </section>
      )}

      <nav aria-label="Otras tareas" className="grid gap-2">
        <button type="button" onClick={() => ir('buscar')} className={`${BOTON} inline-flex items-center justify-center gap-2`}>
          <Search aria-hidden className="size-5" /> Buscar comercio
        </button>
        <button
          type="button"
          onClick={() => ir('credencial')}
          className={`${BOTON} inline-flex items-center justify-center gap-2`}
        >
          <IdCard aria-hidden className="size-5" /> Mi credencial
        </button>
        <Salir quedan={pendientes.length} salir={salir} />
      </nav>
    </>
  );
}

function Acciones({
  parada,
  relevar,
  marcar,
}: {
  parada: ParadaApi;
  relevar: () => void;
  marcar: (m: Marcado) => Promise<void>;
}) {
  const [observando, setObservando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const campo = `obs-${parada.id}`;

  async function guardar(m: Marcado) {
    setGuardando(true);
    await marcar(m);
    setGuardando(false);
  }

  return (
    <div className="space-y-2 border-t border-borde p-3">
      <button type="button" onClick={relevar} className={BOTON_FUERTE}>
        {parada.relevamiento_id ? 'Hacer otra visita' : 'Relevar'}
      </button>
      {parada.habilitacion_id && !observando && (
        <div className="grid grid-cols-2 gap-2">
          <button
            type="button"
            disabled={guardando}
            onClick={() => void guardar({ resultado: 'visitada', conforme: true, observaciones: '' })}
            className={BOTON}
          >
            Inspección conforme
          </button>
          <button type="button" disabled={guardando} onClick={() => setObservando(true)} className={BOTON}>
            Con observaciones
          </button>
        </div>
      )}
      {observando && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const texto = String(new FormData(e.currentTarget).get('observaciones') ?? '').trim();
            if (texto) void guardar({ resultado: 'visitada', conforme: false, observaciones: texto });
          }}
          className="rounded-md border border-borde p-3"
        >
          <label htmlFor={campo} className="text-sm font-medium">
            Qué tiene que corregir
          </label>
          <textarea
            id={campo}
            name="observaciones"
            rows={3}
            required
            maxLength={4000}
            defaultValue={parada.conforme === false ? parada.observaciones : ''}
            className={CLASE_CAMPO}
          />
          <Dictado campo={campo} etiqueta="las observaciones" />
          <div className="mt-2 grid grid-cols-2 gap-2">
            <button type="button" onClick={() => setObservando(false)} className={BOTON}>
              Cancelar
            </button>
            <button type="submit" disabled={guardando} className={BOTON_FUERTE}>
              Guardar
            </button>
          </div>
        </form>
      )}
      <div className="grid grid-cols-2 gap-2">
        {RAPIDOS.map(([resultado, texto]) => (
          <button
            key={resultado}
            type="button"
            disabled={guardando}
            aria-pressed={parada.resultado === resultado}
            onClick={() => void guardar({ resultado, conforme: null, observaciones: '' })}
            className={BOTON}
          >
            {texto}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Al salir se borra el padrón y la ruta del celular. Lo que falta mandar queda. */
function Salir({ quedan, salir }: { quedan: number; salir: (form: HTMLFormElement) => Promise<void> }) {
  const [saliendo, setSaliendo] = useState(false);
  const [confirmando, setConfirmando] = useState(false);
  return (
    <form
      action="/auth/logout"
      method="post"
      onSubmit={(e) => {
        const form = e.currentTarget;
        e.preventDefault();
        if (quedan > 0 && !confirmando) {
          setConfirmando(true);
          return;
        }
        setSaliendo(true);
        void salir(form);
      }}
    >
      {confirmando && (
        <p role="alert" className="mb-2 text-sm">
          Todavía falta mandar {quedan}. Queda guardado en el celular y se manda cuando vuelvas a ingresar.
        </p>
      )}
      <button type="submit" disabled={saliendo} className={BOTON}>
        {saliendo ? 'Saliendo…' : confirmando ? 'Salir igual' : 'Salir'}
      </button>
    </form>
  );
}
