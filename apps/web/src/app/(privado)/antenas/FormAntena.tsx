'use client';

import { useId, useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { type AntenaApi, LUGARES, medida, TIPOS, type TitularApi } from '@/lib/antenas';
import { CLASE_CAMPO } from '@/lib/clases';
import { hoySanJuan } from '@/lib/fechas';
import { aTexto } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import { Ubicacion } from '../rentas/contribuyentes/Ubicacion';
import { crearAntena, editarAntena } from './acciones';

const CAMPO = `${CLASE_CAMPO} font-normal`;

/** Alta de una antena, o corrección de sus datos. Lo que no se sabe se deja vacío y se completa después. */
export function FormAntena({
  titulares,
  antena,
  puedeExistentes = false,
}: {
  titulares: Pick<TitularApi, 'id' | 'nombre' | 'cuit'>[];
  antena?: AntenaApi;
  puedeExistentes?: boolean;
}) {
  if (!antena && titulares.length === 0) {
    return (
      <Accion
        accion={crearAntena}
        ocultos={{}}
        texto="Agregar antena"
        variante="principal"
        titulo="Agregar antena"
        descripcion="Primero cargá el contribuyente, en la sección Contribuyentes."
        soloAviso
      />
    );
  }
  return (
    <Accion
      accion={antena ? editarAntena : crearAntena}
      ocultos={antena ? { id: antena.id } : {}}
      texto={antena ? 'Corregir datos' : 'Agregar antena'}
      variante="principal"
      titulo={antena ? `Corregir datos de la antena ${antena.numero}` : 'Agregar antena'}
      descripcion="Lo que no sepas dejalo vacío: se completa después."
      textoConfirmar="Guardar"
      ancho="46rem"
    >
      <Campos titulares={titulares} antena={antena} puedeExistentes={puedeExistentes} />
    </Accion>
  );
}

function Campos({
  titulares,
  antena: a,
  puedeExistentes,
}: {
  titulares: Pick<TitularApi, 'id' | 'nombre' | 'cuit'>[];
  antena?: AntenaApi;
  puedeExistentes: boolean;
}) {
  const id = useId();
  const [tipo, setTipo] = useState(a?.tipo ?? '');
  const [existente, setExistente] = useState(false);
  return (
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <label className="text-sm font-medium sm:col-span-2">
        Contribuyente
        <select name="titular_id" required defaultValue={a?.titular_id ?? ''} className={CAMPO}>
          <option value="" disabled>
            Elegí uno
          </option>
          {titulares.map((t) => (
            <option key={t.id} value={t.id}>
              {t.nombre} ({t.cuit})
            </option>
          ))}
        </select>
      </label>
      {!a && puedeExistentes && (
        <>
          <label className="text-sm font-medium">
            ¿Ya está instalada?
            <select
              name="existente"
              value={existente ? 'si' : 'no'}
              onChange={(e) => setExistente(e.target.value === 'si')}
              className={CAMPO}
            >
              <option value="no">No, es una habilitación nueva</option>
              <option value="si">Sí, venía de antes</option>
            </select>
          </label>
          {existente ? (
            <div>
              <label htmlFor={`${id}-desde`} className="text-sm font-medium">
                Instalada desde
              </label>
              <CampoFecha id={`${id}-desde`} name="desde" max={hoySanJuan()} required className={CAMPO} />
            </div>
          ) : (
            <span className="max-sm:hidden" />
          )}
        </>
      )}
      <label className="text-sm font-medium">
        Tipo de estructura
        <select name="tipo" value={tipo} onChange={(e) => setTipo(e.target.value)} className={CAMPO}>
          <option value="">Todavía no se sabe</option>
          {TIPOS.map((t) => (
            <option key={t.valor} value={t.valor}>
              {t.etiqueta}
            </option>
          ))}
        </select>
      </label>
      {tipo === 'micro' ? (
        <label className="text-sm font-medium">
          Cantidad de equipos
          <input name="equipos" inputMode="numeric" required defaultValue={a?.equipos ?? ''} maxLength={6} className={CAMPO} />
        </label>
      ) : (
        <label className="text-sm font-medium">
          Dónde está apoyada
          <select name="lugar" defaultValue={a?.lugar === 'poste' ? '' : (a?.lugar ?? '')} className={CAMPO}>
            <option value="">Todavía no se sabe</option>
            {LUGARES.map((l) => (
              <option key={l.valor} value={l.valor}>
                {l.etiqueta}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="text-sm font-medium">
        Altura en metros
        <input name="altura" inputMode="decimal" maxLength={7} defaultValue={medida(a?.altura ?? null)} placeholder="45" className={CAMPO} />
      </label>
      <label className="text-sm font-medium">
        Código de la antena (eNB)
        <input name="codigo_empresa" maxLength={60} defaultValue={a?.codigo_empresa} className={CAMPO} />
      </label>
      <label className="text-sm font-medium sm:col-span-2">
        Domicilio
        <input name="domicilio" required minLength={3} maxLength={300} defaultValue={a?.domicilio} className={CAMPO} />
      </label>
      <label className="text-sm font-medium">
        Nomenclatura catastral
        <input name="nomenclatura" inputMode="numeric" maxLength={20} defaultValue={a?.nomenclatura} className={CAMPO} />
      </label>
      <label className="text-sm font-medium">
        Presupuesto de la obra
        <input
          name="presupuesto"
          inputMode="decimal"
          maxLength={20}
          defaultValue={aTexto(a?.presupuesto)}
          placeholder="50.000.000,00"
          className={CAMPO}
        />
      </label>
      <Ubicacion valor={a?.latitud && a.longitud ? { latitud: a.latitud, longitud: a.longitud } : undefined} />
      <label className="text-sm font-medium sm:col-span-2">
        Observaciones
        <textarea name="observaciones" rows={2} maxLength={1000} defaultValue={a?.observaciones} className={CAMPO} />
      </label>
    </div>
  );
}
