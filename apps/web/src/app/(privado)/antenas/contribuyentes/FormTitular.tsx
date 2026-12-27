import type { TitularApi } from '@/lib/antenas';
import { CLASE_CAMPO } from '@/lib/clases';

import { Accion } from '../../presupuesto/Accion';
import { crearTitular, editarTitular } from '../acciones';

const CAMPO = `${CLASE_CAMPO} font-normal`;

export function FormTitular({ titular: t }: { titular?: TitularApi }) {
  return (
    <Accion
      accion={t ? editarTitular : crearTitular}
      ocultos={t ? { id: t.id } : {}}
      texto={t ? 'Corregir datos' : 'Agregar contribuyente'}
      titulo={t ? 'Corregir datos del contribuyente' : 'Agregar contribuyente'}
      textoConfirmar="Guardar"
      ancho="40rem"
    >
      <div className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
        <label className="font-medium">
          CUIT
          <input name="cuit" required inputMode="numeric" maxLength={13} defaultValue={t?.cuit} className={CAMPO} />
        </label>
        <label className="font-medium">
          Nombre o razón social
          <input name="nombre" required minLength={3} maxLength={200} defaultValue={t?.nombre} className={CAMPO} />
        </label>
        <label className="font-medium sm:col-span-2">
          Domicilio
          <input name="domicilio" maxLength={300} defaultValue={t?.domicilio} className={CAMPO} />
        </label>
        <label className="font-medium">
          Correo
          <input name="correo" type="email" maxLength={255} defaultValue={t?.correo} className={CAMPO} />
        </label>
        <label className="font-medium">
          Teléfono
          <input name="telefono" type="tel" maxLength={40} defaultValue={t?.telefono} className={CAMPO} />
        </label>
        <label className="font-medium sm:col-span-2">
          Persona de contacto
          <input name="contacto" maxLength={200} defaultValue={t?.contacto} className={CAMPO} />
        </label>
      </div>
    </Accion>
  );
}
