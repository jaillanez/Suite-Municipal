'use client';

import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';

import { CampoFechaHora } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import type { CotizacionApi, InvitableApi, InvitadoApi, PedidoApi } from '@/lib/compras';
import { paraCampoFechaHora } from '@/lib/fechas';

import { Accion } from '../../../presupuesto/Accion';
import { anotarNoCotiza, generarEnlace, mandarPorCorreo, pedirPrecios, quitarInvitado } from '../../acciones';

function Opciones({ lista }: { lista: InvitableApi[] }) {
  return (
    <ul className="mt-2 max-h-64 space-y-2 overflow-y-auto">
      {lista.map((p) => (
        <li key={p.id}>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" name="proveedor" value={p.id} className="mt-1" />
            <span>
              {p.razon_social}
              {p.nombre_fantasia && <span className="text-suave"> ({p.nombre_fantasia})</span>}
              {p.avisos.map((a) => (
                <span key={a} className="block text-xs text-amber-900">
                  ⚠ {a}
                </span>
              ))}
            </span>
          </label>
        </li>
      ))}
    </ul>
  );
}

export function PedirPrecios({ pedido, cotizacion }: { pedido: PedidoApi; cotizacion: CotizacionApi }) {
  const { solicitud, invitables } = cotizacion;
  const delRubro = invitables.filter((p) => p.del_rubro);
  const otros = invitables.filter((p) => !p.del_rubro);
  return (
    <Accion
      accion={pedirPrecios}
      ocultos={{ pedido: pedido.id }}
      texto={solicitud ? 'Cambiar plazo o invitar a más' : 'Pedir precios'}
      titulo={`Pedir precios para el pedido n.º ${pedido.numero}/${pedido.anio}`}
      textoConfirmar="Guardar"
      variante={solicitud ? 'secundario' : 'principal'}
      ancho="44rem"
    >
      <label htmlFor="co-cierre" className="mt-4 block text-sm font-medium">
        Se reciben presupuestos hasta
      </label>
      <CampoFechaHora
        id="co-cierre"
        name="cierre"
        required
        defaultValue={solicitud ? paraCampoFechaHora(solicitud.cierre_en) : ''}
        className={`${CLASE_CAMPO} max-w-64`}
      />
      <p className="mt-1 text-xs text-suave">Hasta ese momento no se puede adjudicar.</p>
      <label htmlFor="co-cond" className="mt-4 block text-sm font-medium">
        Condiciones para los proveedores <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea
        id="co-cond"
        name="condiciones"
        maxLength={2000}
        rows={3}
        defaultValue={solicitud?.condiciones}
        placeholder="Por ejemplo: precio final con IVA y flete incluidos."
        className={CLASE_CAMPO}
      />
      <fieldset className="mt-4 border-t border-borde pt-1">
        <legend className="pr-2 text-sm font-semibold">
          {pedido.rubro ? `Proveedores inscriptos en ${pedido.rubro}` : 'Proveedores inscriptos'}
        </legend>
        {pedido.rubro ? (
          delRubro.length > 0 ? (
            <Opciones lista={delRubro} />
          ) : (
            <p className="mt-1 text-sm text-suave">No quedan proveedores de este rubro para invitar.</p>
          )
        ) : otros.length > 0 ? (
          <Opciones lista={otros} />
        ) : (
          <p className="mt-1 text-sm text-suave">No quedan proveedores inscriptos para invitar.</p>
        )}
        {pedido.rubro && otros.length > 0 && (
          <details className="mt-3">
            <summary className="cursor-pointer text-sm text-marca-700">
              Proveedores de otros rubros ({otros.length})
            </summary>
            <Opciones lista={otros} />
          </details>
        )}
      </fieldset>
    </Accion>
  );
}

