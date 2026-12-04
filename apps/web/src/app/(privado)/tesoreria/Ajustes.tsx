'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi } from '@/lib/expedientes';
import { importeParaCampo } from '@/lib/gasto';
import type { AccesoTesoreriaApi, CuentaApi, TipoRetencionApi } from '@/lib/tesoreria';

import { Accion } from '../presupuesto/Accion';
import { configurar, fijarNumeracion, guardarCuenta, guardarRetencion } from './acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';
const AYUDA = 'mt-1 text-xs text-suave';

function Activa({ id, activa }: { id: string; activa: boolean }) {
  return (
    <>
      <label htmlFor={id} className={ETIQUETA}>
        Estado
      </label>
      <select id={id} name="activa" defaultValue={activa ? 'si' : 'no'} className={`${CLASE_CAMPO} max-w-48`}>
        <option value="si">Activa</option>
        <option value="no">Dada de baja</option>
      </select>
    </>
  );
}

export function FormularioRetencion({ tipo }: { tipo?: TipoRetencionApi }) {
  const id = tipo?.id ?? 'nueva';
  return (
    <Accion
      accion={guardarRetencion}
      ocultos={tipo ? { id: tipo.id } : {}}
      texto={tipo ? 'Editar' : 'Agregar retención'}
      accesible={tipo ? `la retención ${tipo.nombre}` : undefined}
      titulo={tipo ? `Retención: ${tipo.nombre}` : 'Nueva retención'}
      descripcion="Al pagar, Tesorería ve el importe calculado y puede cambiarlo con un motivo (por ejemplo, un certificado de exclusión del proveedor)."
      textoConfirmar="Guardar"
      variante={tipo ? 'secundario' : 'principal'}
      ancho="40rem"
    >
      <label htmlFor={`rt-nombre-${id}`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`rt-nombre-${id}`}
        name="nombre"
        required
        maxLength={120}
        defaultValue={tipo?.nombre}
        placeholder="Ingresos Brutos"
        className={CLASE_CAMPO}
      />
      <label htmlFor={`rt-org-${id}`} className={ETIQUETA}>
        Organismo que la recauda
      </label>
      <input
        id={`rt-org-${id}`}
        name="organismo"
        required
        maxLength={120}
        defaultValue={tipo?.organismo}
        placeholder="Dirección General de Rentas de San Juan"
        className={CLASE_CAMPO}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`rt-alic-${id}`} className={ETIQUETA}>
            Alícuota (%)
          </label>
          <input
            id={`rt-alic-${id}`}
            name="alicuota"
            inputMode="decimal"
            required
            defaultValue={tipo ? importeParaCampo(tipo.alicuota.replace(/\.?0+$/, '')) : ''}
            placeholder="2,5"
            className={`${CLASE_CAMPO} text-right`}
          />
        </div>
        <div>
          <label htmlFor={`rt-min-${id}`} className={ETIQUETA}>
            Mínimo mensual sin retención
          </label>
          <input
            id={`rt-min-${id}`}
            name="minimo_mensual"
            inputMode="decimal"
            defaultValue={tipo ? importeParaCampo(tipo.minimo_mensual) : '0'}
            aria-describedby={`rt-min-${id}-ayuda`}
            className={`${CLASE_CAMPO} text-right`}
          />
          <p id={`rt-min-${id}-ayuda`} className={AYUDA}>
            Se retiene sobre lo que el proveedor cobra en el mes por encima de este monto. 0 = sobre todo.
          </p>
        </div>
      </div>
      {tipo && <Activa id={`rt-activa-${id}`} activa={tipo.activa} />}
    </Accion>
  );
}

