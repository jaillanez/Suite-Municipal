'use client';

import { useId, useState } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';

import { Campo, Observaciones, REJILLA, Texto } from './Campos';

export interface ValoresContribuyente {
  documento: string;
  nombre: string;
  domicilio: string;
  celular: string;
  telefono: string;
  correo: string;
  representante: string;
  observaciones: string;
}

/** 11 números que no empiezan como el CUIT de una persona: es una empresa. */
function esEmpresa(documento: string): boolean {
  const n = documento.replace(/\D/g, '');
  return n.length === 11 && /^3[0-9]/.test(n);
}

export function CamposContribuyente({ valor }: { valor?: ValoresContribuyente }) {
  const id = useId();
  const [documento, setDocumento] = useState(valor?.documento ?? '');
  return (
    <div className={REJILLA}>
      <Campo id={`${id}-doc`} etiqueta="DNI o CUIT">
        <input
          id={`${id}-doc`}
          name="documento"
          value={documento}
          onChange={(e) => setDocumento(e.target.value)}
          required
          maxLength={20}
          inputMode="numeric"
          autoComplete="off"
          className={CLASE_CAMPO}
        />
      </Campo>
      <Texto id={`${id}-nom`} name="nombre" etiqueta="Apellido y nombre, o razón social" valor={valor?.nombre} maximo={200} />
      <p className="text-xs text-suave sm:col-span-2">Cargá al menos el celular o el correo.</p>
      <Texto id={`${id}-cel`} name="celular" etiqueta="Celular" valor={valor?.celular} maximo={40} tipo="tel" opcional />
      <Texto id={`${id}-mail`} name="correo" etiqueta="Correo" valor={valor?.correo} maximo={255} tipo="email" opcional />
      <Texto id={`${id}-tel`} name="telefono" etiqueta="Otro teléfono" valor={valor?.telefono} maximo={40} tipo="tel" opcional />
      <Texto id={`${id}-dom`} name="domicilio" etiqueta="Domicilio" valor={valor?.domicilio} maximo={200} opcional />
      {esEmpresa(documento) && (
        <Texto
          id={`${id}-rep`}
          name="representante"
          etiqueta="Representante de la empresa"
          valor={valor?.representante}
          maximo={200}
          opcional
          ancho
        />
      )}
      <Observaciones id={`${id}-obs`} valor={valor?.observaciones} />
    </div>
  );
}
