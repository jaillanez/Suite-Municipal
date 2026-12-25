'use client';

import { CheckCircle2 } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { Modal } from '@/components/Modal';
import { CLASE_CAMPO } from '@/lib/clases';
import type { DocumentoPedidoApi } from '@/lib/habilitaciones';

import { completarMiSolicitud } from '../../acciones';
import { BOTON, BOTON_SECUNDARIO } from '../../Piezas';

/** Los papeles que pidió el municipio: se eligen de a uno y se mandan juntos, porque al mandarlos vuelve a revisión. */
export function AdjuntarPapeles({
  id,
  documentos,
  maxMb,
  puedeCompletar,
}: {
  id: string;
  documentos: DocumentoPedidoApi[];
  maxMb: number;
  puedeCompletar: boolean;
}) {
  const [abierto, setAbierto] = useState(false);
  const [cual, setCual] = useState('');
  const [elegidos, setElegidos] = useState<Record<string, File>>({});
  const [vuelta, setVuelta] = useState(0);
  const [error, setError] = useState('');
  const [enviado, setEnviado] = useState('');
  const [enviando, iniciar] = useTransition();
  const router = useRouter();
  const lista = documentos.filter((d) => elegidos[d.id]);

  function alElegir(archivo: File | undefined) {
    if (!archivo) return;
    setVuelta((v) => v + 1);
    if (archivo.size > maxMb * 1024 * 1024) {
      setError(`«${archivo.name}» supera ${maxMb} MB.`);
      return;
    }
    setError('');
    setElegidos((e) => ({ ...e, [cual]: archivo }));
    setCual('');
  }

  function enviar() {
    const datos = new FormData();
    for (const [documento, archivo] of Object.entries(elegidos)) datos.set(`archivo:${documento}`, archivo);
    iniciar(async () => {
      const r = await completarMiSolicitud(id, datos);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      setAbierto(false);
      setElegidos({});
      setEnviado(r.mensaje);
      router.refresh();
    });
  }

  // El aviso de que llegaron queda, aunque ya no haya nada para completar.
  if (enviado) {
    return (
      <p role="status" className="mt-3 flex items-center gap-2 text-sm text-exito">
        <CheckCircle2 aria-hidden className="size-5 shrink-0" />
        {enviado}
      </p>
    );
  }
  if (!puedeCompletar) return null;
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={`mt-3 ${BOTON}`}>
        Adjuntar los papeles
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} titulo="Adjuntar los papeles" idTitulo="t-adjuntar">
        <label htmlFor="a-cual" className="mt-4 block text-sm font-medium">
          Qué papel es
        </label>
        <select id="a-cual" value={cual} onChange={(e) => setCual(e.target.value)} className={CLASE_CAMPO}>
          <option value="">Elegir</option>
          {documentos.map((d) => (
            <option key={d.id} value={d.id}>
              {d.nombre}
            </option>
          ))}
        </select>
        {cual && (
          <div className="mt-3">
            <label htmlFor="a-archivo" className="text-sm font-medium">
              Archivo o foto, hasta {maxMb} MB
            </label>
            <CampoArchivo
              key={vuelta}
              id="a-archivo"
              accept="application/pdf,image/jpeg,image/png,image/webp"
              onChange={(e) => alElegir(e.target.files?.[0])}
            />
          </div>
        )}
        {lista.length > 0 && (
          <ul
            aria-label="Para enviar"
            className="mt-4 max-h-60 divide-y divide-borde overflow-y-auto border-y border-borde text-sm"
          >
            {lista.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-3 py-2">
                <span className="min-w-0">
                  <span className="block font-medium">{d.nombre}</span>
                  <span className="block truncate text-suave">{elegidos[d.id]!.name}</span>
                </span>
                <button
                  type="button"
                  onClick={() => setElegidos((e) => Object.fromEntries(Object.entries(e).filter(([k]) => k !== d.id)))}
                  className="text-marca-700 underline"
                >
                  Quitar<span className="sr-only"> {d.nombre}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {error && (
          <p role="alert" className="mt-3 text-sm text-error">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-3">
          <button type="button" onClick={() => setAbierto(false)} className={BOTON_SECUNDARIO}>
            Cancelar
          </button>
          <button type="button" disabled={enviando || lista.length === 0} onClick={enviar} className={BOTON}>
            {enviando ? 'Enviando…' : 'Enviar'}
          </button>
        </div>
      </Modal>
    </>
  );
}