export function FormularioCuenta({ cuenta }: { cuenta?: CuentaApi }) {
  const id = cuenta?.id ?? 'nueva';
  return (
    <Accion
      accion={guardarCuenta}
      ocultos={cuenta ? { id: cuenta.id } : {}}
      texto={cuenta ? 'Editar' : 'Agregar cuenta'}
      accesible={cuenta ? `la cuenta ${cuenta.banco} ${cuenta.numero}` : undefined}
      titulo={cuenta ? `Cuenta ${cuenta.banco} n.º ${cuenta.numero}` : 'Nueva cuenta del municipio'}
      descripcion="Cuenta bancaria del municipio desde la que Tesorería paga (cheque o transferencia)."
      textoConfirmar="Guardar"
      variante={cuenta ? 'secundario' : 'principal'}
    >
      <label htmlFor={`cu-banco-${id}`} className={ETIQUETA}>
        Banco
      </label>
      <input
        id={`cu-banco-${id}`}
        name="banco"
        required
        maxLength={80}
        defaultValue={cuenta?.banco}
        placeholder="Banco San Juan"
        className={CLASE_CAMPO}
      />
      <label htmlFor={`cu-numero-${id}`} className={ETIQUETA}>
        Número de cuenta
      </label>
      <input
        id={`cu-numero-${id}`}
        name="numero"
        required
        maxLength={40}
        defaultValue={cuenta?.numero}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`cu-den-${id}`} className={ETIQUETA}>
        Denominación <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input
        id={`cu-den-${id}`}
        name="denominacion"
        maxLength={120}
        defaultValue={cuenta?.denominacion}
        placeholder="Cuenta de rentas generales"
        className={CLASE_CAMPO}
      />
      {cuenta && <Activa id={`cu-activa-${id}`} activa={cuenta.activa} />}
    </Accion>
  );
}

export function EditarConfiguracion({ acceso, oficinas }: { acceso: AccesoTesoreriaApi; oficinas: OficinaApi[] }) {
  return (
    <Accion
      accion={configurar}
      ocultos={acceso.configura ? {} : { oficina_tesoreria: acceso.oficina_tesoreria }}
      texto="Editar"
      titulo="Datos de Tesorería"
      textoConfirmar="Guardar"
      variante="principal"
    >
      {acceso.configura && (
        <>
          <label htmlFor="tc-oficina" className={ETIQUETA}>
            Oficina de Tesorería
          </label>
          <select
            id="tc-oficina"
            name="oficina_tesoreria"
            required
            defaultValue={acceso.oficina_tesoreria}
            className={CLASE_CAMPO}
          >
            {oficinas
              .filter((o) => o.activa || o.codigo === acceso.oficina_tesoreria)
              .map((o) => (
                <option key={o.codigo} value={o.codigo}>
                  {o.nombre}
                </option>
              ))}
          </select>
        </>
      )}
      <label htmlFor="tc-cuit" className={ETIQUETA}>
        CUIT del municipio (agente de retención)
      </label>
      <input
        id="tc-cuit"
        name="cuit_agente"
        inputMode="numeric"
        maxLength={13}
        defaultValue={acceso.cuit_agente}
        placeholder="30-12345678-9"
        className={`${CLASE_CAMPO} max-w-56`}
      />
      <label htmlFor="tc-insc" className={ETIQUETA}>
        N.º de agente de retención en Rentas <span className="font-normal text-suave">(si tiene)</span>
      </label>
      <input
        id="tc-insc"
        name="inscripcion_agente"
        maxLength={40}
        defaultValue={acceso.inscripcion_agente}
        className={`${CLASE_CAMPO} max-w-56`}
      />
      <p className={AYUDA}>Se imprimen en los certificados de retención.</p>
    </Accion>
  );
}

export function EditarNumero({
  tipo,
  anio,
  proximo,
}: {
  tipo: 'orden_pago' | 'certificado';
  anio: number;
  proximo: number;
}) {
  const que = tipo === 'orden_pago' ? 'orden de pago' : 'certificado de retención';
  return (
    <Accion
      accion={fijarNumeracion}
      ocultos={{ tipo, anio: String(anio) }}
      texto="Cambiar"
      accesible={`el próximo número de ${que}`}
      titulo={`Próximo número de ${que} (${anio})`}
      descripcion="Para seguir la numeración que se usa hoy. No puede ser menor que un número ya usado en el año."
      textoConfirmar="Guardar"
    >
      <label htmlFor={`tn-${tipo}`} className={ETIQUETA}>
        Próximo número
      </label>
      <input
        id={`tn-${tipo}`}
        name="proximo"
        inputMode="numeric"
        pattern="\d{1,6}"
        required
        defaultValue={proximo}
        className={`${CLASE_CAMPO} max-w-40`}
      />
    </Accion>
  );
}
