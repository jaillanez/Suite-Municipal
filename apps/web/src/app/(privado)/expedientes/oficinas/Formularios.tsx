'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { IntegranteApi, OficinaApi } from '@/lib/expedientes';

import { Accion } from '../../presupuesto/Accion';
import { actualizarIntegrante, actualizarOficina, agregarIntegrante, crearOficina, fijarNumeracion } from '../acciones';

export function NuevaOficina() {
  return (
    <Accion accion={crearOficina} ocultos={{}} texto="Agregar oficina" titulo="Agregar oficina" textoConfirmar="Agregar" variante="principal">
      <label htmlFor="o-codigo" className="mt-4 block text-sm font-medium">
        Código
      </label>
      <input
        id="o-codigo"
        name="codigo"
        required
        maxLength={12}
        pattern="[A-Za-z0-9]{2,12}"
        aria-describedby="o-codigo-ayuda"
        className={`${CLASE_CAMPO} max-w-40 uppercase`}
      />
      <p id="o-codigo-ayuda" className="mt-1 text-xs text-suave">
        De 2 a 12 letras o números, sin espacios (por ejemplo, MESA). No se puede cambiar después.
      </p>
      <label htmlFor="o-nombre" className="mt-4 block text-sm font-medium">
        Nombre
      </label>
      <input id="o-nombre" name="nombre" required minLength={3} maxLength={120} className={CLASE_CAMPO} />
      <CampoLetraOficina id="o-letra" />
    </Accion>
  );
}

export function EditarOficina({ oficina }: { oficina: OficinaApi }) {
  const id = `eo-${oficina.codigo}`;
  return (
    <Accion
      accion={actualizarOficina}
      ocultos={{ codigo: oficina.codigo }}
      texto="Editar"
      accesible={oficina.nombre}
      titulo={`Editar oficina ${oficina.codigo}`}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`${id}-nombre`} className="mt-4 block text-sm font-medium">
        Nombre
      </label>
      <input
        id={`${id}-nombre`}
        name="nombre"
        required
        minLength={3}
        maxLength={120}
        defaultValue={oficina.nombre}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${id}-activa`} className="mt-4 block text-sm font-medium">
        Estado
      </label>
      <select id={`${id}-activa`} name="activa" defaultValue={oficina.activa ? 'si' : 'no'} className={CLASE_CAMPO}>
        <option value="si">Activa</option>
        <option value="no">Inactiva (no recibe pases ni carátulas)</option>
      </select>
      <CampoLetraOficina id={`${id}-letra`} valor={oficina.letra} />
    </Accion>
  );
}

/** Letra del número de expediente: la carátula con número automático la toma de la oficina. */
function CampoLetraOficina({ id, valor }: { id: string; valor?: string | null }) {
  return (
    <>
      <label htmlFor={id} className="mt-4 block text-sm font-medium">
        Letra del expediente <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input
        id={id}
        name="letra"
        maxLength={6}
        pattern="[A-Za-zÑñ]{1,6}"
        defaultValue={valor ?? ''}
        aria-describedby={`${id}-ayuda`}
        className={`${CLASE_CAMPO} max-w-32 uppercase`}
      />
      <p id={`${id}-ayuda`} className="mt-1 text-xs text-suave">
        De 1 a 6 letras (por ejemplo, CONT o la «D» de 8192-D-2026). Los expedientes que inicia esta oficina salen con
        esta letra. Si la dejás vacía, se usa el código de la oficina. Cambiarla no cambia los ya registrados.
      </p>
    </>
  );
}

export function NuevoIntegrante({ oficinas }: { oficinas: OficinaApi[] }) {
  return (
    <Accion
      accion={agregarIntegrante}
      ocultos={{}}
      texto="Agregar persona"
      titulo="Agregar persona a una oficina"
      descripcion="La persona actúa por su oficina cuando ingresa con este correo. Una persona puede integrar varias oficinas."
      textoConfirmar="Agregar"
      variante="principal"
    >
      <label htmlFor="i-oficina" className="mt-4 block text-sm font-medium">
        Oficina
      </label>
      <select id="i-oficina" name="oficina_codigo" required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí una oficina
        </option>
        {oficinas
          .filter((o) => o.activa)
          .map((o) => (
            <option key={o.codigo} value={o.codigo}>
              {o.nombre}
            </option>
          ))}
      </select>
      <label htmlFor="i-nombre" className="mt-4 block text-sm font-medium">
        Nombre y apellido
      </label>
      <input id="i-nombre" name="nombre" required minLength={3} maxLength={160} className={CLASE_CAMPO} />
      <label htmlFor="i-email" className="mt-4 block text-sm font-medium">
        Correo con el que ingresa
      </label>
      <input id="i-email" name="email" type="email" required maxLength={254} className={CLASE_CAMPO} />
    </Accion>
  );
}

export function EditarIntegrante({ integrante }: { integrante: IntegranteApi }) {
  const id = `ei-${integrante.id}`;
  return (
    <Accion
      accion={actualizarIntegrante}
      ocultos={{ id: integrante.id }}
      texto="Editar"
      accesible={integrante.nombre}
      titulo="Editar integrante"
      descripcion={integrante.email}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`${id}-nombre`} className="mt-4 block text-sm font-medium">
        Nombre y apellido
      </label>
      <input
        id={`${id}-nombre`}
        name="nombre"
        required
        minLength={3}
        maxLength={160}
        defaultValue={integrante.nombre}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`${id}-activo`} className="mt-4 block text-sm font-medium">
        Estado
      </label>
      <select id={`${id}-activo`} name="activo" defaultValue={integrante.activo ? 'si' : 'no'} className={CLASE_CAMPO}>
        <option value="si">Integra la oficina</option>
        <option value="no">Ya no integra la oficina</option>
      </select>
    </Accion>
  );
}

export function EditarNumeracion({ anio, proximo }: { anio: number; proximo: number }) {
  return (
    <Accion
      accion={fijarNumeracion}
      ocultos={{ anio: String(anio) }}
      texto="Cambiar"
      accesible={`el próximo número de expediente de ${anio}`}
      titulo={`Próximo número de expediente (${anio})`}
      descripcion="Solo para el cambio de sistema: si el sistema anterior ya numeró expedientes este año, poné el que sigue (por ejemplo, 8193). No puede ser menor que un número que este sistema ya dio."
      textoConfirmar="Guardar"
    >
      <label htmlFor="n-proximo" className="mt-4 block text-sm font-medium">
        Próximo número
      </label>
      <input
        id="n-proximo"
        name="proximo"
        inputMode="numeric"
        pattern="\d{1,7}"
        required
        defaultValue={proximo}
        className={`${CLASE_CAMPO} max-w-40`}
      />
    </Accion>
  );
}
