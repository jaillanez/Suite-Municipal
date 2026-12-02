'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import type { EstadoAccion } from '@/lib/contabilidad';

import { guardarObjeto, guardarSector } from '../acciones';

const TEXTOS = {
  sector: {
    nuevo: 'Agregar sector',
    campoCodigo: 'codigo',
    etiquetaCodigo: 'Código del sector',
    ayudaCodigo: 'De 2 a 10 letras o números, por ejemplo HAC.',
    placeholder: 'HAC',
    etiquetaNombre: 'Nombre del sector',
    activo: 'Sector en uso (desmarcar para darlo de baja)',
  },
  objeto: {
    nuevo: 'Agregar objeto del gasto',
    campoCodigo: 'prefijo',
    etiquetaCodigo: 'Código del objeto del gasto',
    ayudaCodigo: '5 dígitos, empieza con 2. Son los primeros 5 dígitos de sus partidas (por ejemplo 2-01-02).',
    placeholder: '2-01-02',
    etiquetaNombre: 'Nombre del objeto del gasto',
    activo: 'Objeto del gasto en uso (desmarcar para darlo de baja)',
  },
} as const;

/** Alta (sin `registro`) o modificación de un sector o de un objeto del gasto. */
export function FormularioCatalogo({
  tipo,
  registro,
}: {
  tipo: 'sector' | 'objeto';
  registro?: { codigo: string; codigoVisible: string; nombre: string; activo: boolean };
}) {
  const t = TEXTOS[tipo];
  const [abierto, setAbierto] = useState(false);
  const [estado, accion, guardando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await (tipo === 'sector' ? guardarSector : guardarObjeto)(anterior, datos);
    if (r.ok) setAbierto(false);
    return r;
  }, null);
  const sufijo = `${tipo}-${registro?.codigo ?? 'nuevo'}`;

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          registro
            ? 'inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-1.5 text-sm font-medium text-white'
        }
      >
        {registro ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {registro ? 'Modificar' : t.nuevo}
        {registro && <span className="sr-only"> {registro.nombre}</span>}
      </button>
      {estado?.ok && (
        <p role="status" className="mt-2 text-sm text-exito">
          {estado.mensaje}
        </p>
      )}
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo={`titulo-${sufijo}`}
        titulo={registro ? `Modificar «${registro.nombre}»` : t.nuevo}
      >
        <form action={accion}>
          {registro ? (
            <>
              <input type="hidden" name="original" value={registro.codigo} />
              <p className="mt-4 text-sm">
                <span className="text-suave">{t.etiquetaCodigo}:</span>{' '}
                <span className="font-mono">{registro.codigoVisible}</span> (no se cambia)
              </p>
            </>
          ) : (
            <>
              <label htmlFor={`codigo-${sufijo}`} className="mt-4 block text-sm font-medium">
                {t.etiquetaCodigo}
              </label>
              <input
                id={`codigo-${sufijo}`}
                name={t.campoCodigo}
                required
                maxLength={20}
                placeholder={t.placeholder}
                aria-describedby={`ayuda-${sufijo}`}
                className={`${CLASE_CAMPO} font-mono`}
              />
              <p id={`ayuda-${sufijo}`} className="mt-1 text-xs text-suave">
                {t.ayudaCodigo}
              </p>
            </>
          )}
          <label htmlFor={`nombre-${sufijo}`} className="mt-4 block text-sm font-medium">
            {t.etiquetaNombre}
          </label>
          <input
            id={`nombre-${sufijo}`}
            name="nombre"
            defaultValue={registro?.nombre}
            required
            minLength={3}
            maxLength={160}
            className={CLASE_CAMPO}
          />
          {registro && (
            <label className="mt-4 flex items-center gap-2 text-sm">
              <input type="checkbox" name="activo" defaultChecked={registro.activo} />
              {t.activo}
            </label>
          )}
          {estado && !estado.ok && (
            <p role="alert" className="mt-3 text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_SECUNDARIO}>
              Cancelar
            </button>
            <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
