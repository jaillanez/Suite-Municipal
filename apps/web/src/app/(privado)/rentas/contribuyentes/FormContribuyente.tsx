'use client';

import { useState } from 'react';

import {
  CONDICIONES_IVA,
  type DatosContribuyenteApi,
  type DomicilioApi,
  type ListasApi,
  NATURALEZAS,
} from '@/lib/rentas';

import { guardarContribuyente } from '../acciones';
import { Grupo, Marca, Observaciones, Opciones, Texto } from './Campos';
import { CamposDomicilio } from './CamposDomicilio';
import { Formulario } from './Formulario';

const CATEGORIAS = Object.fromEntries([...'ABCDEFGHIJK'].map((c) => [c, c]));

/** Alta o edición de una persona o empresa. `figura`: el nombre que ya se conoce de otro lado, sin separar. */
export function FormContribuyente({
  id = '',
  valor,
  figura,
  listas,
}: {
  id?: string;
  valor?: DatosContribuyenteApi;
  figura?: string;
  listas: ListasApi;
}) {
  const [empresa, setEmpresa] = useState(valor?.empresa ?? false);
  const [condicion, setCondicion] = useState(valor?.condicion_iva ?? '');
  const ficha = `/rentas/contribuyentes${id && `/personas/${id}`}`;
  return (
    <Formulario
      titulo={id ? 'Datos del contribuyente' : 'Nuevo contribuyente'}
      accion={guardarContribuyente}
      ocultos={{ persona: id, version: String(valor?.version ?? 0) }}
      volver={ficha}
    >
      <Grupo titulo="Quién es">
        {valor ? (
          <input type="hidden" name="clase" value={empresa ? 'empresa' : 'persona'} />
        ) : (
          <div role="radiogroup" aria-label="Quién es" className="flex flex-wrap gap-x-6 gap-y-2 text-sm sm:col-span-full">
            {(['persona', 'empresa'] as const).map((clase) => (
              <label key={clase} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="clase"
                  value={clase}
                  checked={empresa === (clase === 'empresa')}
                  onChange={() => setEmpresa(clase === 'empresa')}
                />
                {clase === 'persona' ? 'Persona' : 'Empresa o institución'}
              </label>
            ))}
          </div>
        )}
        <Texto
          id="c-documento"
          name="documento"
          etiqueta={empresa ? 'CUIT' : 'DNI o CUIT'}
          valor={valor?.documento}
          maximo={20}
          modo="numeric"
          obligatorio
        />
        {empresa ? (
          <>
            <Texto
              id="c-razon"
              name="razon_social"
              etiqueta="Razón social"
              valor={valor?.razon_social || figura}
              maximo={200}
              obligatorio
            />
            <Opciones
              id="c-naturaleza"
              name="naturaleza"
              etiqueta="Naturaleza jurídica"
              opciones={NATURALEZAS}
              valor={valor?.naturaleza ?? ''}
            />
          </>
        ) : (
          <>
            <Texto
              id="c-apellido"
              name="apellido"
              etiqueta="Apellido"
              valor={valor?.apellido}
              maximo={100}
              obligatorio
              ayuda={figura && `Figura como «${figura}»`}
            />
            <Texto id="c-nombres" name="nombres" etiqueta="Nombres" valor={valor?.nombres} maximo={99} obligatorio />
          </>
        )}
      </Grupo>

      <Grupo titulo="Situación impositiva">
        <Opciones
          id="c-iva"
          name="condicion_iva"
          etiqueta="Condición ante el IVA"
          opciones={CONDICIONES_IVA}
          valor={condicion}
          alCambiar={setCondicion}
        />
        {condicion === 'monotributo' && (
          <Opciones
            id="c-monotributo"
            name="categoria_monotributo"
            etiqueta="Categoría de monotributo"
            opciones={CATEGORIAS}
            valor={valor?.categoria_monotributo ?? ''}
          />
        )}
        <Texto
          id="c-iibb"
          name="ingresos_brutos"
          etiqueta="Número de Ingresos Brutos"
          valor={valor?.ingresos_brutos}
          maximo={30}
        />
        <Marca name="riva" marcada={valor?.riva ?? false}>
          Tiene la Tarjeta RIVA+ (10 % de descuento)
        </Marca>
      </Grupo>

      <Grupo titulo="Domicilio real">
        <CamposDomicilio nombre="real" valor={valor?.real} listas={listas} />
      </Grupo>
      <OtroDomicilio nombre="fiscal" titulo="Domicilio fiscal" valor={valor?.fiscal} listas={listas} />
      <OtroDomicilio nombre="avisos" titulo="Dónde recibe los avisos y las boletas" valor={valor?.avisos} listas={listas} />

      <Grupo titulo="Contacto">
        <Texto id="c-celular" name="celular" etiqueta="Celular" valor={valor?.celular} maximo={40} tipo="tel" />
        <Texto id="c-telefono" name="telefono" etiqueta="Otro teléfono" valor={valor?.telefono} maximo={40} tipo="tel" />
        <Texto id="c-correo" name="correo" etiqueta="Correo" valor={valor?.correo} maximo={255} tipo="email" />
      </Grupo>

      {empresa && (
        <Grupo titulo="Representante o apoderado">
          <Texto
            id="c-rep"
            name="representante"
            etiqueta="Apellido y nombre"
            valor={valor?.representante}
            maximo={200}
          />
          <Texto
            id="c-rep-doc"
            name="representante_documento"
            etiqueta="DNI o CUIT del representante"
            valor={valor?.representante_documento}
            maximo={20}
            modo="numeric"
          />
          <Texto id="c-rep-cargo" name="representante_cargo" etiqueta="Cargo" valor={valor?.representante_cargo} maximo={80} />
          <Texto
            id="c-rep-cel"
            name="representante_celular"
            etiqueta="Celular del representante"
            valor={valor?.representante_celular}
            maximo={40}
            tipo="tel"
          />
          <Texto
            id="c-rep-mail"
            name="representante_correo"
            etiqueta="Correo del representante"
            valor={valor?.representante_correo}
            maximo={255}
            tipo="email"
          />
        </Grupo>
      )}

      <Grupo titulo="Otros datos">
        <Observaciones id="c-obs" valor={valor?.observaciones} />
      </Grupo>
    </Formulario>
  );
}

/** Un domicilio que suele ser el mismo que el real. */
function OtroDomicilio({
  nombre,
  titulo,
  valor,
  listas,
}: {
  nombre: 'fiscal' | 'avisos';
  titulo: string;
  valor?: DomicilioApi | null;
  listas: ListasApi;
}) {
  const [igual, setIgual] = useState(!valor);
  return (
    <Grupo titulo={titulo}>
      <div className="sm:col-span-full">
        <Marca name={`${nombre}_igual`} marcada={igual} alCambiar={setIgual}>
          Es el mismo que el domicilio real
        </Marca>
      </div>
      {!igual && <CamposDomicilio nombre={nombre} valor={valor} listas={listas} />}
    </Grupo>
  );
}
