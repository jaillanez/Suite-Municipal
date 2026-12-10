'use client';

import { useState } from 'react';

import { Dictado } from '@/components/Dictado';
import { CampoConSugerencia } from '@/components/CampoConSugerencia';
import { SelectorArchivos } from '@/components/SelectorArchivos';
import { rellenarModelo, type ValoresModelo } from '@/lib/asistente';
import { CLASE_CAMPO } from '@/components/Modal';
import type { DetalleExpedienteApi, OficinaApi } from '@/lib/expedientes';

import { Accion } from '../../presupuesto/Accion';
import { agregarActuacion, anularPase, archivar, darPase, desarchivar, recibir } from '../acciones';
import { RedactarConIA } from './Asistente';

interface Props {
  detalle: DetalleExpedienteApi;
  oficinas: OficinaApi[];
  limites: { maxArchivos: number; maxMb: number; totalMb: number; tipos: string[] };
  /** Principales (recibir, actuación, pase) o secundarias (archivar, anular pase, desarchivar). */
  parte?: 'principal' | 'secundaria';
  /** Oficina y providencia que sugiere el asistente para el pase (la persona puede cambiarlas). */
  paseSugerido?: { oficina: string; texto: string } | null;
  /** Qué botón se destaca: la actuación (por defecto), el pase, o ninguno (hay otra acción principal). */
  destacar?: 'actuacion' | 'pase' | null;
  /** Si el asistente de IA está disponible para esta persona (ofrece redactar el texto). */
  ia?: boolean;
  /** Nombre concreto de la actuación que sigue según el circuito (por ejemplo, «Agregar la nota
   * inicial»). Sin dato, «Agregar actuación». */
  textoActuacion?: string;
  /** Textos sugeridos en gris (modelos de Configuración): el de la actuación ya completo; el del
   * pase, con sus datos, porque la oficina de destino la elige la persona. */
  modelos?: { actuacion: string; pase: string; valores: ValoresModelo };
}

/** Botones del expediente. Solo se muestran los que la API dice que corresponden; la API vuelve a
 * controlar cada acción. */