/** Genera el enlace personal y lo muestra una sola vez para copiarlo. */
export function CopiarEnlace({ pedido, invitado }: { pedido: string; invitado: InvitadoApi }) {
  const [abierto, setAbierto] = useState(false);
  const [enlace, setEnlace] = useState('');
  const [error, setError] = useState('');
  const [copiado, setCopiado] = useState(false);
  const [generando, iniciar] = useTransition();
  const router = useRouter();
  const id = `en-${invitado.id}`;

  function cerrar() {
    setAbierto(false);
    if (enlace) router.refresh();
    setEnlace('');
    setError('');
    setCopiado(false);
  }

  function generar() {
    setError('');
    iniciar(async () => {
      const r = await generarEnlace(pedido, invitado.id);
      if (r.ok) setEnlace(r.enlace);
      else setError(r.mensaje);
    });
  }

  async function copiar() {
    try {
      await navigator.clipboard.writeText(enlace);
      setCopiado(true);
    } catch {
      setError('No se pudo copiar solo: seleccioná el enlace y copialo a mano.');
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className="rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo"
      >
        Enlace<span className="sr-only"> para {invitado.proveedor_nombre}</span>
      </button>
      <Modal abierto={abierto} alCerrar={cerrar} idTitulo={`t-${id}`} titulo={`Enlace para ${invitado.proveedor_nombre}`}>
        <p className="mt-2 text-sm text-suave">
          Con este enlace el proveedor carga sus precios sin usuario ni contraseña. Es personal: mandáselo solo a él. Se
          muestra una sola vez{invitado.enlace_en && ' y el que ya tenía deja de funcionar'}.
        </p>
        {enlace && (
          <>
            <label htmlFor={id} className="mt-4 block text-sm font-medium">
              Enlace personal
            </label>
            <input id={id} readOnly value={enlace} onFocus={(e) => e.currentTarget.select()} className={CLASE_CAMPO} />
          </>
        )}
        {copiado && (
          <p role="status" className="mt-2 text-sm text-exito">
            Copiado. Pegalo en el mensaje para el proveedor.
          </p>
        )}
        {error && (
          <p role="alert" className="mt-3 text-sm text-error">
            {error}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={cerrar} className={CLASE_BOTON_SECUNDARIO}>
            Cerrar
          </button>
          <button
            type="button"
            onClick={enlace ? copiar : generar}
            disabled={generando}
            className={CLASE_BOTON_PRINCIPAL}
          >
            {enlace ? 'Copiar enlace' : generando ? 'Generando…' : 'Generar enlace'}
          </button>
        </div>
      </Modal>
    </>
  );
}

export function MandarPorCorreo({ pedido, invitado }: { pedido: string; invitado: InvitadoApi }) {
  return (
    <Accion
      accion={mandarPorCorreo}
      ocultos={{ pedido, invitado: invitado.id }}
      texto="Mandar por correo"
      accesible={invitado.proveedor_nombre}
      titulo={`Mandar el pedido a ${invitado.proveedor_nombre}`}
      descripcion={`Se manda un correo real, con un enlace personal nuevo, a la dirección que tiene en el registro de proveedores.${invitado.enlace_en ? ' El enlace anterior deja de funcionar.' : ''}`}
      textoConfirmar="Mandar"
    />
  );
}

export function NoCotiza({ pedido, invitado }: { pedido: string; invitado: InvitadoApi }) {
  return (
    <Accion
      accion={anotarNoCotiza}
      ocultos={{ pedido, invitado: invitado.id }}
      texto="No cotiza"
      accesible={invitado.proveedor_nombre}
      titulo={`${invitado.proveedor_nombre} avisó que no cotiza`}
      observacion="opcional"
      etiquetaObservacion="Motivo"
      textoConfirmar="Anotar"
    />
  );
}

export function QuitarInvitado({ pedido, invitado }: { pedido: string; invitado: InvitadoApi }) {
  return (
    <Accion
      accion={quitarInvitado}
      ocultos={{ pedido, invitado: invitado.id }}
      texto="Quitar"
      accesible={invitado.proveedor_nombre}
      titulo={`Quitar a ${invitado.proveedor_nombre} de los invitados`}
      descripcion="Todavía no contestó: se puede quitar. Si tenía un enlace, deja de funcionar."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}
