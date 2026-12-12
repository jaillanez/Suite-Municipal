'use client';

import { CampoClave } from '@/components/CampoClave';

import { Accion } from '../../presupuesto/Accion';
import { blanquearClaveFirma, fijarFirmaObligatoria, guardarClaveFirma } from '../acciones';

/** Crear o cambiar la clave de firma propia. Para cambiarla pide la actual. */
export function ClaveFirma({ tiene }: { tiene: boolean }) {
  return (
    <Accion
      accion={guardarClaveFirma}
      ocultos={{}}
      texto={tiene ? 'Cambiar mi clave de firma' : 'Crear mi clave de firma'}
      titulo={tiene ? 'Cambiar mi clave de firma' : 'Crear mi clave de firma'}
      descripcion="Es distinta de la clave con la que ingresás. Al menos 6 caracteres. No la compartas: lo que se firma con ella queda a tu nombre."
      textoConfirmar="Guardar"
      variante="principal"
    >
      {tiene && (
        <>
          <label htmlFor="f-actual" className="mt-4 block text-sm font-medium">
            Clave de firma actual
          </label>
          <CampoClave id="f-actual" name="actual" required autoComplete="current-password" />
        </>
      )}
      <label htmlFor="f-nueva" className="mt-4 block text-sm font-medium">
        {tiene ? 'Clave de firma nueva' : 'Clave de firma'}
      </label>
      <CampoClave id="f-nueva" name="nueva" required minLength={6} autoComplete="new-password" />
      <label htmlFor="f-repetida" className="mt-4 block text-sm font-medium">
        Repetila
      </label>
      <CampoClave id="f-repetida" name="repetida" required minLength={6} autoComplete="new-password" />
    </Accion>
  );
}

export function FirmaObligatoria({ obligatoria }: { obligatoria: boolean }) {
  return (
    <Accion
      accion={fijarFirmaObligatoria}
      ocultos={{ obligatoria: obligatoria ? 'no' : 'si' }}
      texto={obligatoria ? 'Hacer la firma opcional' : 'Hacer la firma obligatoria'}
      titulo={obligatoria ? 'Hacer la firma opcional' : 'Hacer la firma obligatoria'}
      descripcion={
        obligatoria
          ? 'Las actuaciones se podrán agregar sin firmar.'
          : 'Desde ese momento nadie podrá agregar actuaciones, pases, devoluciones ni archivos sin su clave de firma. Conviene activarlo cuando todas las personas ya crearon la suya.'
      }
      textoConfirmar="Confirmar"
    />
  );
}

export function Blanquear({ actor, nombre }: { actor: string; nombre: string }) {
  return (
    <Accion
      accion={blanquearClaveFirma}
      ocultos={{ actor }}
      texto="Borrar clave"
      accesible={`de ${nombre}`}
      titulo={`Borrar la clave de firma de ${nombre}`}
      descripcion="Para quien olvidó su clave o la tiene bloqueada. La persona tiene que crear una nueva antes de volver a firmar. Lo ya firmado no cambia."
      textoConfirmar="Borrar clave"
      variante="peligro"
    />
  );
}