export function AccionesExpediente({ detalle, oficinas, limites, parte = 'principal', paseSugerido, destacar = 'actuacion', ia = false, textoActuacion, modelos }: Props) {
  const { expediente: e, acciones, pase_pendiente: pase } = detalle;
  const ocultos = { id: e.id };
  const destinos = oficinas.filter((o) => o.activa && o.codigo !== e.oficina_actual);
  const proximo = e.ultimo_folio + 1;
  const principal = parte === 'principal';
  const hay = principal
    ? acciones.actuar || acciones.recibir
    : acciones.actuar || acciones.anular_pase || acciones.desarchivar;
  if (!hay) return null;
  const nombreDe = (codigo: string) => oficinas.find((o) => o.codigo === codigo)?.nombre ?? codigo;
  const sugerida = paseSugerido && destinos.some((o) => o.codigo === paseSugerido.oficina) ? paseSugerido : null;

  return (
    <div className="flex flex-wrap gap-2">
      {principal && acciones.recibir && pase && (
        <Accion
          accion={recibir}
          ocultos={{ ...ocultos, pase: pase.id }}
          texto="Recibir expediente"
          titulo={`Recibir el expediente ${e.identificacion}`}
          descripcion="Confirmás que el expediente llegó a tu oficina. Desde ese momento tu oficina puede actuar."
          textoConfirmar="Confirmar recepción"
          variante="exito"
        />
      )}
      {principal && acciones.actuar && (
        <>
          <Accion
            accion={agregarActuacion}
            ocultos={ocultos}
            texto={textoActuacion ?? 'Agregar actuación'}
            titulo={textoActuacion ?? 'Agregar actuación'}
            descripcion={`Una nota, informe, dictamen o documento. Empieza en la foja ${proximo}.`}
            textoConfirmar="Agregar"
            variante={destacar === 'actuacion' ? 'principal' : 'secundario'}
          >
            <label htmlFor="a-texto" className="mt-4 block text-sm font-medium">
              Texto
            </label>
            <CampoConSugerencia
              id="a-texto"
              name="texto"
              required
              minLength={3}
              maxLength={4000}
              rows={6}
              sugerencia={modelos?.actuacion ?? ''}
            />
            <Dictado campo="a-texto" etiqueta="el texto" />
            {ia && <RedactarConIA expediente={e.id} tipo="actuacion" campo="a-texto" />}
            <label htmlFor="a-fojas" className="mt-4 block text-sm font-medium">
              Fojas que ocupa
            </label>
            <input
              id="a-fojas"
              name="fojas"
              inputMode="numeric"
              pattern="\d{1,3}"
              required
              defaultValue="1"
              className={`${CLASE_CAMPO} max-w-32`}
            />
            <p className="mt-4 block text-sm font-medium">
              Archivos o fotos <span className="font-normal text-suave">(opcional)</span>
            </p>
            <SelectorArchivos
              id="a-archivos"
              nombre="archivos"
              aceptar=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
              ayuda={`${limites.tipos.join(', ')}. Hasta ${limites.maxArchivos} archivos de ${limites.maxMb} MB cada uno y ${limites.totalMb} MB entre todos. Una vez agregada, la actuación no se puede modificar.`}
            />
          </Accion>
          <Accion
            accion={darPase}
            ocultos={ocultos}
            texto={sugerida ? `Dar pase a ${nombreDe(sugerida.oficina)}` : 'Dar pase'}
            titulo="Dar pase a otra oficina"
            descripcion={`La providencia de pase empieza en la foja ${proximo}. El expediente queda en pase hasta que la oficina de destino lo reciba.`}
            textoConfirmar="Dar pase"
            variante={destacar === 'pase' ? 'principal' : 'secundario'}
          >
            <DestinoYProvidencia destinos={destinos} sugerida={sugerida?.oficina ?? null} modelos={modelos} />
            {sugerida && (
              <p className="mt-1 text-xs text-suave">
                La oficina sugerida sale del circuito de la compra. Revisala y cambiala si hace falta.
              </p>
            )}
            <Dictado campo="p-texto" etiqueta="la providencia" />
            {ia && <RedactarConIA expediente={e.id} tipo="pase" campo="p-texto" campoDestino="p-destino" />}
            <label htmlFor="p-fojas" className="mt-4 block text-sm font-medium">
              Fojas que ocupa
            </label>
            <input
              id="p-fojas"
              name="fojas"
              inputMode="numeric"
              pattern="\d{1,3}"
              required
              defaultValue="1"
              className={`${CLASE_CAMPO} max-w-32`}
            />
          </Accion>
        </>
      )}
      {!principal && acciones.actuar && (
        <>
          <Accion
            accion={archivar}
            ocultos={ocultos}
            texto="Archivar"
            titulo={`Archivar el expediente ${e.identificacion}`}
            descripcion="El expediente deja de estar en trámite. Solo Mesa de Entradas puede desarchivarlo."
            observacion="obligatoria"
            etiquetaObservacion="Motivo"
            textoConfirmar="Archivar"
            variante="peligro"
          />
        </>
      )}
      {!principal && acciones.anular_pase && pase && (
        <Accion
          accion={anularPase}
          ocultos={{ ...ocultos, pase: pase.id }}
          texto="Anular pase"
          titulo="Anular el pase pendiente"
          descripcion="Para un pase equivocado que nadie recibió. El expediente vuelve a la oficina que lo pasó; la providencia queda en el expediente con su foja."
          observacion="obligatoria"
          etiquetaObservacion="Motivo"
          textoConfirmar="Anular pase"
          variante="peligro"
        />
      )}
      {!principal && acciones.desarchivar && (
        <Accion
          accion={desarchivar}
          ocultos={ocultos}
          texto="Desarchivar"
          titulo={`Desarchivar el expediente ${e.identificacion}`}
          descripcion="El expediente vuelve a la última oficina que lo tuvo."
          observacion="obligatoria"
          etiquetaObservacion="Motivo"
          textoConfirmar="Desarchivar"
        />
      )}
    </div>
  );
}

/** Oficina de destino y providencia del pase. El texto sugerido en gris se arma con la oficina
 * elegida; el motivo del circuito solo va si es la oficina que sugiere el circuito. */
function DestinoYProvidencia({
  destinos,
  sugerida,
  modelos,
}: {
  destinos: OficinaApi[];
  sugerida: string | null;
  modelos?: Props['modelos'];
}) {
  const [destino, setDestino] = useState(sugerida ?? '');
  const nombre = destinos.find((o) => o.codigo === destino)?.nombre ?? '';
  const texto =
    modelos && destino
      ? rellenarModelo(modelos.pase, {
          ...modelos.valores,
          oficina_destino: nombre,
          motivo: destino === sugerida ? modelos.valores.motivo : '',
        })
      : '';
  return (
    <>
      <label htmlFor="p-destino" className="mt-4 block text-sm font-medium">
        Pasar a
      </label>
      <select
        id="p-destino"
        name="hacia_oficina"
        required
        value={destino}
        onChange={(ev) => setDestino(ev.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="" disabled>
          Elegí una oficina
        </option>
        {destinos.map((o) => (
          <option key={o.codigo} value={o.codigo}>
            {o.nombre}
          </option>
        ))}
      </select>
      <label htmlFor="p-texto" className="mt-4 block text-sm font-medium">
        Providencia
      </label>
      <CampoConSugerencia
        id="p-texto"
        name="texto"
        required
        minLength={5}
        maxLength={4000}
        rows={4}
        sugerencia={texto}
        placeholder="Por ejemplo: Pasen las presentes actuaciones a Contaduría para su imputación."
      />
    </>
  );
}
