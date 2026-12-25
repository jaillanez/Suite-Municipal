'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, useTransition, type FormEvent } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CamposComercio, CamposDeclarado, CamposFirmante } from '@/components/declaraciones/CamposDeclaracion';
import { Modal } from '@/components/Modal';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO } from '@/lib/clases';
import type { EjercicioDdjjApi, ListasDdjjApi } from '@/lib/declaraciones';

import { cargarEnPapel } from './acciones';

const PASOS = ['El comercio', 'Lo que declara', 'Quién firma', 'Papeles'];

type Datos = { ejercicio: EjercicioDdjjApi; listas: ListasDdjjApi; maxMb: number; hoy: string };

/** La que trajeron en papel, en una ventana y de a un paso. */
export function CargaEnPapel(datos: Datos) {
  const [abierto, setAbierto] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)} className={CLASE_BOTON_PRINCIPAL}>
        Cargar una en papel
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        titulo={`Cargar en papel, ${datos.ejercicio.anio}`}
        idTitulo="t-papel"
        ancho="42rem"
      >
        <Formulario {...datos} alCerrar={() => setAbierto(false)} />
      </Modal>
    </>
  );
}

function Formulario({ ejercicio, listas, maxMb, hoy, alCerrar }: Datos & { alCerrar: () => void }) {
  const [paso, setPaso] = useState(0);
  const [error, setError] = useState('');
  const [guardando, iniciar] = useTransition();
  const partes = useRef<HTMLDivElement>(null);
  const router = useRouter();
  const ultimo = paso === PASOS.length - 1;
  const obligatorio = (papel: string) =>
    papel === 'constancia' || papel === 'firmada' || (papel === 'iva' && ejercicio.iva_obligatoria);

  /** Los otros pasos están ocultos: el navegador no podría señalar ahí lo que falta. */
  function completo(): boolean {
    const campos = partes.current?.children[paso]?.querySelectorAll<HTMLInputElement>('input, select, textarea') ?? [];
    return Array.from(campos).every((c) => c.reportValidity());
  }

  function alEnviar(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!completo()) return;
    if (!ultimo) {
      setPaso(paso + 1);
      return;
    }
    const datos = new FormData(e.currentTarget);
    for (const valor of datos.values()) {
      if (valor instanceof File && valor.size > maxMb * 1024 * 1024) {
        setError(`«${valor.name}» supera ${maxMb} MB.`);
        return;
      }
    }
    iniciar(async () => {
      const r = await cargarEnPapel(datos);
      setError(r.ok ? '' : r.mensaje);
      if (r.ok && r.id) router.push(`/comercio/ddjj/${r.id}`);
    });
  }

  return (
    <form onSubmit={alEnviar} noValidate>
      <input type="hidden" name="ejercicio" value={ejercicio.anio} />
      <p className="mt-1 text-sm text-suave" aria-live="polite">
        Paso {paso + 1} de {PASOS.length}: <strong className="font-medium">{PASOS[paso]}</strong>
      </p>
      <div ref={partes} className="mt-4">
        <div hidden={paso !== 0}>
          <div className="mb-3 max-w-56">
            <label htmlFor="recibida" className="text-sm font-medium">
              Día en que la trajeron
            </label>
            <CampoFecha id="recibida" name="recibida_el" defaultValue={hoy} max={hoy} required />
          </div>
          <CamposComercio />
        </div>
        <div hidden={paso !== 1}>
          <CamposDeclarado ejercicio={ejercicio} listas={listas} />
        </div>
        <div hidden={paso !== 2}>
          <CamposFirmante listas={listas} enPapel />
        </div>
        <div hidden={paso !== 3}>
          <p className="text-sm text-suave">PDF o foto de hasta {maxMb} MB cada uno.</p>
          <div className="mt-2 grid gap-x-4 gap-y-3 sm:grid-cols-2">
            {listas.papeles.map((p) => (
              <div key={p.valor}>
                <label htmlFor={`p-${p.valor}`} className="text-sm font-medium">
                  {p.etiqueta}
                  {!obligatorio(p.valor) && <span className="font-normal text-suave"> (opcional)</span>}
                </label>
                <CampoArchivo
                  id={`p-${p.valor}`}
                  name={`papel:${p.valor}`}
                  required={obligatorio(p.valor)}
                  accept="application/pdf,image/jpeg,image/png,image/webp"
                />
              </div>
            ))}
          </div>
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-4 text-sm text-error">
          {error}
        </p>
      )}
      <div className="mt-5 flex justify-between gap-2">
        <button
          type="button"
          onClick={() => (paso === 0 ? alCerrar() : setPaso(paso - 1))}
          className={CLASE_BOTON_SECUNDARIO}
        >
          {paso === 0 ? 'Cancelar' : 'Atrás'}
        </button>
        <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
          {guardando ? 'Guardando…' : ultimo ? 'Cargar la declaración' : 'Seguir'}
        </button>
      </div>
    </form>
  );
}
