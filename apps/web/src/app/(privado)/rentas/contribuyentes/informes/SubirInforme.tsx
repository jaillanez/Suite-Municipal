'use client';

import { useState, useTransition } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import { cantidadInforme, ETIQUETA_INFORME, type RevisionInformeApi } from '@/lib/rentas';

import { useAviso } from '../../../presupuesto/Avisos';
import { revisarInforme, subirInforme } from '../../acciones';

/** En dos pasos: primero dice qué trae el Excel y después se confirma. */
export function SubirInforme({ hoy }: { hoy: string }) {
  const [abierto, setAbierto] = useState(false);
  const [apertura, setApertura] = useState(0); // cada vez empieza de cero
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setApertura((n) => n + 1);
          setAbierto(true);
        }}
        className={CLASE_BOTON_PRINCIPAL}
      >
        Subir informe
      </button>
      <Modal abierto={abierto} alCerrar={() => setAbierto(false)} idTitulo="t-subir-informe" titulo="Subir informe">
        <Contenido key={apertura} hoy={hoy} alCerrar={() => setAbierto(false)} />
      </Modal>
    </>
  );
}

function Contenido({ hoy, alCerrar }: { hoy: string; alCerrar: () => void }) {
  const avisar = useAviso();
  const [revision, setRevision] = useState<RevisionInformeApi | null>(null);
  const [error, setError] = useState('');
  const [trabajando, trabajar] = useTransition();

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    trabajar(async () => {
      setError('');
      if (!revision) {
        const r = await revisarInforme(datos);
        if (r.ok) setRevision(r.revision);
        else setError(r.mensaje);
        return;
      }
      const r = await subirInforme(datos);
      if (!r.ok) {
        setError(r.mensaje);
        return;
      }
      alCerrar();
      avisar(r.mensaje);
    });
  }

  return (
    <form onSubmit={enviar} className="mt-4">
      <label htmlFor="i-archivo" className="block text-sm font-medium">
        Excel que exporta el sistema actual de Rentas
      </label>
      <CampoArchivo
        id="i-archivo"
        name="archivo"
        accept=".xls,.xlsx"
        required
        onChange={() => {
          setRevision(null);
          setError('');
        }}
      />
      {revision && (
        <div role="status" className="mt-4 rounded-md bg-fondo p-3 text-sm">
          <p className="font-medium">{ETIQUETA_INFORME[revision.tipo]}</p>
          {revision.detalle && <p>{revision.detalle}</p>}
          <p>Trae {cantidadInforme(revision.tipo, revision.cantidad)}.</p>
          {revision.fecha && <p>Es del {fechaCalendario(revision.fecha)}.</p>}
          {revision.sin_leer > 0 && (
            <p className="mt-1 text-error">
              {revision.sin_leer === 1
                ? 'Hay 1 renglón que no se entiende y no se va a cargar.'
                : `Hay ${revision.sin_leer} renglones que no se entienden y no se van a cargar.`}
            </p>
          )}
        </div>
      )}
      {revision?.fecha && <input type="hidden" name="fecha" value={revision.fecha} />}
      {revision && !revision.fecha && (
        <>
          <label htmlFor="i-fecha" className="mt-4 block text-sm font-medium">
            ¿De qué fecha es? <span className="font-normal text-suave">(el archivo no lo dice)</span>
          </label>
          <CampoFecha id="i-fecha" name="fecha" required max={hoy} className={CLASE_CAMPO} />
        </>
      )}
      {error && (
        <p role="alert" className="mt-3 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" onClick={alCerrar} className={CLASE_BOTON_SECUNDARIO}>
          Cancelar
        </button>
        <button type="submit" disabled={trabajando} className={CLASE_BOTON_PRINCIPAL}>
          {trabajando ? 'Procesando…' : revision ? 'Subir' : 'Revisar'}
        </button>
      </div>
    </form>
  );
}
