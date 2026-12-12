'use client';

import { Camera, Paperclip, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL } from '@/components/Modal';
import { tamanoLegible } from '@/lib/expedientes';

/**
 * Elegir archivos del equipo o sacar una foto con la cámara. En el celular, «Sacar foto» abre la
 * cámara del teléfono (atributo `capture`). En la computadora los navegadores ignoran ese atributo y
 * abren el selector de archivos, así que se abre una ventana con la cámara web (getUserMedia). Lo
 * elegido se suma a una lista visible, donde se puede quitar cada archivo, y viaja en el formulario
 * con el nombre `nombre`.
 *
 * Los dos botones usan sus propios campos sin nombre; la lista se copia a un campo oculto, que es el
 * único que se envía. Los controles de cantidad y tamaño los vuelve a hacer el servidor.
 */
export function SelectorArchivos({
  id,
  nombre,
  aceptar,
  ayuda,
}: {
  id: string;
  nombre: string;
  aceptar: string;
  ayuda: string;
}) {
  const [archivos, setArchivos] = useState<File[]>([]);
  const [camaraWeb, setCamaraWeb] = useState(false);
  const elegir = useRef<HTMLInputElement>(null);
  const camara = useRef<HTMLInputElement>(null);
  const enviado = useRef<HTMLInputElement>(null);

  // El campo que se envía refleja siempre la lista visible.
  useEffect(() => {
    if (!enviado.current) return;
    const dt = new DataTransfer();
    archivos.forEach((a) => dt.items.add(a));
    enviado.current.files = dt.files;
  }, [archivos]);

  function sumar(e: React.ChangeEvent<HTMLInputElement>) {
    const nuevos = Array.from(e.target.files ?? []);
    e.target.value = ''; // permite volver a elegir el mismo archivo o sacar otra foto
    agregar(nuevos);
  }

  function agregar(nuevos: File[]) {
    if (nuevos.length === 0) return;
    setArchivos((actuales) => {
      const claves = new Set(actuales.map((a) => `${a.name}|${a.size}|${a.lastModified}`));
      return [...actuales, ...nuevos.filter((a) => !claves.has(`${a.name}|${a.size}|${a.lastModified}`))];
    });
  }

  const boton =
    'inline-flex items-center gap-2 rounded-md border border-borde bg-white px-3 py-2 text-sm font-medium hover:bg-fondo';

  return (
    <div className="mt-1">
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          id={id}
          className={boton}
          onClick={() => elegir.current?.click()}
          aria-describedby={`${id}-ayuda`}
        >
          <Paperclip aria-hidden className="size-4" />
          Subir archivos
        </button>
        <button
          type="button"
          className={boton}
          onClick={() => (esCelular() || !hayCamaraWeb() ? camara.current?.click() : setCamaraWeb(true))}
        >
          <Camera aria-hidden className="size-4" />
          Sacar foto
        </button>
      </div>
      <input
        ref={elegir}
        type="file"
        multiple
        accept={aceptar}
        className="hidden"
        tabIndex={-1}
        aria-hidden
        onChange={sumar}
      />
      <input
        ref={camara}
        type="file"
        accept="image/jpeg,image/png"
        capture="environment"
        className="hidden"
        tabIndex={-1}
        aria-hidden
        onChange={sumar}
      />
      <input ref={enviado} type="file" name={nombre} multiple className="hidden" tabIndex={-1} aria-hidden />
      {archivos.length > 0 && (
        <ul aria-label="Archivos elegidos" className="mt-2 space-y-1">
          {archivos.map((a, i) => (
            <li
              key={`${a.name}-${a.size}-${a.lastModified}`}
              className="flex items-center justify-between gap-2 rounded-md border border-borde px-2 py-1 text-sm"
            >
              <span className="min-w-0 truncate">
                {a.name} <span className="text-xs text-suave">({tamanoLegible(a.size)})</span>
              </span>
              <button
                type="button"
                className="rounded p-1 text-suave hover:bg-fondo hover:text-error"
                aria-label={`Quitar ${a.name}`}
                onClick={() => setArchivos((actuales) => actuales.filter((_, j) => j !== i))}
              >
                <X aria-hidden className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <p id={`${id}-ayuda`} className="mt-1 text-xs text-suave">
        {ayuda}
      </p>
      {camaraWeb && (
        <CamaraWeb
          onFoto={(f) => {
            agregar([f]);
            setCamaraWeb(false);
          }}
          onCerrar={() => setCamaraWeb(false)}
        />
      )}
    </div>
  );
}

/** Celular o tableta: pantalla táctil sin mouse. Ahí la cámara la abre el propio teléfono. */
function esCelular(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(pointer: coarse)').matches;
}

function hayCamaraWeb(): boolean {
  return typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;
}

const ERRORES_CAMARA: Record<string, string> = {
  NotAllowedError:
    'El navegador no tiene permiso para usar la cámara. Permitilo en la configuración del sitio y probá de nuevo.',
  NotFoundError: 'No se encontró una cámara en este equipo. Podés usar «Subir archivos».',
  NotReadableError: 'La cámara está en uso por otra aplicación. Cerrala y probá de nuevo.',
};

/** Ventana con la cámara web de la computadora para sacar una foto (JPG). */
function CamaraWeb({ onFoto, onCerrar }: { onFoto: (f: File) => void; onCerrar: () => void }) {
  const dialogo = useRef<HTMLDialogElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [lista, setLista] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    dialogo.current?.showModal();
    let flujo: MediaStream | null = null;
    let cerrado = false;
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: 'environment' }, audio: false })
      .then((f) => {
        if (cerrado) {
          f.getTracks().forEach((t) => t.stop());
          return;
        }
        flujo = f;
        if (video.current) {
          video.current.srcObject = f;
          void video.current.play().catch(() => {});
        }
      })
      .catch((e: unknown) => {
        const nombre = e instanceof DOMException ? e.name : '';
        setError(ERRORES_CAMARA[nombre] ?? 'No se pudo abrir la cámara. Podés usar «Subir archivos».');
      });
    // Al cerrar se apaga la cámara.
    return () => {
      cerrado = true;
      flujo?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  function sacar() {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const lienzo = document.createElement('canvas');
    lienzo.width = v.videoWidth;
    lienzo.height = v.videoHeight;
    lienzo.getContext('2d')?.drawImage(v, 0, 0);
    lienzo.toBlob(
      (blob) => {
        if (!blob) {
          setError('No se pudo sacar la foto. Probá de nuevo.');
          return;
        }
        const hora = new Date().toLocaleTimeString('es-AR', { hour12: false }).replace(/:/g, '-');
        onFoto(
          new File([blob], `foto-${hora}.jpg`, {
            type: 'image/jpeg',
            lastModified: Date.now(),
          }),
        );
      },
      'image/jpeg',
      0.9,
    );
  }

  return (
    <dialog
      ref={dialogo}
      onClose={onCerrar}
      aria-labelledby="t-camara"
      className="m-auto w-[min(40rem,calc(100%-2rem))] rounded-lg p-0 backdrop:bg-black/50"
    >
      <div className="p-4">
        <h2 id="t-camara" className="text-lg font-semibold">
          Sacar foto
        </h2>
        {error ? (
          <p role="alert" className="mt-3 text-sm text-error">
            {error}
          </p>
        ) : (
          <>
            <video
              ref={video}
              playsInline
              muted
              // Recién con la imagen en pantalla se sabe su tamaño y se puede sacar la foto.
              onLoadedMetadata={() => setLista(true)}
              className="mt-3 aspect-video w-full rounded-md bg-black"
            />
            {!lista && (
              <p className="mt-2 text-sm text-suave">Abriendo la cámara… si el navegador pregunta, tocá «Permitir».</p>
            )}
          </>
        )}
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={onCerrar} className="rounded-md border border-borde px-4 py-2 text-sm">
            Cancelar
          </button>
          {!error && (
            <button type="button" onClick={sacar} disabled={!lista} className={CLASE_BOTON_PRINCIPAL}>
              Tomar la foto
            </button>
          )}
        </div>
      </div>
    </dialog>
  );
}
