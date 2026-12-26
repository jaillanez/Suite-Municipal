'use client';

import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from 'pdfjs-dist';
import { useEffect, useRef, useState } from 'react';

import { CLASE_BOTON_SECUNDARIO } from '@/lib/clases';

/** Decodificadores que piden los PDF escaneados (JBIG2 y JPEG 2000). Se bajan solo si hacen falta. */
const DECODIFICADORES: Record<string, URL> = {
  'jbig2.wasm': new URL('pdfjs-dist/wasm/jbig2.wasm', import.meta.url),
  'openjpeg.wasm': new URL('pdfjs-dist/wasm/openjpeg.wasm', import.meta.url),
};

class Decodificadores {
  async fetch({ filename }: { filename: string }): Promise<Uint8Array> {
    const direccion = DECODIFICADORES[filename];
    const r = direccion && (await fetch(direccion));
    if (!r || !r.ok) throw new Error(`Falta ${filename}`);
    return new Uint8Array(await r.arrayBuffer());
  }
}

async function abrirPdf(datos: ArrayBuffer): Promise<PDFDocumentLoadingTask> {
  // La variante «legacy» anda también en celulares que no están al día.
  const pdfjs = await import('pdfjs-dist/legacy/build/pdf.mjs');
  pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url).toString();
  return pdfjs.getDocument({
    data: datos,
    BinaryDataFactory: Decodificadores,
    useWorkerFetch: false,
  });
}

/** Las hojas de a una: el celular no muestra un PDF dentro de un marco. */
function Pdf({ datos, titulo, alFallar }: { datos: ArrayBuffer; titulo: string; alFallar: () => void }) {
  const lienzo = useRef<HTMLCanvasElement>(null);
  const caja = useRef<HTMLDivElement>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [hoja, setHoja] = useState(1);
  const [lista, setLista] = useState(false);
  const [grande, setGrande] = useState(false);
  const fallar = useRef(alFallar);
  useEffect(() => {
    fallar.current = alFallar;
  });

  useEffect(() => {
    let tarea: PDFDocumentLoadingTask | null = null;
    let vivo = true;
    (async () => {
      // pdf.js se queda con el contenido que recibe: se le da una copia.
      tarea = await abrirPdf(datos.slice(0));
      if (!vivo) return void tarea.destroy();
      const abierto = await tarea.promise;
      if (vivo) setPdf(abierto);
    })().catch(() => vivo && fallar.current());
    return () => {
      vivo = false;
      void tarea?.destroy();
    };
  }, [datos]);

  useEffect(() => {
    if (!pdf) return;
    let dibujo: RenderTask | null = null;
    let vivo = true;
    (async () => {
      const pagina = await pdf.getPage(hoja);
      const canvas = lienzo.current;
      if (!vivo || !canvas || !caja.current) return;
      const ancho = caja.current.clientWidth;
      const nitidez = Math.max(2, Math.min(window.devicePixelRatio || 1, 3));
      const tamano = pagina.getViewport({ scale: 1 });
      const viewport = pagina.getViewport({ scale: Math.min((ancho / tamano.width) * nitidez, 2400 / tamano.width) });
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      dibujo = pagina.render({ canvas, viewport });
      await dibujo.promise;
      if (vivo) setLista(true);
    })().catch(() => vivo && fallar.current());
    return () => {
      vivo = false;
      dibujo?.cancel();
    };
  }, [pdf, hoja]);

  function ir(a: number) {
    setLista(false);
    setHoja(a);
    caja.current?.scrollTo({ top: 0 });
  }

  return (
    <>
      <div ref={caja} tabIndex={0} aria-busy={!lista} className="mt-3 h-[70dvh] overflow-auto rounded-md border border-borde bg-fondo">
        {!lista && (
          <p role="status" className="p-4 text-sm text-suave">
            Cargando…
          </p>
        )}
        <button
          type="button"
          onClick={() => setGrande(!grande)}
          aria-label={grande ? 'Ajustar a la ventana' : 'Ampliar'}
          className={`${lista ? 'block' : 'invisible h-0'} ${grande ? 'w-[200%] cursor-zoom-out' : 'w-full cursor-zoom-in'}`}
        >
          <canvas ref={lienzo} role="img" aria-label={`${titulo}, hoja ${hoja}`} data-lista={lista} className="block w-full" />
        </button>
      </div>
      {pdf && pdf.numPages > 1 && (
        <div className="mt-3 flex items-center justify-center gap-3 text-sm">
          <button type="button" disabled={hoja === 1} onClick={() => ir(hoja - 1)} className={CLASE_BOTON_SECUNDARIO}>
            Anterior
          </button>
          <span aria-live="polite">
            Hoja {hoja} de {pdf.numPages}
          </span>
          <button type="button" disabled={hoja === pdf.numPages} onClick={() => ir(hoja + 1)} className={CLASE_BOTON_SECUNDARIO}>
            Siguiente
          </button>
        </div>
      )}
    </>
  );
}

