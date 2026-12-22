'use client';

import { useState } from 'react';

import { CampoArchivo } from '@/components/CampoArchivo';
import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { resumenRegla, type ContratacionApi, type GarantiaApi, type PedidoApi, type PliegoApi } from '@/lib/compras';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../../../presupuesto/Accion';
import {
  agregarPliego,
  devolverGarantia,
  elegirTipo,
  quitarGarantia,
  quitarPliego,
  recibirGarantia,
} from '../../acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

export function ElegirTipo({ pedido, datos }: { pedido: PedidoApi; datos: ContratacionApi }) {
  const { elegida, sugerido, opciones, importe } = datos;
  const [tipo, setTipo] = useState(elegida?.id ?? sugerido?.id ?? (opciones.length === 1 ? opciones[0]?.id : '') ?? '');
  const regla = opciones.find((o) => o.id === tipo)?.regla;
  return (
    <Accion
      accion={elegirTipo}
      ocultos={{ pedido: pedido.id }}
      texto={elegida ? 'Cambiar tipo' : 'Elegir tipo'}
      titulo={`Tipo de contratación del pedido n.º ${pedido.numero}/${pedido.anio}`}
      descripcion={
        sugerido && importe
          ? `Por ${pesos(importe)} corresponde «${sugerido.nombre}». Si elegís otro, escribí el motivo: queda en el expediente al adjudicar.`
          : 'Es el que va a figurar en la imputación preventiva.'
      }
      textoConfirmar="Guardar"
      variante={elegida ? 'secundario' : 'principal'}
    >
      <label htmlFor="ti-tipo" className={ETIQUETA}>
        Tipo
      </label>
      <select id="ti-tipo" name="tipo" required value={tipo} onChange={(e) => setTipo(e.target.value)} className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí el tipo de contratación
        </option>
        {opciones.map((o) => (
          <option key={o.id} value={o.id}>
            {o.nombre}
            {o.id === sugerido?.id ? ' (sugerido)' : ''}
          </option>
        ))}
      </select>
      {regla && <p className="mt-1 text-xs text-suave">{resumenRegla(regla).join(' · ')}</p>}
      {datos.control && importe && tipo !== '' && tipo !== sugerido?.id && (
        <>
          <label htmlFor="ti-motivo" className={ETIQUETA}>
            Motivo
          </label>
          <textarea
            id="ti-motivo"
            name="motivo"
            rows={3}
            maxLength={1000}
            defaultValue={elegida?.motivo}
            className={CLASE_CAMPO}
          />
        </>
      )}
    </Accion>
  );
}

export function AgregarPliego({ pedido, primero }: { pedido: string; primero: boolean }) {
  return (
    <Accion
      accion={agregarPliego}
      ocultos={{ pedido }}
      texto={primero ? 'Cargar pliego' : 'Agregar aclaración'}
      titulo={primero ? 'Cargar el pliego' : 'Agregar una aclaración al pliego'}
      descripcion="Los proveedores lo bajan con su enlace personal. Queda constancia en el expediente."
      textoConfirmar="Cargar"
    >
      <label htmlFor="pl-que" className={ETIQUETA}>
        Qué es
      </label>
      <input
        id="pl-que"
        name="descripcion"
        required
        minLength={3}
        maxLength={120}
        placeholder={primero ? 'Por ejemplo: Pliego de bases y condiciones' : 'Por ejemplo: Aclaración n.º 1'}
        className={CLASE_CAMPO}
      />
      <label htmlFor="pl-archivo" className={ETIQUETA}>
        Archivo <span className="font-normal text-suave">(PDF, JPG o PNG)</span>
      </label>
      <CampoArchivo
        id="pl-archivo"
        name="archivo"
        required
        accept="application/pdf,image/jpeg,image/png"
      />
    </Accion>
  );
}

