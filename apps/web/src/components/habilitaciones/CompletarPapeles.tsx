'use client';

import { CheckCircle2, Send } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import type { DocumentoPedidoApi } from '@/lib/habilitaciones';
import type { EstadoEnvio } from '@/lib/habilitaciones-acciones';

/**
 * El titular adjunta los papeles que le pidieron (desde el enlace del correo o desde su cuenta). Está siempre en la
 * página: al mandarlos ya no hay nada para completar, y el aviso de que llegaron tiene que quedar.
 */
export function CompletarPapeles({
  enviar,
  documentos,
  maxMb,
  puedeCompletar,
}: {
  enviar: (datos: FormData) => Promise<EstadoEnvio>;
  documentos: DocumentoPedidoApi[];
  maxMb: number;
  puedeCompletar: boolean;
}) {
  const [estado, setEstado] = useState<EstadoEnvio | null>(null);
  const [enviando, iniciar] = useTransition();
  const router = useRouter();

  function alEnviar(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const datos = new FormData(evento.currentTarget);
    for (const valor of datos.values()) {
      if (valor instanceof File && valor.size > maxMb * 1024 * 1024) {
        setEstado({ ok: false, mensaje: `«${valor.name}» supera ${maxMb} MB.` });
        return;
      }
    }
    iniciar(async () => {
      const r = await enviar(datos);
      setEstado(r);
      if (r.ok) router.refresh();
    });
  }

  if (estado?.ok) {
    return (
      <p role="status" className="mt-6 flex items-center gap-2 rounded-md border border-exito/30 bg-white p-4 text-exito">
        <CheckCircle2 aria-hidden className="size-5" />
        {estado.mensaje}
      </p>
    );
  }
  if (!puedeCompletar) return null;
  return (
    <section aria-labelledby="t-completar" className="mt-6">
      <h2 id="t-completar" className="text-lg font-semibold">
        Adjuntá lo que te pidieron
      </h2>
      <p className="mb-4 mt-1 text-sm text-suave">
        Elegí el papel que corresponde y adjuntá el archivo. Si un papel ya estaba presentado, el nuevo lo reemplaza.
      </p>
      <form onSubmit={alEnviar} className="rounded-lg border border-borde bg-white p-4 sm:p-5">
        {estado && (
          <p role="alert" className="mb-3 text-sm text-error">
            {estado.mensaje}
          </p>
        )}
        <p className="text-sm text-suave">PDF o foto (JPG, PNG, WebP) de hasta {maxMb} MB cada uno.</p>
        <ul className="mt-2 divide-y divide-borde">
          {documentos.map((d) => (
            <li key={d.id} className="py-3">
              <label htmlFor={`c-${d.id}`} className="font-medium">
                {d.nombre}
              </label>
              {d.descripcion && <p className="text-sm text-suave">{d.descripcion}</p>}
              <CampoArchivo
                id={`c-${d.id}`}
                name={`archivo:${d.id}`}
                accept="application/pdf,image/jpeg,image/png,image/webp"
              />
            </li>
          ))}
        </ul>
        <div className="mt-4 flex justify-end">
          <button
            type="submit"
            disabled={enviando}
            className="inline-flex items-center gap-2 rounded-md bg-marca-600 px-5 py-3 font-medium text-white hover:bg-marca-700 disabled:opacity-60"
          >
            <Send aria-hidden className="size-4" />
            {enviando ? 'Enviando…' : 'Enviar papeles'}
          </button>
        </div>
      </form>
    </section>
  );
}
