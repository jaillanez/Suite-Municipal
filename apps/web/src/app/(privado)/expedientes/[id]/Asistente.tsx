'use client';

import { Sparkles, Undo2 } from 'lucide-react';
import { useRef, useState, useTransition } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';
import type { SugerenciaApi } from '@/lib/asistente';
import { editorDe } from '@/lib/editores';

import { pedirSugerencia, registrarResultado } from './asistente-acciones';

const AVISO_IA = 'Propuesta de la IA: puede equivocarse. Revisala con las actuaciones antes de usarla.';

function Advertencias({ s }: { s: SugerenciaApi }) {
  return (
    <>
      {s.advertencias.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-900">
          {s.advertencias.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
      {s.datos_ocultados > 0 && (
        <p className="mt-1 text-xs text-suave">
          No se enviaron {s.datos_ocultados === 1 ? '1 dato personal' : `${s.datos_ocultados} datos personales`} (DNI,
          CUIL, correos, teléfonos o CBU).
        </p>
      )}
    </>
  );
}

/**
 * Dentro del formulario de actuación o de pase: pide a la IA un borrador y lo pone en el campo de
 * texto. La persona lo revisa, lo cambia y lo guarda con el botón de siempre; el borrador nunca se
 * guarda solo. El campo oculto `sugerencia_id` permite registrar si se usó tal cual o con cambios.
 */
export function RedactarConIA({
  expediente,
  tipo,
  campo,
  campoDestino,
}: {
  expediente: string;
  tipo: 'actuacion' | 'pase';
  /** id del textarea donde va el borrador. */
  campo: string;
  /** id del select de la oficina de destino (solo para el pase). */
  campoDestino?: string;
}) {
  const [indicacion, setIndicacion] = useState('');
  const [sugerencia, setSugerencia] = useState<SugerenciaApi | null>(null);
  const [anterior, setAnterior] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, iniciar] = useTransition();
  const caja = useRef<HTMLDivElement>(null);
  // Para volver al contenido de un editor con formato tal como estaba antes del borrador.
  const volver = useRef<(() => void) | null>(null);
  const idIndicacion = `ia-${campo}`;

  const textarea = () => caja.current?.closest('form')?.querySelector<HTMLTextAreaElement>(`#${campo}`) ?? null;

  function redactar() {
    setError(null);
    let destino: string | null = null;
    if (campoDestino) {
      destino = caja.current?.closest('form')?.querySelector<HTMLSelectElement>(`#${campoDestino}`)?.value || null;
      if (!destino) {
        setError('Elegí primero la oficina de destino.');
        return;
      }
    }
    iniciar(async () => {
      const r = await pedirSugerencia(expediente, tipo, indicacion, destino);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      // Un borrador anterior que se reemplaza cuenta como descartado.
      if (sugerencia) void registrarResultado(sugerencia.id, null);
      const editor = editorDe(campo);
      const t = textarea();
      if (editor) {
        // Editor con formato: se guarda lo que había (con su formato) para poder deshacer.
        if (!volver.current) volver.current = editor.guardar();
        setAnterior('');
        editor.escribir(r.sugerencia.texto);
      } else if (t) {
        setAnterior(t.value);
        t.value = r.sugerencia.texto;
        t.dispatchEvent(new Event('input', { bubbles: true }));
        t.focus();
      }
      setSugerencia(r.sugerencia);
    });
  }

  function deshacer() {
    const t = textarea();
    if (volver.current) {
      volver.current();
      volver.current = null;
    } else if (t && anterior !== null) {
      t.value = anterior;
      t.dispatchEvent(new Event('input', { bubbles: true }));
    }
    if (sugerencia) void registrarResultado(sugerencia.id, null);
    setSugerencia(null);
    setAnterior(null);
  }

  return (
    <div ref={caja} className="mt-3 rounded-md border border-marca-600/30 bg-marca-50 p-3">
      {sugerencia && <input type="hidden" name="sugerencia_id" value={sugerencia.id} />}
      <label htmlFor={idIndicacion} className="block text-sm font-medium">
        Redactar con IA <span className="font-normal text-suave">(opcional)</span>
      </label>
      <div className="mt-1 flex flex-col gap-2 sm:flex-row">
        <input
          id={idIndicacion}
          value={indicacion}
          onChange={(e) => setIndicacion(e.target.value)}
          maxLength={1000}
          placeholder={
            tipo === 'pase'
              ? 'Por ejemplo: para la factibilidad financiera'
              : 'Por ejemplo: informar que se recibió la mercadería'
          }
          className={`${CLASE_CAMPO} mt-0 sm:flex-1`}
        />
        <button
          type="button"
          onClick={redactar}
          disabled={cargando}
          className="inline-flex items-center justify-center gap-1 rounded-md bg-marca-600 px-3 py-2 text-sm font-medium text-white disabled:opacity-60"
        >
          <Sparkles aria-hidden className="size-4" />
          {cargando ? 'Redactando…' : sugerencia ? 'Otro borrador' : 'Redactar'}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}
      {sugerencia && (
        <div role="status" className="mt-2 text-xs">
          <p className="flex flex-wrap items-center gap-2">
            <span>El borrador está en el campo de arriba. {AVISO_IA}</span>
            <button
              type="button"
              onClick={deshacer}
              className="inline-flex items-center gap-1 text-marca-700 underline"
            >
              <Undo2 aria-hidden className="size-3.5" />
              Deshacer
            </button>
          </p>
          <Advertencias s={sugerencia} />
        </div>
      )}
    </div>
  );
}