export function QuitarPliego({ pedido, pliego }: { pedido: string; pliego: PliegoApi }) {
  return (
    <Accion
      accion={quitarPliego}
      ocultos={{ pedido, pliego: pliego.id }}
      texto="Quitar"
      accesible={pliego.descripcion}
      titulo={`Quitar «${pliego.descripcion}»`}
      descripcion="Se puede quitar hasta que se pidan precios. Queda constancia en el expediente."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}

export function RecibirGarantia({ pedido, datos, hoy }: { pedido: string; datos: ContratacionApi; hoy: string }) {
  const grupos = [
    { clase: 'oferta', titulo: 'De mantenimiento de oferta' },
    { clase: 'cumplimiento', titulo: 'De cumplimiento del contrato' },
  ]
    .map((g) => ({ ...g, lista: datos.proveedores.filter((p) => p.clase === g.clase) }))
    .filter((g) => g.lista.length > 0);
  return (
    <Accion
      accion={recibirGarantia}
      ocultos={{ pedido }}
      texto="Registrar garantía"
      titulo="Registrar una garantía recibida"
      textoConfirmar="Registrar"
    >
      <label htmlFor="ga-de" className={ETIQUETA}>
        De quién y para qué
      </label>
      <select id="ga-de" name="de" required defaultValue="" className={CLASE_CAMPO}>
        <option value="" disabled>
          Elegí el proveedor
        </option>
        {grupos.map((g) => (
          <optgroup key={g.clase} label={g.titulo}>
            {g.lista.map((p) => (
              <option key={p.proveedor_id} value={`${p.clase}|${p.proveedor_id}`}>
                {p.nombre}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      <label htmlFor="ga-que" className={ETIQUETA}>
        Qué dejó
      </label>
      <input
        id="ga-que"
        name="instrumento"
        required
        minLength={3}
        maxLength={200}
        placeholder="Por ejemplo: póliza de caución n.º 1234"
        className={CLASE_CAMPO}
      />
      <label htmlFor="ga-importe" className={ETIQUETA}>
        Importe
      </label>
      <input id="ga-importe" name="importe" inputMode="decimal" required className={`${CLASE_CAMPO} max-w-56 text-right`} />
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="ga-recibida" className={ETIQUETA}>
            Recibida el
          </label>
          <CampoFecha id="ga-recibida" name="recibida_el" required defaultValue={hoy} max={hoy} className={CLASE_CAMPO} />
        </div>
        <div>
          <label htmlFor="ga-vence" className={ETIQUETA}>
            Vence el <span className="font-normal text-suave">(opcional)</span>
          </label>
          <CampoFecha id="ga-vence" name="vence_el" className={CLASE_CAMPO} />
        </div>
      </div>
    </Accion>
  );
}

const cual = (g: GarantiaApi) => `la garantía de ${g.clase} de ${g.proveedor_nombre}`;

export function DevolverGarantia({ pedido, garantia, hoy }: { pedido: string; garantia: GarantiaApi; hoy: string }) {
  return (
    <Accion
      accion={devolverGarantia}
      ocultos={{ pedido, garantia: garantia.id }}
      texto="Devolver"
      accesible={cual(garantia)}
      titulo={`Devolver ${cual(garantia)}`}
      descripcion={`${garantia.instrumento}, por ${pesos(garantia.importe)}. Después no se puede cambiar.`}
      textoConfirmar="Anotar devolución"
    >
      <label htmlFor={`de-${garantia.id}`} className={ETIQUETA}>
        Devuelta el
      </label>
      <CampoFecha
        id={`de-${garantia.id}`}
        name="fecha"
        required
        defaultValue={hoy}
        min={garantia.recibida_el}
        max={hoy}
        className={`${CLASE_CAMPO} max-w-48`}
      />
    </Accion>
  );
}

export function QuitarGarantia({ pedido, garantia }: { pedido: string; garantia: GarantiaApi }) {
  return (
    <Accion
      accion={quitarGarantia}
      ocultos={{ pedido, garantia: garantia.id }}
      texto="Quitar"
      accesible={cual(garantia)}
      titulo={`Quitar ${cual(garantia)}`}
      descripcion="Es para corregir un error de carga. Si se le devolvió al proveedor, usá «Devolver»."
      textoConfirmar="Quitar"
      variante="peligro"
    />
  );
}
