'use client';

import { useId, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, Modal } from '@/components/Modal';
import { type DocumentoRentasApi, TIPOS_A_LA_VISTA } from '@/lib/rentas';

/** Los PDF y las fotos se ven acá; Excel y Word se descargan. */
export function VerDocumento({ documento: d }: { documento: DocumentoRentasApi }) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  const enlace = `/rentas/contribuyentes/documento/${d.id}`;
  if (!TIPOS_A_LA_VISTA.includes(d.tipo)) {
    return (
      <a href={enlace} className="font-medium text-marca-700 underline">
        {d.descripcion}
        <span className="sr-only"> (descargar)</span>
      </a>
    );
  }
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className="text-left font-medium text-marca-700 underline">
        {d.descripcion}
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={id} titulo={d.descripcion} ancho="70rem">
        {/* Antes del documento: el foco arranca acá y Escape cierra (dentro del PDF no llega). */}
        <div className="mt-3 flex flex-wrap justify-end gap-2">
          <a href={enlace} className={CLASE_BOTON_SECUNDARIO}>
            Descargar
          </a>
          <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_PRINCIPAL}>
            Cerrar
          </button>
        </div>
        {d.tipo === 'application/pdf' ? (
          <iframe src={`${enlace}?ver=1`} title={d.nombre_archivo} className="mt-3 h-[75dvh] w-full rounded-md border border-borde" />
        ) : (
          // eslint-disable-next-line @next/next/no-img-element -- viene con el permiso de la sesión
          <img src={`${enlace}?ver=1`} alt={d.nombre_archivo} className="mx-auto mt-3 max-h-[75dvh] max-w-full" />
        )}
      </Modal>
    </>
  );
}
