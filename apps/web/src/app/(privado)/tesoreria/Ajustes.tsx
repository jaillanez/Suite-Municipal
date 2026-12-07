'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi } from '@/lib/expedientes';
import { importeParaCampo } from '@/lib/gasto';
import {
  BASES,
  textoVigencia,
  type AccesoTesoreriaApi,
  type CuentaApi,
  type TipoRetencionApi,
  type VersionRetencionApi,
} from '@/lib/tesoreria';

import { Accion } from '../presupuesto/Accion';
import {
  borrarVersion,
  configurar,
  fijarNumeracion,
  guardarCuenta,
  guardarRetencion,
  guardarVersion,
} from './acciones';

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

function CamposVersion({ id, version, hoy }: { id: string; version?: VersionRetencionApi; hoy: string }) {
  // Una versión ya usada en pagos no cambia alícuota, mínimo, base ni inicio (lo controla la API).
  const fija = (version?.usos ?? 0) > 0;
  return (
    <>
      {fija && (
        <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900">
          Ya se usó en {version?.usos} retención(es): solo se puede cambiar la fecha de fin, la norma y las
          observaciones. Si cambió la legislación, agregá una versión nueva.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`rv-desde-${id}`} className={ETIQUETA}>
            Vale desde
          </label>
          <input
            id={`rv-desde-${id}`}
            name="desde"
            type="date"
            required
            readOnly={fija}
            defaultValue={version?.desde ?? hoy}
            className={CLASE_CAMPO}
          />
        </div>
        <div>
          <label htmlFor={`rv-hasta-${id}`} className={ETIQUETA}>
            Hasta <span className="font-normal text-suave">(vacío = sin fecha de fin)</span>
          </label>
          <input
            id={`rv-hasta-${id}`}
            name="hasta"
            type="date"
            defaultValue={version?.hasta ?? ''}
            className={CLASE_CAMPO}
          />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`rv-alic-${id}`} className={ETIQUETA}>
            Alícuota (%)
          </label>
          <input
            id={`rv-alic-${id}`}
            name="alicuota"
            inputMode="decimal"
            required
            readOnly={fija}
            defaultValue={version ? importeParaCampo(version.alicuota.replace(/\.?0+$/, '')) : ''}
            placeholder="2,5"
            className={`${CLASE_CAMPO} text-right`}
          />
        </div>
        <div>
          <label htmlFor={`rv-min-${id}`} className={ETIQUETA}>
            Mínimo mensual sin retención
          </label>
          <input
            id={`rv-min-${id}`}
            name="minimo_mensual"
            inputMode="decimal"
            readOnly={fija}
            defaultValue={version ? importeParaCampo(version.minimo_mensual) : '0'}
            aria-describedby={`rv-min-${id}-ayuda`}
            className={`${CLASE_CAMPO} text-right`}
          />
          <p id={`rv-min-${id}-ayuda`} className={AYUDA}>
            Se retiene sobre lo que el proveedor cobra en el mes por encima de este monto. 0 = sobre todo.
          </p>
        </div>
      </div>
      <label htmlFor={`rv-base-${id}`} className={ETIQUETA}>
        Se calcula sobre
      </label>
      {fija ? (
        <>
          <input type="hidden" name="base" value={version?.base} />
          <p id={`rv-base-${id}`} className="mt-1 text-sm">
            {version?.base_etiqueta}
          </p>
        </>
      ) : (
        <select
          id={`rv-base-${id}`}
          name="base"
          defaultValue={version?.base ?? 'total'}
          aria-describedby={`rv-base-${id}-ayuda`}
          className={`${CLASE_CAMPO} max-w-72`}
        >
          {BASES.map((b) => (
            <option key={b.valor} value={b.valor}>
              {b.etiqueta}
            </option>
          ))}
        </select>
      )}
      <ul id={`rv-base-${id}-ayuda`} className={AYUDA}>
        {BASES.map((b) => (
          <li key={b.valor}>
            {b.etiqueta}: {b.ayuda}
          </li>
        ))}
      </ul>
      <label htmlFor={`rv-norma-${id}`} className={ETIQUETA}>
        Norma que la respalda <span className="font-normal text-suave">(opcional)</span>
      </label>
      <input
        id={`rv-norma-${id}`}
        name="norma"
        maxLength={200}
        defaultValue={version?.norma}
        placeholder="Resolución General n.º … / Decreto n.º …"
        className={CLASE_CAMPO}
      />
      <label htmlFor={`rv-obs-${id}`} className={ETIQUETA}>
        Observaciones <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea
        id={`rv-obs-${id}`}
        name="observaciones"
        rows={2}
        maxLength={500}
        defaultValue={version?.observaciones}
        className={CLASE_CAMPO}
      />
    </>
  );
}

