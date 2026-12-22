'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import type { ReglaTipoApi, TipoCargadoApi } from '@/lib/compras';
import { fechaCalendario } from '@/lib/fechas';
import { importeParaCampo, numeroParaCampo } from '@/lib/gasto';

import { actualizarForma, crearForma } from '../../gasto/acciones';
import { Accion } from '../../presupuesto/Accion';
import { guardarValores, quitarValores } from '../acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

export function AgregarTipo() {
  return (
    <Accion
      accion={crearForma}
      ocultos={{}}
      texto="Agregar tipo"
      titulo="Agregar tipo de contratación"
      textoConfirmar="Agregar"
      variante="principal"
    >
      <label htmlFor="fo-nombre" className={ETIQUETA}>
        Nombre
      </label>
      <input
        id="fo-nombre"
        name="nombre"
        required
        minLength={3}
        maxLength={120}
        placeholder="Por ejemplo: Concurso de precios"
        className={CLASE_CAMPO}
      />
    </Accion>
  );
}

export function EditarTipo({ forma }: { forma: TipoCargadoApi }) {
  return (
    <Accion
      accion={actualizarForma}
      ocultos={{ id: forma.id }}
      texto="Cambiar nombre o estado"
      accesible={`de ${forma.nombre}`}
      titulo={`Editar «${forma.nombre}»`}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`fe-${forma.id}`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`fe-${forma.id}`}
        name="nombre"
        required
        minLength={3}
        maxLength={120}
        defaultValue={forma.nombre}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`fa-${forma.id}`} className={ETIQUETA}>
        Estado
      </label>
      <select id={`fa-${forma.id}`} name="activa" defaultValue={forma.activa ? 'si' : 'no'} className={CLASE_CAMPO}>
        <option value="si">Activa</option>
        <option value="no">Dada de baja</option>
      </select>
    </Accion>
  );
}

/** Garantía que puede llevar un tipo, con su porcentaje. */
function Garantia({ id, nombre, etiqueta, lleva, pct }: {
  id: string;
  nombre: string;
  etiqueta: string;
  lleva: boolean;
  pct: string | null;
}) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
      <label className="flex items-center gap-2">
        <input type="checkbox" name={nombre} value="si" defaultChecked={lleva} />
        {etiqueta}
      </label>
      <label htmlFor={id} className="sr-only">
        Porcentaje de la {etiqueta.toLowerCase()}
      </label>
      <input
        id={id}
        name={`${nombre}_pct`}
        inputMode="decimal"
        maxLength={7}
        placeholder="% opcional"
        defaultValue={pct ? numeroParaCampo(pct) : ''}
        className="w-28 rounded-md border border-borde px-2 py-1 text-right"
      />
    </div>
  );
}

