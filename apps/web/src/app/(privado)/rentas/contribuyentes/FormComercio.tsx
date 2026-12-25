'use client';

import { useId, useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { hoySanJuan } from '@/lib/fechas';
import { CONDICIONES, type DatosComercioApi, type PorUnirApi } from '@/lib/rentas';

import { Campo, Observaciones, REJILLA, Texto } from './Campos';
import { Ubicacion } from './Ubicacion';

const NO_ESTA = 'no';

/** Si el comercio ya tiene trámite en Habilitaciones se elige, y su nombre, rubro y domicilio salen de ahí. */
export function CamposComercio({ valor, porUnir }: { valor?: DatosComercioApi; porUnir: PorUnirApi[] }) {
  const id = useId();
  const opciones: PorUnirApi[] = valor?.solicitud_id
    ? [{ id: valor.solicitud_id, nombre: valor.nombre, domicilio: valor.domicilio }, ...porUnir]
    : porUnir;
  const inicial = valor ? (valor.solicitud_id ?? NO_ESTA) : opciones.length ? '' : NO_ESTA;
  const [cual, setCual] = useState(inicial);
  const propio = valor?.solicitud_id ? undefined : valor;
  return (
    <div className={REJILLA}>
      {opciones.length > 0 && (
        <Campo id={`${id}-hab`} etiqueta="¿Es uno de sus comercios de Habilitaciones?" ancho>
          <select
            id={`${id}-hab`}
            value={cual}
            onChange={(e) => setCual(e.target.value)}
            required
            className={CLASE_CAMPO}
          >
            <option value="" disabled>
              Elegí
            </option>
            {opciones.map((o) => (
              <option key={o.id} value={o.id}>
                {o.nombre}, {o.domicilio}
              </option>
            ))}
            <option value={NO_ESTA}>No, es otro</option>
          </select>
        </Campo>
      )}
      <input type="hidden" name="solicitud" value={cual === NO_ESTA ? '' : cual} />
      {cual === NO_ESTA && (
        <>
          <Texto id={`${id}-nom`} name="nombre" etiqueta="Nombre del comercio" valor={propio?.nombre} maximo={200} />
          <Texto id={`${id}-rub`} name="rubro" etiqueta="Rubro" valor={propio?.rubro} maximo={120} />
          <Texto id={`${id}-dom`} name="domicilio" etiqueta="Calle y número" valor={propio?.domicilio} maximo={200} />
          <Texto
            id={`${id}-nmc`}
            name="nomenclatura"
            etiqueta="Nomenclatura del inmueble"
            valor={propio?.nomenclatura}
            maximo={30}
            modo="numeric"
            opcional
          />
        </>
      )}
      <Campo id={`${id}-con`} etiqueta="Condición ante ARCA">
        <select id={`${id}-con`} name="condicion" defaultValue={valor?.condicion ?? ''} required className={CLASE_CAMPO}>
          <option value="" disabled>
            Elegí
          </option>
          {Object.entries(CONDICIONES).map(([clave, etiqueta]) => (
            <option key={clave} value={clave}>
              {etiqueta}
            </option>
          ))}
        </select>
      </Campo>
      <Campo id={`${id}-ini`} etiqueta="Inicio de actividades">
        <CampoFecha
          id={`${id}-ini`}
          name="inicio_el"
          defaultValue={valor?.inicio_el}
          max={hoySanJuan()}
          required
          className={CLASE_CAMPO}
        />
      </Campo>
      <Texto id={`${id}-num`} name="numero" etiqueta="Número de comercio" valor={valor?.numero} maximo={20} opcional />
      <Texto id={`${id}-cel`} name="celular" etiqueta="Celular del comercio" valor={valor?.celular} maximo={40} tipo="tel" opcional />
      <Texto id={`${id}-mail`} name="correo" etiqueta="Correo del comercio" valor={valor?.correo} maximo={255} tipo="email" opcional />
      <Ubicacion valor={valor} />
      <Observaciones id={`${id}-obs`} valor={valor?.observaciones} />
    </div>
  );
}
