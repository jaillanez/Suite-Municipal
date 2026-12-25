'use client';

import { CheckCircle2, Upload } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useId, useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';

import { presentarDeclaracion, rectificarDeclaracion, subirPapel } from '../../acciones';
import { BOTON, BOTON_SECUNDARIO } from '../../Piezas';

/** Un papel: se elige el archivo y se sube en el momento. */
export function SubirPapel({
  id,
  papel,
  etiqueta,
  opcional = false,
  cargados,
  maxMb,
}: {
  id: string;
  papel: string;
  etiqueta: string;
  opcional?: boolean;
  cargados: string[];
  maxMb: number;
}) {
  const [error, setError] = useState('');
  const [vuelta, setVuelta] = useState(0);
  const [subiendo, iniciar] = useTransition();
  const campo = useId();

  function alEnviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    const archivo = datos.get('archivo');
    if (archivo instanceof File && archivo.size > maxMb * 1024 * 1024) {
      setError(`«${archivo.name}» supera ${maxMb} MB.`);
      return;
    }
    iniciar(async () => {
      const r = await subirPapel(id, papel, datos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok) setVuelta((v) => v + 1);
    });
  }

  return (
    <form onSubmit={alEnviar} className="py-4">
      <label htmlFor={campo} className="flex flex-wrap items-center gap-x-2 text-sm font-medium">
        {cargados.length > 0 && <CheckCircle2 aria-hidden className="size-4 text-exito" />}
        {etiqueta}
        {opcional && <span className="font-normal text-suave">(opcional)</span>}
      </label>
      {cargados.map((nombre) => (
        <p key={nombre} className="mt-0.5 break-words text-sm text-exito">
          {nombre}
        </p>
      ))}
      <div className="mt-1 flex flex-col gap-2 sm:flex-row sm:items-center">
        <CampoArchivo
          key={vuelta}
          id={campo}
          name="archivo"
          required
          accept="application/pdf,image/jpeg,image/png,image/webp"
          boton={cargados.length > 0 && papel !== 'otro' ? 'Cambiar' : 'Elegir archivo o foto'}
        />
        <button
          type="submit"
          disabled={subiendo}
          className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg border border-marca-600 px-4 py-2 text-sm font-medium text-marca-700 hover:bg-marca-50 disabled:opacity-60"
        >
          <Upload aria-hidden className="size-4" />
          {subiendo ? 'Subiendo…' : 'Subir'}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-1 text-sm text-error">
          {error}
        </p>
      )}
    </form>
  );
}

export function Presentar({ id, faltan }: { id: string; faltan: string[] }) {
  const [error, setError] = useState('');
  const [enviando, iniciar] = useTransition();
  return (
    <>
      {faltan.length > 0 && <p className="text-sm">Falta subir: {faltan.join(', ')}.</p>}
      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}
      <button
        type="button"
        disabled={enviando || faltan.length > 0}
        onClick={() =>
          iniciar(async () => {
            const r = await presentarDeclaracion(id);
            setError(r.ok ? '' : r.mensaje);
          })
        }
        className={`mt-3 ${BOTON} max-sm:w-full`}
      >
        {enviando ? 'Presentando…' : 'Presentar la declaración'}
      </button>
    </>
  );
}

export function Rectificar({ id }: { id: string }) {
  const [confirma, setConfirma] = useState(false);
  const [error, setError] = useState('');
  const [enviando, iniciar] = useTransition();
  const router = useRouter();
  if (!confirma) {
    return (
      <button type="button" onClick={() => setConfirma(true)} className={BOTON_SECUNDARIO}>
        Corregir lo presentado
      </button>
    );
  }
  return (
    <div className="w-full rounded-lg border border-borde p-4">
      <p className="text-sm">
        Se abre una declaración nueva con los mismos datos. La que ya presentaste vale hasta que presentes la nueva.
      </p>
      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          disabled={enviando}
          onClick={() =>
            iniciar(async () => {
              const r = await rectificarDeclaracion(id);
              setError(r.ok ? '' : r.mensaje);
              if (r.ok && r.ir) router.push(r.ir);
            })
          }
          className={BOTON}
        >
          {enviando ? 'Abriendo…' : 'Corregir'}
        </button>
        <button type="button" onClick={() => setConfirma(false)} className={BOTON_SECUNDARIO}>
          Cancelar
        </button>
      </div>
    </div>
  );
}