function Foto({ direccion, titulo, alFallar }: { direccion: string; titulo: string; alFallar: () => void }) {
  const [grande, setGrande] = useState(false);
  return (
    <div className="mt-3 h-[70dvh] overflow-auto rounded-md border border-borde bg-fondo">
      <button
        type="button"
        onClick={() => setGrande(!grande)}
        aria-label={grande ? 'Ajustar a la ventana' : 'Ampliar'}
        className={grande ? 'block cursor-zoom-out' : 'flex h-full w-full cursor-zoom-in items-center justify-center'}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- ya se bajó con el permiso de la sesión */}
        <img src={direccion} alt={titulo} onError={alFallar} className={grande ? 'max-w-none' : 'max-h-full max-w-full object-contain'} />
      </button>
    </div>
  );
}

type Contenido = { foto: string } | { pdf: ArrayBuffer } | { error: string };

/** Muestra un archivo de 1908 en la pantalla. Lo pide con la sesión: el permiso lo controla la API. */
export function Visor({ href, titulo }: { href: string; titulo: string }) {
  const [contenido, setContenido] = useState<Contenido | null>(null);
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    const corte = new AbortController();
    let foto = '';
    (async () => {
      const r = await fetch(href, { cache: 'no-store', signal: corte.signal });
      if (!r.ok) {
        const mensaje = r.headers.get('content-type')?.startsWith('text/plain') ? await r.text() : '';
        return setContenido({ error: mensaje || 'No pudimos abrir el archivo.' });
      }
      const archivo = await r.blob();
      if (corte.signal.aborted) return;
      if (archivo.type.startsWith('application/pdf')) return setContenido({ pdf: await archivo.arrayBuffer() });
      if (archivo.type.startsWith('image/')) {
        foto = URL.createObjectURL(archivo);
        return setContenido({ foto });
      }
      setContenido({ error: 'Este archivo no se puede ver acá: bajalo con «Descargar».' });
    })().catch(() => {
      if (!corte.signal.aborted) setContenido({ error: 'No pudimos abrir el archivo. Revisá la conexión.' });
    });
    return () => {
      corte.abort();
      if (foto) URL.revokeObjectURL(foto);
    };
  }, [href, intento]);

  const noSeVe = () => setContenido({ error: 'No pudimos mostrar este archivo: bajalo con «Descargar».' });
  if (!contenido) {
    return (
      <p role="status" className="mt-3 h-[70dvh] rounded-md border border-borde bg-fondo p-4 text-sm text-suave">
        Cargando…
      </p>
    );
  }
  if ('error' in contenido) {
    return (
      <div role="alert" className="mt-3 rounded-md border border-borde bg-fondo p-4 text-sm">
        <p>{contenido.error}</p>
        <button
          type="button"
          onClick={() => {
            setContenido(null);
            setIntento(intento + 1);
          }}
          className={`mt-3 ${CLASE_BOTON_SECUNDARIO}`}
        >
          Reintentar
        </button>
      </div>
    );
  }
  if ('pdf' in contenido) return <Pdf datos={contenido.pdf} titulo={titulo} alFallar={noSeVe} />;
  return <Foto direccion={contenido.foto} titulo={titulo} alFallar={noSeVe} />;
}
