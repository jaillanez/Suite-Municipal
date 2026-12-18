'use client';

import { useState } from 'react';

import { Dictado } from '@/components/Dictado';
import { CampoConSugerencia } from '@/components/CampoConSugerencia';
import { EditorNota, type ModeloParaEditor } from '@/components/EditorNota';
import { SelectorArchivos } from '@/components/SelectorArchivos';
import { rellenarModelo, type ValoresModelo } from '@/lib/asistente';
import { CLASE_CAMPO } from '@/components/Modal';
import type { DetalleExpedienteApi, FirmaApi, OficinaApi, TipoTramiteApi } from '@/lib/expedientes';

import { Accion } from '../../presupuesto/Accion';
import {
  agregarActuacion,
  anularPase,
  archivar,
  asignarTipo,
  darPase,
  desarchivar,
  devolver,
  recibir,
} from '../acciones';
import { RedactarConIA } from './Asistente';
import { CampoFirma } from './CampoFirma';

interface Props {
  detalle: DetalleExpedienteApi;
  oficinas: OficinaApi[];
  limites: { maxArchivos: number; maxMb: number; totalMb: number; tipos: string[] };
  /** Principales (recibir, actuación, pase) o secundarias (archivar, anular pase, desarchivar). */
  parte?: 'principal' | 'secundaria';
  /** Oficina y providencia que sugiere el asistente para el pase (la persona puede cambiarlas). */
  paseSugerido?: { oficina: string; texto: string } | null;
  /** Qué botón se destaca: la actuación (por defecto), el pase, la aprobación, o ninguno (hay otra
   * acción principal). */
  destacar?: 'actuacion' | 'pase' | 'aprobacion' | null;
  /** Tipos de trámite activos, para darle tipo a un expediente que no tiene. */
  tipos?: TipoTramiteApi[];
  /** Clave de firma de la persona: si tiene, cada acción ofrece firmar. */
  firma?: FirmaApi;
  /** Si el asistente de IA está disponible para esta persona (ofrece redactar el texto). */
  ia?: boolean;
  /** Nombre concreto de la actuación que sigue según el circuito (por ejemplo, «Agregar la nota
   * inicial»). Sin dato, «Agregar actuación». */
  textoActuacion?: string;
  /** Textos sugeridos en gris (modelos de Configuración): el de la actuación ya completo; el del
   * pase, con sus datos, porque la oficina de destino la elige la persona. */
  modelos?: {
    actuacion: string;
    pase: string;
    valores: ValoresModelo;
    notas?: ModeloParaEditor[];
    sugerido?: { clave: string; motivo: string } | null;
  };
}

/** Botones del expediente. Solo se muestran los que la API dice que corresponden; la API vuelve a
 * controlar cada acción. */
