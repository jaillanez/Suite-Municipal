'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, Modal } from '@/components/Modal';

import { useAviso } from '../../presupuesto/Avisos';
import { abrirFicha, crearContribuyente } from '../acciones';
import { CamposContribuyente } from './FormContribuyente';

/** Alta de una persona o empresa. Al guardar abre su ficha, para sumarle inmuebles y comercios. */
export function NuevoContribuyente() {
  const router = useRouter();
  const avisar = useAviso();
  const [abierto, setAbierto] = useState(false);
  const [error, setError] = useState('');
  const [repetido, setRepetido] = useState(''); // el DNI o CUIT que ya estaba
  const [guardando, guardar] = useTransition();

  function ir(id: string) {
    setAbierto(false);
    router.push(`/rentas/contribuyentes/personas/${id}`);
  }

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    guardar(async () => {
      const r = await crearContribuyente(datos);
      if (r.ok) {
        avisar('Se cargó el contribuyente.');
        ir(r.id);
        return;
      }
      setError(r.mensaje);
      setRepetido(r.yaEsta ? String(datos.get('documento') ?? '') : '');
    });
  }

  function abrirLaQueEsta() {
    guardar(async () => {
      const r = await abrirFicha(repetido);
      if (r.ok) ir(r.id);
      else setError(r.mensaje);
    });
  }

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setError('');
          setRepetido('');
          setAbierto(true);
        }}
        className={CLASE_BOTON_PRINCIPAL}
      >
        Nuevo contribuyente
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo="t-nuevo-contribuyente"
        titulo="Nuevo contribuyente"
        ancho="44rem"
      >
        <form onSubmit={enviar}>
          <CamposContribuyente />
          {error && (
            <div role="alert" className="mt-3 text-sm text-error">
              {error}{' '}
              {repetido && (
                <button type="button" onClick={abrirLaQueEsta} disabled={guardando} className="font-medium underline">
                  Ver su ficha
                </button>
              )}
            </div>
          )}
          <div className="sticky bottom-0 -mx-5 -mb-5 mt-5 flex justify-end gap-2 bg-white px-5 pt-3 pb-5 max-sm:border-t max-sm:border-borde">
            <button
              type="button"
              onClick={() => setAbierto(false)}
              className={`${CLASE_BOTON_SECUNDARIO} max-sm:flex-1 max-sm:py-3`}
            >
              Cancelar
            </button>
            <button type="submit" disabled={guardando} className={`${CLASE_BOTON_PRINCIPAL} max-sm:flex-1 max-sm:py-3`}>
              {guardando ? 'Guardando…' : 'Guardar'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