/** Carga los valores que rigen desde un día; con `corregir`, cambia los de esa fecha. */
export function CargarValores({ tipo, base, corregir, hoy }: {
  tipo: TipoCargadoApi;
  base: ReglaTipoApi | null;
  corregir: boolean;
  hoy: string;
}) {
  const inicial = base?.tope ? 'tope' : base?.sin_tope ? 'cualquiera' : 'no';
  const [modo, setModo] = useState<string>(inicial);
  const id = `va-${tipo.id}-${corregir && base ? base.vigente_desde : 'nuevo'}`;
  return (
    <Accion
      accion={guardarValores}
      ocultos={{ tipo: tipo.id, ...(corregir && base ? { desde: base.vigente_desde } : {}) }}
      texto={corregir ? 'Corregir' : 'Cargar valores'}
      accesible={corregir && base ? `los valores de ${tipo.nombre} desde el ${fechaCalendario(base.vigente_desde)}` : `de ${tipo.nombre}`}
      titulo={corregir && base ? `${tipo.nombre}: valores desde el ${fechaCalendario(base.vigente_desde)}` : `Valores de ${tipo.nombre}`}
      descripcion={
        corregir
          ? 'Es para arreglar un error de carga. Si la norma cambió, cargá valores nuevos con su fecha.'
          : 'Cargá lo que dice la norma. Los valores anteriores siguen valiendo para las compras que empezaron antes.'
      }
      textoConfirmar="Guardar"
      variante={corregir ? 'secundario' : 'principal'}
    >
      {!corregir && (
        <>
          <label htmlFor={`${id}-desde`} className={ETIQUETA}>
            Rigen desde
          </label>
          <CampoFecha id={`${id}-desde`} name="desde" required defaultValue={hoy} className={`${CLASE_CAMPO} max-w-48`} />
        </>
      )}
      <label htmlFor={`${id}-modo`} className={ETIQUETA}>
        Hasta qué importe se usa
      </label>
      <select id={`${id}-modo`} name="modo" value={modo} onChange={(e) => setModo(e.target.value)} className={CLASE_CAMPO}>
        <option value="no">No controlar el importe</option>
        <option value="tope">Hasta un tope</option>
        <option value="cualquiera">Para cualquier importe</option>
      </select>
      <p className="mt-1 text-xs text-suave">
        El sistema sugiere el tipo de menor tope donde entra la compra. Si pasa todos los topes, sugiere el que vale para
        cualquier importe.
      </p>
      {modo === 'tope' && (
        <>
          <label htmlFor={`${id}-tope`} className={ETIQUETA}>
            Tope en pesos
          </label>
          <input
            id={`${id}-tope`}
            name="tope"
            inputMode="decimal"
            required
            defaultValue={base?.tope ? importeParaCampo(base.tope) : ''}
            className={`${CLASE_CAMPO} max-w-56 text-right`}
          />
        </>
      )}
      <label htmlFor={`${id}-min`} className={ETIQUETA}>
        Mínimo de presupuestos <span className="font-normal text-suave">(vacío = no se controla)</span>
      </label>
      <input
        id={`${id}-min`}
        name="minimo_presupuestos"
        type="number"
        min={1}
        max={12}
        defaultValue={base?.minimo_presupuestos ?? ''}
        className={`${CLASE_CAMPO} max-w-32`}
      />
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Qué lleva</legend>
        <label className="mt-2 flex items-center gap-2 text-sm">
          <input type="checkbox" name="lleva_pliego" value="si" defaultChecked={base?.lleva_pliego} />
          Pliego
        </label>
        <Garantia
          id={`${id}-of`}
          nombre="garantia_oferta"
          etiqueta="Garantía de oferta"
          lleva={base?.garantia_oferta ?? false}
          pct={base?.garantia_oferta_pct ?? null}
        />
        <Garantia
          id={`${id}-cu`}
          nombre="garantia_cumplimiento"
          etiqueta="Garantía de cumplimiento"
          lleva={base?.garantia_cumplimiento ?? false}
          pct={base?.garantia_cumplimiento_pct ?? null}
        />
      </fieldset>
      <label htmlFor={`${id}-impide`} className={ETIQUETA}>
        Si la compra no cumple algo
      </label>
      <select
        id={`${id}-impide`}
        name="impide_adjudicar"
        defaultValue={base?.impide_adjudicar ? 'si' : 'no'}
        className={CLASE_CAMPO}
      >
        <option value="no">Deja adjudicar escribiendo el motivo</option>
        <option value="si">No deja adjudicar</option>
      </select>
      <p className="mt-1 text-xs text-suave">
        Vale para el tope, el mínimo de presupuestos, el pliego y la garantía de oferta. La de cumplimiento se pide
        después de adjudicar y solo avisa.
      </p>
      <label htmlFor={`${id}-norma`} className={ETIQUETA}>
        Norma <span className="font-normal text-suave">(opcional; figura en el expediente al adjudicar)</span>
      </label>
      <input id={`${id}-norma`} name="norma" maxLength={120} defaultValue={base?.norma ?? ''} className={CLASE_CAMPO} />
    </Accion>
  );
}

export function QuitarValores({ tipo, regla }: { tipo: TipoCargadoApi; regla: ReglaTipoApi }) {
  const fecha = fechaCalendario(regla.vigente_desde);
  return (
    <Accion
      accion={quitarValores}
      ocultos={{ tipo: tipo.id, desde: regla.vigente_desde }}
      texto="Quitar"
      accesible={`los valores de ${tipo.nombre} desde el ${fecha}`}
      titulo={`Quitar los valores de ${tipo.nombre} desde el ${fecha}`}
      descripcion="Vuelven a regir los anteriores, si hay. Lo que decían queda en la auditoría."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}