export function AccionesExpediente({
  detalle,
  oficinas,
  limites,
  parte = 'principal',
  paseSugerido,
  destacar = 'actuacion',
  ia = false,
  textoActuacion,
  modelos,
  tipos = [],
  firma,
}: Props) {
  const { expediente: e, acciones, pase_pendiente: pase, flujo } = detalle;
  const ocultos = { id: e.id };
  // Con flujo, el pase va solo a la oficina que sigue y cuando está todo lo que pide el paso. Si
  // hay una decisión, cada camino listo es una opción («Sí → Compras»); el valor lleva el paso.
  const caminos = flujo?.caminos ?? [];
  const destinos: OficinaApi[] =
    flujo && caminos.length > 0
      ? caminos
          .filter((c) => c.listo && c.oficina && c.paso !== null)
          .map((c) => {
            const of = oficinas.find((o) => o.codigo === c.oficina);
            return {
              ...(of ?? { codigo: c.oficina!, nombre: c.oficina!, activa: true }),
              codigo: `${c.oficina}|${c.paso}`,
              nombre: `${c.respuestas} → ${of?.nombre ?? c.oficina}`,
            } as OficinaApi;
          })
      : flujo
        ? oficinas.filter((o) => flujo.listo_para_pasar && o.codigo === flujo.siguiente)
        : oficinas.filter((o) => o.activa && o.codigo !== e.oficina_actual);
  const proximo = e.ultimo_folio + 1;
  const principal = parte === 'principal';
  const hay = principal
    ? acciones.actuar || acciones.recibir
    : acciones.actuar || acciones.anular_pase || acciones.desarchivar || (acciones.asignar_tipo && tipos.length > 0);
  if (!hay) return null;
  const nombreDe = (codigo: string) => oficinas.find((o) => o.codigo === codigo)?.nombre ?? codigo;
  const sugerida = flujo
    ? destinos.length === 1 && destinos[0]
      ? { oficina: destinos[0].codigo, texto: '' }
      : null
    : paseSugerido && destinos.some((o) => o.codigo === paseSugerido.oficina)
      ? paseSugerido
      : null;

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
            <p className="mt-4 block text-sm font-medium">Texto</p>
            <EditorNota
              id="a-texto"
              name="texto"
              etiqueta="Texto"
              sugerencia={modelos?.actuacion ?? ''}
              modelos={modelos?.notas}
              sugerido={modelos?.sugerido}
            />
            <p className="mt-1 text-xs text-suave">
              El membrete, el lugar y la fecha y la firma los agrega el sistema al bajar la nota en PDF o Word.
            </p>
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
            <CampoFirma firma={firma} id="a-firma" />
          </Accion>
          {flujo?.falta_aprobacion_aqui && (
            <Accion
              accion={agregarActuacion}
              ocultos={{ ...ocultos, aprobacion: 'si' }}
              texto="Registrar la aprobación"
              titulo={`Registrar la aprobación de ${nombreDe(e.oficina_actual)}`}
              descripcion={`Queda como el OK de ${nombreDe(e.oficina_actual)} en el expediente; el recorrido lo pide para seguir. Empieza en la foja ${proximo}.`}
              textoConfirmar="Registrar la aprobación"
              variante={destacar === 'aprobacion' ? 'principal' : 'secundario'}
            >
              <label htmlFor="ap-texto" className="mt-4 block text-sm font-medium">
                Texto de la aprobación
              </label>
              <textarea
                id="ap-texto"
                name="texto"
                required
                minLength={3}
                maxLength={4000}
                rows={4}
                placeholder="Por ejemplo: Apruébase lo solicitado. Siga su trámite."
                className={CLASE_CAMPO}
              />
              <Dictado campo="ap-texto" etiqueta="el texto" />
              <label htmlFor="ap-fojas" className="mt-4 block text-sm font-medium">
                Fojas que ocupa
              </label>
              <input
                id="ap-fojas"
                name="fojas"
                inputMode="numeric"
                pattern="\d{1,3}"
                required
                defaultValue="1"
                className={`${CLASE_CAMPO} max-w-32`}
              />
              <CampoFirma firma={firma} id="ap-firma" />
            </Accion>
          )}
          {destinos.length > 0 && (
          <Accion
            accion={darPase}
            ocultos={ocultos}
            texto={sugerida ? `Dar pase a ${nombreDe(sugerida.oficina)}` : 'Dar pase'}
            titulo="Dar pase a otra oficina"
            descripcion={`La providencia de pase empieza en la foja ${proximo}. El expediente queda en pase hasta que la oficina de destino lo reciba.`}
            textoConfirmar="Dar pase"
            variante={destacar === 'pase' ? 'principal' : 'secundario'}
          >
            <DestinoYProvidencia
              destinos={destinos}
              sugerida={sugerida?.oficina ?? null}
              modelos={modelos}
              etiqueta={caminos.length > 0 ? 'Respuesta de la decisión y oficina' : 'Pasar a'}
            />
            {caminos.length > 0 && (
              <p className="mt-1 text-xs text-suave">
                El recorrido de {flujo?.tipo_nombre} tiene una decisión: elegí la respuesta y el pase va a la oficina
                de esa rama.
                {caminos.some((c) => !c.listo) && ' Las ramas que todavía no cumplen lo que piden no aparecen.'}
              </p>
            )}
            {sugerida && (
              <p className="mt-1 text-xs text-suave">
                {flujo
                  ? `La oficina sale del recorrido del trámite ${flujo.tipo_nombre}. Para volver a una oficina anterior, usá «Devolver».`
                  : 'La oficina sugerida sale del circuito de la compra. Revisala y cambiala si hace falta.'}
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
            <CampoFirma firma={firma} id="p-firma" />
          </Accion>
          )}
          {acciones.devolver && flujo && (
            <Accion
              accion={devolver}
              ocultos={ocultos}
              texto="Devolver"
              titulo="Devolver a una oficina anterior"
              descripcion={`Para que corrijan o completen algo. El motivo queda en el expediente, empieza en la foja ${proximo}.`}
              textoConfirmar="Devolver"
            >
              <label htmlFor="d-destino" className="mt-4 block text-sm font-medium">
                Devolver a
              </label>
              <select id="d-destino" name="hacia_oficina" required defaultValue={flujo.devolver_a[0]} className={CLASE_CAMPO}>
                {flujo.devolver_a.map((codigo) => (
                  <option key={codigo} value={codigo}>
                    {nombreDe(codigo)}
                  </option>
                ))}
              </select>
              <label htmlFor="d-motivo" className="mt-4 block text-sm font-medium">
                Motivo
              </label>
              <textarea
                id="d-motivo"
                name="motivo"
                required
                minLength={5}
                maxLength={4000}
                rows={4}
                placeholder="Por ejemplo: Falta la firma del secretario en la nota de pedido."
                className={CLASE_CAMPO}
              />
              <Dictado campo="d-motivo" etiqueta="el motivo" />
              <label htmlFor="d-fojas" className="mt-4 block text-sm font-medium">
                Fojas que ocupa
              </label>
              <input
                id="d-fojas"
                name="fojas"
                inputMode="numeric"
                pattern="\d{1,3}"
                required
                defaultValue="1"
                className={`${CLASE_CAMPO} max-w-32`}
              />
              <CampoFirma firma={firma} id="d-firma" />
            </Accion>
          )}
        </>
      )}
      {!principal && acciones.asignar_tipo && tipos.length > 0 && (
        <Accion
          accion={asignarTipo}
          ocultos={ocultos}
          texto="Elegir tipo de trámite"
          titulo={`Tipo de trámite del expediente ${e.identificacion}`}
          descripcion="Desde ahora el expediente sigue el recorrido de oficinas de ese trámite y el pase no sale si falta algo. El tipo no se puede cambiar después."
          textoConfirmar="Guardar"
        >
          <label htmlFor="t-tipo" className="mt-4 block text-sm font-medium">
            Tipo de trámite
          </label>
          <select id="t-tipo" name="tipo" required defaultValue="" className={CLASE_CAMPO}>
            <option value="" disabled>
              Elegí un tipo
            </option>
            {tipos.map((t) => (
              <option key={t.codigo} value={t.codigo}>
                {t.nombre}
              </option>
            ))}
          </select>
        </Accion>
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
          >
            <CampoFirma firma={firma} id="ar-firma" />
          </Accion>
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
        >
          <CampoFirma firma={firma} id="de-firma" />
        </Accion>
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
  etiqueta = 'Pasar a',
}: {
  destinos: OficinaApi[];
  sugerida: string | null;
  modelos?: Props['modelos'];
  etiqueta?: string;
}) {
  const [destino, setDestino] = useState(sugerida ?? '');
  // Con una decisión, la opción dice «respuesta → oficina»: para el texto, solo la oficina.
  const nombre = destinos.find((o) => o.codigo === destino)?.nombre.split(' → ').at(-1) ?? '';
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
        {etiqueta}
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
