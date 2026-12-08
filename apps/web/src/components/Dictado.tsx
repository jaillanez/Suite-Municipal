'use client';

import { Mic, Square } from 'lucide-react';
import { useEffect, useRef, useState, useSyncExternalStore } from 'react';

import { unirDictado } from '@/lib/dictado';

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

  // Si se cierra la ventana mientras escucha, se corta el micrófono.
  useEffect(() => () => reconocimiento.current?.abort(), []);

  if (!disponible) return null;

  function escribir(texto: string) {
    const el = document.getElementById(campo) as HTMLTextAreaElement | HTMLInputElement | null;
    if (!el) return;
    const maximo = el.maxLength > 0 ? el.maxLength : undefined;
    el.value = unirDictado(el.value, texto, maximo);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }

  function empezar() {
    const Voz = constructorVoz();
    if (!Voz) return;
    setError('');
    setParcial('');
    const r = new Voz();
    r.lang = 'es-AR';
    // Una frase por vez: el modo continuo repite palabras en Chrome para Android.
    r.continuous = false;
    r.interimResults = true;
    r.maxAlternatives = 1;
    r.onresult = (e) => {
      let provisorio = '';
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (!res) continue;
        if (res.isFinal) escribir(res[0].transcript);
        else provisorio += res[0].transcript;
      }
      setParcial(provisorio);
    };
    r.onerror = (e) => {
      if (e.error !== 'aborted') setError(MENSAJES_ERROR[e.error] ?? 'No se pudo dictar. Probá de nuevo o escribilo.');
    };
    r.onend = () => {
      setEscuchando(false);
      setParcial('');
      reconocimiento.current = null;
    };
    reconocimiento.current = r;
    try {
      r.start();
      setEscuchando(true);
    } catch {
      setError('No se pudo dictar. Probá de nuevo o escribilo.');
    }
  }

  return (
    <div className="mt-2">
      <button
        type="button"
        onClick={() => (escuchando ? reconocimiento.current?.stop() : empezar())}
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
        {escuchando ? (parcial ? `Escuchando: «${parcial}»` : 'Escuchando… hablá ahora.') : ''}
      </p>
      {error && (
        <p role="alert" className="mt-1 text-sm text-error">
          {error}
        </p>
      )}
    </div>
  );
}
