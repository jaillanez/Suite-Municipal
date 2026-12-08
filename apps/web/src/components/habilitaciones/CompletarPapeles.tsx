'use client';

import { CheckCircle2, Send } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState, useTransition, type FormEvent } from 'react';

import type { DocumentoPedidoApi } from '@/lib/habilitaciones';
import { completarSolicitud, type EstadoEnvio } from '@/lib/habilitaciones-acciones';

/** El titular adjunta los papeles que le pidieron (desde el enlace del correo). */
export function CompletarPapeles({
  token,
  documentos,
  maxMb,
}: {
  token: string;
  documentos: DocumentoPedidoApi[];
  maxMb: number;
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
      const r = await completarSolicitud(token, datos);
      setEstado(r);
      if (r.ok) router.refresh();
    });
  }

  if (estado?.ok) {
    return (
      <p role="status" className="flex items-center gap-2 rounded-md border border-exito/30 bg-white p-4 text-exito">
        <CheckCircle2 aria-hidden className="size-5" />
        {estado.mensaje}
      </p>
    );
  }
  return (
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
            <input
              id={`c-${d.id}`}
              name={`archivo:${d.id}`}
              type="file"
              accept="application/pdf,image/jpeg,image/png,image/webp"
              className="mt-2 block w-full text-sm"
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
  );
}