const ORGANISMOS = ['Dirección General de Rentas de San Juan', 'ARCA (ex AFIP)'];

/** Alta de una retención (con su primera versión) o cambio de nombre, organismo y estado. */
export function FormularioRetencion({ tipo, hoy }: { tipo?: TipoRetencionApi; hoy: string }) {
  const id = tipo?.id ?? 'nueva';
  return (
    <Accion
      accion={guardarRetencion}
      ocultos={tipo ? { id: tipo.id } : {}}
      texto={tipo ? 'Editar' : 'Agregar retención'}
      accesible={tipo ? `la retención ${tipo.nombre}` : undefined}
      titulo={tipo ? `Retención: ${tipo.nombre}` : 'Nueva retención'}
      descripcion={
        tipo
          ? 'La alícuota, el mínimo y la base se cambian con una versión nueva, desde la fecha en que rige la norma.'
          : 'Se carga con su primera versión: los valores que rigen desde una fecha. Cuando cambie la legislación se agrega otra versión.'
      }
      textoConfirmar="Guardar"
      variante={tipo ? 'secundario' : 'principal'}
      ancho="44rem"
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
        list={`rt-org-${id}-opciones`}
        defaultValue={tipo?.organismo}
        placeholder="Dirección General de Rentas de San Juan"
        className={CLASE_CAMPO}
      />
      <datalist id={`rt-org-${id}-opciones`}>
        {ORGANISMOS.map((o) => (
          <option key={o} value={o} />
        ))}
      </datalist>
      {tipo ? (
        <Activa id={`rt-activa-${id}`} activa={tipo.activa} />
      ) : (
        <fieldset className="mt-4 rounded-md border border-borde p-3">
          <legend className="px-1 text-sm font-medium">Primera versión</legend>
          <CamposVersion id={id} hoy={hoy} />
        </fieldset>
      )}
    </Accion>
  );
}

/** Versión nueva desde una fecha, o corrección de una versión existente. */
export function FormularioVersion({
  tipo,
  version,
  hoy,
}: {
  tipo: TipoRetencionApi;
  version?: VersionRetencionApi;
  hoy: string;
}) {
  const id = version?.id ?? `nueva-${tipo.id}`;
  return (
    <Accion
      accion={guardarVersion}
      ocultos={version ? { tipo: tipo.id, version: version.id } : { tipo: tipo.id }}
      texto={version ? 'Corregir' : 'Agregar versión'}
      accesible={version ? `la versión ${textoVigencia(version.desde, version.hasta)}` : `de ${tipo.nombre}`}
      titulo={
        version
          ? `${tipo.nombre}: versión ${textoVigencia(version.desde, version.hasta)}`
          : `${tipo.nombre}: versión nueva`
      }
      descripcion={
        version
          ? 'Para corregir un error de carga. Si cambió la legislación, agregá una versión nueva en lugar de corregir.'
          : 'Para cuando cambia la legislación. La versión que sigue vigente se cierra el día antes de esta; los pagos ya hechos conservan la versión con que se calcularon.'
      }
      textoConfirmar="Guardar"
      variante={version ? 'secundario' : 'principal'}
      ancho="44rem"
    >
      <CamposVersion id={id} version={version} hoy={hoy} />
    </Accion>
  );
}

export function BorrarVersion({ tipo, version }: { tipo: TipoRetencionApi; version: VersionRetencionApi }) {
  return (
    <Accion
      accion={borrarVersion}
      ocultos={{ tipo: tipo.id, version: version.id }}
      texto="Borrar"
      accesible={`la versión ${textoVigencia(version.desde, version.hasta)}`}
      titulo={`¿Borrar la versión ${textoVigencia(version.desde, version.hasta)}?`}
      descripcion="Solo se puede borrar una versión que no se usó en ningún pago (por ejemplo, cargada por error). Si cerró la anterior, la anterior queda cerrada: corregila si hace falta."
      textoConfirmar="Borrar"
      variante="peligro"
    />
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
