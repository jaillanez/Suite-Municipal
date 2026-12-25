'use client';

import { CheckCircle2 } from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { Modal } from '@/components/Modal';

import { presentarDeclaracion, rectificarDeclaracion, subirPapel } from '../../acciones';
import { BOTON, BOTON_SECUNDARIO } from '../../Piezas';

/** Un papel por renglón: se sube al elegirlo. */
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
  const [subiendo, iniciar] = useTransition();
  const verbo = cargados.length > 0 && papel !== 'otro' ? 'Cambiar' : 'Subir';

  function alElegir(entrada: HTMLInputElement) {
    const archivo = entrada.files?.[0];
    entrada.value = ''; // para poder elegir otra vez el mismo
    if (!archivo) return;
    if (archivo.size > maxMb * 1024 * 1024) {
      setError(`«${archivo.name}» supera ${maxMb} MB.`);
      return;
    }
    const datos = new FormData();
    datos.set('archivo', archivo);
    iniciar(async () => {
      const r = await subirPapel(id, papel, datos);
      setError(r.ok ? '' : r.mensaje);
    });
  }

  return (
    <div className="flex items-center justify-between gap-3 py-3 text-sm">
      <div className="min-w-0">
        <p className="font-medium">
          {etiqueta}
          {opcional && <span className="font-normal text-suave"> (opcional)</span>}
        </p>
        <div aria-live="polite">
          {cargados.map((nombre, n) => (
            <p key={n} className="flex items-center gap-1 text-exito">
              <CheckCircle2 aria-hidden className="size-4 shrink-0" />
              <span className="truncate">{nombre}</span>
            </p>
          ))}
          {error && (
            <p role="alert" className="text-error">
              {error}
            </p>
          )}
        </div>
      </div>
      <CampoArchivo
        soloBoton
        boton={subiendo ? 'Subiendo…' : verbo}
        aria-label={`${verbo} ${etiqueta}`}
        disabled={subiendo}
        accept="application/pdf,image/jpeg,image/png,image/webp"
        onChange={(e) => alElegir(e.currentTarget)}
      />
    </div>
  );
}

export function Presentar({ id, faltan, atras }: { id: string; faltan: string[]; atras: string }) {
  const [error, setError] = useState('');
  const [enviando, iniciar] = useTransition();
  const router = useRouter();
  return (
    <>
      {faltan.length > 0 && <p className="mt-3 text-sm">Falta subir: {faltan.join(', ')}.</p>}
      {error && (
        <p role="alert" className="mt-3 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-between gap-3">
        <Link href={atras} className={BOTON_SECUNDARIO}>
          Atrás
        </Link>
        <button
          type="button"
          disabled={enviando || faltan.length > 0}
          onClick={() =>
            iniciar(async () => {
              const r = await presentarDeclaracion(id);
              setError(r.ok ? '' : r.mensaje);
              if (r.ok) router.replace(`/mi-cuenta/declaraciones/${id}`);
            })
          }
          className={BOTON}
        >
          {enviando ? 'Presentando…' : 'Presentar'}
        </button>
      </div>
    </>
  );
}

export function Rectificar({ id }: { id: string }) {
  const [abierto, setAbierto] = useState(false);
  const [error, setError] = useState('');
  const [enviando, iniciar] = useTransition();
  const router = useRouter();
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={BOTON_SECUNDARIO}>
        Corregir lo presentado
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        titulo="Corregir lo presentado"
        idTitulo="t-rectificar"
      >
        <p className="mt-2 text-sm">
          Se abre una declaración nueva con los mismos datos. La que ya presentaste vale hasta que presentes la nueva.
        </p>
        {error && (
          <p role="alert" className="mt-2 text-sm text-error">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-3">
          <button type="button" onClick={() => setAbierto(false)} className={BOTON_SECUNDARIO}>
            Cancelar
          </button>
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
        </div>
      </Modal>
    </>
  );
}
