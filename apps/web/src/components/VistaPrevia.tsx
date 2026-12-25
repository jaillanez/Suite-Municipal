'use client';

import { useId, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, Modal } from './Modal';
import { Visor } from './Visor';

/** Un papel o una foto que se ve en una ventana, sin salir de la pantalla. */
export function VistaPrevia({
  href,
  titulo,
  detalle,
  className = 'text-left text-marca-700 underline',
  children,
}: {
  href: string;
  titulo: string;
  detalle?: string;
  className?: string;
  children: React.ReactNode;
}) {
  const [abierto, setAbierto] = useState(false);
  const id = useId();
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={className}>
        {children}
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo={id} titulo={titulo} ancho="60rem">
        <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 text-xs break-words text-suave">{detalle}</p>
          <div className="flex gap-2">
            <a href={href} download className={CLASE_BOTON_SECUNDARIO}>
              Descargar
            </a>
            <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_PRINCIPAL}>
              Cerrar
            </button>
          </div>
        </div>
        <Visor href={href} titulo={titulo} />
      </Modal>
    </>
  );
}
