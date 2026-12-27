import type { Metadata } from 'next';
import Link from 'next/link';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/lib/clases';
import type { EjercicioDdjjApi } from '@/lib/declaraciones';
import { fechaCalendario } from '@/lib/fechas';

import { Accion } from '../../../presupuesto/Accion';
import { guardarEjercicio } from '../acciones';
import { inicioDdjj } from '../datos';
import { porInternet } from '../porInternet';

export const metadata: Metadata = { title: 'Configuración de DDJJ · Comercio' };

export default async function ConfiguracionDdjj() {
  const inicio = await inicioDdjj();
  if (!inicio.ok) {
    return (
      <p role="alert" className="rounded-md border border-borde bg-white p-4 text-sm">
        {inicio.mensaje}
      </p>
    );
  }
  const { ejercicios } = inicio.datos;
  return (
    <div className="space-y-4">
      <Link href="/comercio/ddjj" className="text-sm text-marca-700 underline">
        Volver a las declaraciones
      </Link>
      <div className="flex items-center justify-between gap-3">
        <h2 className="font-semibold">Años</h2>
        <Accion
          accion={guardarEjercicio}
          ocultos={{}}
          texto="Agregar un año"
          titulo="Agregar un año"
          textoConfirmar="Guardar"
        >
          <label className="mt-3 block text-sm font-medium">
            Año
            <input name="anio" inputMode="numeric" maxLength={4} required className={CLASE_CAMPO} />
          </label>
          <Campos />
        </Accion>
      </div>
      <div className="overflow-x-auto rounded-md border border-borde bg-white">
        <table className="w-full text-sm">
          <thead className="bg-fondo text-left text-suave">
            <tr>
              <th className="px-3 py-2 font-medium">Año</th>
              <th className="px-3 py-2 font-medium">Vence el</th>
              <th className="px-3 py-2 font-medium">Por internet</th>
              <th className="px-3 py-2 font-medium">Importes</th>
              <th className="px-3 py-2 font-medium">DDJJ de IVA</th>
              <th className="px-3 py-2">
                <span className="sr-only">Cambiar</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {ejercicios.map((e) => (
              <tr key={e.anio} className="border-t border-borde">
                <td className="px-3 py-2 font-medium">{e.anio}</td>
                <td className="px-3 py-2">{fechaCalendario(e.vence_el)}</td>
                <td className="px-3 py-2">{porInternet(e)}</td>
                <td className="px-3 py-2">{e.sin_iva ? 'Sin IVA' : 'Con IVA'}</td>
                <td className="px-3 py-2">{e.iva_obligatoria ? 'Obligatoria' : 'Opcional'}</td>
                <td className="w-px px-3 py-2">
                  <Accion
                    accion={guardarEjercicio}
                    ocultos={{ anio: String(e.anio) }}
                    texto="Cambiar"
                    accesible={String(e.anio)}
                    titulo={`Declaración jurada ${e.anio}`}
                    textoConfirmar="Guardar"
                  >
                    <Campos e={e} />
                  </Accion>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Campos({ e }: { e?: EjercicioDdjjApi }) {
  const id = `vence-${e?.anio ?? 'nuevo'}`;
  return (
    <>
      <div className="mt-3">
        <label htmlFor={id} className="text-sm font-medium">
          Vence el
        </label>
        <CampoFecha id={id} name="vence_el" defaultValue={e?.vence_el} required />
      </div>
      <label className="mt-3 block text-sm font-medium">
        Los importes se declaran
        <select name="sin_iva" defaultValue={e && !e.sin_iva ? 'no' : 'si'} className={CLASE_CAMPO}>
          <option value="si">Sin IVA</option>
          <option value="no">Con IVA</option>
        </select>
      </label>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" name="iva_obligatoria" defaultChecked={e?.iva_obligatoria} />
        Pedir la DDJJ de IVA de diciembre
      </label>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" name="abierta" defaultChecked={e?.abierta} />
        Los comercios pueden presentarla por internet
      </label>
      <div className="mt-3">
        <label htmlFor={`abre-${id}`} className="text-sm font-medium">
          Desde el
        </label>
        <CampoFecha id={`abre-${id}`} name="abre_el" defaultValue={e?.abre_el} required />
      </div>
    </>
  );
}
