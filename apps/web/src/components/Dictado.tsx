'use client';

import { Mic, Square } from 'lucide-react';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';

import { unirDictado } from '@/lib/dictado';
import { editorDe } from '@/lib/editores';

/* Reconocimiento de voz del navegador (Web Speech API). Lo traen Chrome (computadora y Android),
 * Edge y Safari (iPhone y Mac); Firefox no. No es un servicio contratado por el municipio: cada
 * navegador usa su propio reconocimiento (Chrome lo hace en servidores de Google, Safari en los de
 * Apple o en el equipo). Solo funciona con https o en localhost. */
interface ResultadoVoz {
  isFinal: boolean;
  0: { transcript: string };
}
interface EventoVoz {
  resultIndex: number;
  results: ArrayLike<ResultadoVoz>;
}
interface ReconocimientoVoz {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: EventoVoz) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}
type ConstructorVoz = new () => ReconocimientoVoz;

function constructorVoz(): ConstructorVoz | null {
  if (typeof window === 'undefined' || !window.isSecureContext) return null;
  const w = window as unknown as { SpeechRecognition?: ConstructorVoz; webkitSpeechRecognition?: ConstructorVoz };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

const sinSuscripcion = () => () => {};

/** Sin hablar durante este tiempo, el dictado se apaga solo. */
const SILENCIO_MAXIMO_MS = 60_000;
/** Cortes seguidos del navegador sin que se reconozca nada antes de darse por vencido. */
const CORTES_MAXIMOS = 12;

const MENSAJES_ERROR: Record<string, string> = {
  'not-allowed': 'El navegador no tiene permiso para usar el micrófono. Permitilo en la configuración del sitio y probá de nuevo.',
  'service-not-allowed': 'El navegador no permite dictar en este sitio. Podés usar el micrófono del teclado del celular.',
  'no-speech': 'No se escuchó nada. Tocá «Dictar» y hablá cerca del micrófono.',
  'audio-capture': 'No se encontró un micrófono.',
  network: 'No se pudo dictar: revisá la conexión a internet.',
};

/**
 * Botón para dictar el texto de un campo (por ejemplo, el asunto del expediente). Agrega lo dictado
 * al final de lo escrito. Si el navegador no tiene reconocimiento de voz, no se muestra (en el
 * celular, el teclado ya trae su propio micrófono).
 */
export function Dictado({ campo, etiqueta }: { campo: string; etiqueta: string }) {
  const disponible = useSyncExternalStore(
    sinSuscripcion,
    () => constructorVoz() !== null,
    () => false,
  );
  const [escuchando, setEscuchando] = useState(false);
  const [parcial, setParcial] = useState('');
  const [error, setError] = useState('');
  const reconocimiento = useRef<ReconocimientoVoz | null>(null);
  // La persona quiere seguir dictando hasta tocar «Terminar de dictar». El navegador corta solo en
  // cada pausa (se usa una frase por vez porque el modo continuo repite palabras en Chrome para
  // Android), así que al cortarse se vuelve a empezar mientras esto siga en true.
  const sigue = useRef(false);
  // Texto del campo antes de la frase en curso: lo provisorio se muestra en el campo y se reemplaza.
  const base = useRef<string | null>(null);
  const ultimaVoz = useRef(0);
  const cortesSeguidos = useRef(0);

  // Si se cierra la ventana mientras escucha, se corta el micrófono.
  useEffect(
    () => () => {
      sigue.current = false;
      reconocimiento.current?.abort();
    },
    [],
  );

  if (!disponible) return null;

  function campoTexto() {
    return document.getElementById(campo) as HTMLTextAreaElement | HTMLInputElement | null;
  }

  /** Muestra en el campo lo dictado de la frase en curso (provisorio o final). */
  function mostrar(texto: string, final: boolean) {
    // Si el campo es un editor con formato, se escribe por él (conserva el formato de lo anterior).
    const editor = editorDe(campo);
    if (editor) {
      if (base.current === null) base.current = editor.leer();
      editor.escribir(unirDictado(base.current, texto, 20000));
      if (final) base.current = null;
      return;
    }
    const el = campoTexto();
    if (!el) return;
    if (base.current === null) base.current = el.value;
    const maximo = el.maxLength > 0 ? el.maxLength : undefined;
    el.value = unirDictado(base.current, texto, maximo);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    if (final) base.current = null;
  }

  function terminar() {
    sigue.current = false;
    reconocimiento.current?.stop();
  }

  function escuchar() {
    const Voz = constructorVoz();
    if (!Voz) return;
    const r = new Voz();
    r.lang = 'es-AR';
    r.continuous = false;
    r.interimResults = true;
    r.maxAlternatives = 1;
    r.onresult = (e) => {
      ultimaVoz.current = Date.now();
      cortesSeguidos.current = 0;
      let finales = '';
      let provisorio = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (!res) continue;
        if (res.isFinal) finales += ` ${res[0].transcript}`;
        else provisorio += ` ${res[0].transcript}`;
      }
      if (finales.trim()) mostrar(`${finales} ${provisorio}`, !provisorio.trim());
      else if (provisorio.trim()) mostrar(provisorio, false);
      setParcial(provisorio.trim());
    };
    r.onerror = (e) => {
      // Silencio o corte del navegador: se sigue escuchando. Lo demás detiene el dictado.
      if (e.error === 'aborted' || e.error === 'no-speech') return;
      sigue.current = false;
      setError(MENSAJES_ERROR[e.error] ?? 'No se pudo dictar. Probá de nuevo o escribilo.');
    };
    r.onend = () => {
      reconocimiento.current = null;
      setParcial('');
      // Si quedó una frase provisoria sin confirmar, se deja escrita tal como se ve.
      base.current = null;
      cortesSeguidos.current += 1;
      const callado = Date.now() - ultimaVoz.current > SILENCIO_MAXIMO_MS;
      // Varios cortes sin nada dicho en el medio (por ejemplo, el micrófono ocupado) o un rato
      // largo en silencio: se apaga solo para no dejar el micrófono abierto.
      if (sigue.current && !callado && cortesSeguidos.current <= CORTES_MAXIMOS) {
        try {
          escuchar();
          return;
        } catch {
          // Algunos navegadores no dejan volver a empezar sin un toque: se detiene.
        }
      }
      sigue.current = false;
      setEscuchando(false);
    };
    reconocimiento.current = r;
    r.start();
  }

  function empezar() {
    setError('');
    setParcial('');
    base.current = null;
    ultimaVoz.current = Date.now();
    cortesSeguidos.current = 0;
    sigue.current = true;
    try {
      escuchar();
      setEscuchando(true);
    } catch {
      sigue.current = false;
      setError('No se pudo dictar. Probá de nuevo o escribilo.');
    }
  }

  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => (escuchando ? terminar() : empezar())}
        aria-pressed={escuchando}
        aria-describedby={`${campo}-dictado-estado`}
        className={`inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm max-sm:w-full max-sm:justify-center max-sm:py-3 ${
          escuchando ? 'border-error/40 bg-error/5 text-error' : 'border-borde bg-white hover:bg-fondo'
        }`}
      >
        {escuchando ? <Square aria-hidden className="size-4" /> : <Mic aria-hidden className="size-4" />}
        {escuchando ? 'Terminar de dictar' : `Dictar ${etiqueta}`}
      </button>
      <p id={`${campo}-dictado-estado`} aria-live="polite" className="mt-1 text-xs text-suave">
        {escuchando
          ? parcial
            ? `Escuchando: «${parcial}»`
            : 'Escuchando… podés hacer pausas. Tocá «Terminar de dictar» al final.'
          : ''}
      </p>
      {error && (
        <p role="alert" className="mt-1 text-sm text-error">
          {error}
        </p>
      )}
    </div>
  );
}