/** Panel lateral: resumen del expediente con lo que conviene revisar, y preguntas libres. */
export function PanelAsistente({ expediente }: { expediente: string }) {
  const [resumen, setResumen] = useState<SugerenciaApi | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, iniciar] = useTransition();
  const [preguntaAbierta, setPreguntaAbierta] = useState(false);
  const [pregunta, setPregunta] = useState('');
  const [respuesta, setRespuesta] = useState<SugerenciaApi | null>(null);
  const [errorPregunta, setErrorPregunta] = useState<string | null>(null);
  const [preguntando, iniciarPregunta] = useTransition();

  function preguntar(e: React.FormEvent) {
    e.preventDefault();
    setErrorPregunta(null);
    if (!pregunta.trim()) {
      setErrorPregunta('Escribí la pregunta.');
      return;
    }
    iniciarPregunta(async () => {
      const r = await pedirSugerencia(expediente, 'pregunta', pregunta, null);
      if (r.ok) setRespuesta(r.sugerencia);
      else setErrorPregunta(r.mensaje);
    });
  }

  function resumir() {
    setError(null);
    iniciar(async () => {
      const r = await pedirSugerencia(expediente, 'resumen', '', null);
      if (r.ok) setResumen(r.sugerencia);
      else setError(r.mensaje);
    });
  }

  return (
    <section aria-labelledby="t-asistente" className="rounded-lg border border-marca-600/30 bg-white p-4">
      <h2 id="t-asistente" className="flex items-center gap-1 font-semibold">
        <Sparkles aria-hidden className="size-4 text-marca-700" />
        Asistente
      </h2>
      <p className="mt-1 text-sm text-suave">
        Un resumen de qué se pide, en qué está y qué falta, y lo que conviene revisar. También le podés hacer preguntas
        sobre el expediente. En «Agregar actuación» y «Dar pase» te puede redactar el texto.
      </p>
      <button
        type="button"
        onClick={resumir}
        disabled={cargando}
        className="mt-3 inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo disabled:opacity-60"
      >
        {cargando ? 'Leyendo el expediente…' : resumen ? 'Resumir de nuevo' : 'Resumir el expediente'}
      </button>
      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}
      {resumen && (
        <div role="status" className="mt-3 rounded-md bg-fondo p-3">
          <p className="text-sm whitespace-pre-line">{resumen.texto}</p>
          <Advertencias s={resumen} />
          <p className="mt-2 text-xs text-suave">{AVISO_IA}</p>
        </div>
      )}
      {!preguntaAbierta && (
        <button
          type="button"
          onClick={() => setPreguntaAbierta(true)}
          className="mt-3 ml-2 inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo"
        >
          Hacer una pregunta
        </button>
      )}
      {preguntaAbierta && (
        <form onSubmit={preguntar} className="mt-4 border-t border-borde pt-3">
          <label htmlFor={`pregunta-${expediente}`} className="block text-sm font-medium">
            Preguntale al asistente
          </label>
          <input
            id={`pregunta-${expediente}`}
            value={pregunta}
            onChange={(e) => setPregunta(e.target.value)}
            maxLength={1000}
            placeholder="Por ejemplo: ¿qué proveedor ganó y por cuánto?"
            className={CLASE_CAMPO}
            autoFocus
          />
          <button
            type="submit"
            disabled={preguntando}
            className="mt-2 inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo disabled:opacity-60"
          >
            {preguntando ? 'Buscando en el expediente…' : 'Preguntar'}
          </button>
          {errorPregunta && (
            <p role="alert" className="mt-2 text-sm text-error">
              {errorPregunta}
            </p>
          )}
          {respuesta && (
            <div role="status" aria-label="Respuesta del asistente" className="mt-3 rounded-md bg-fondo p-3">
              <p className="text-sm whitespace-pre-line">{respuesta.texto}</p>
              <Advertencias s={respuesta} />
              <p className="mt-2 text-xs text-suave">{AVISO_IA}</p>
            </div>
          )}
        </form>
      )}
    </section>
  );
}
