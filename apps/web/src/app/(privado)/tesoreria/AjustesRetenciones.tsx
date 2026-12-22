'use client';

import { useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_CAMPO } from '@/components/Modal';
import { importeParaCampo } from '@/lib/gasto';
import {
  BASES,
  MODOS,
  nombreConcepto,
  textoVigencia,
  type ExclusionApi,
  type ItemRetencionApi,
  type ModoRetencion,
  type ProveedorRetencionesApi,
  type ReglaRetencionApi,
  type TipoRetencionApi,
  type VersionRetencionApi,
} from '@/lib/tesoreria';

import { Accion } from '../presupuesto/Accion';
import { agregarExclusion, borrarExclusion, borrarRegla, guardarFicha, guardarItem, guardarRegla } from './acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';
const AYUDA = 'mt-1 text-xs text-suave';

/** `"2.5000"` → `"2,5"` para un campo de texto. */
function porcentajeCampo(valor: string | null): string {
  if (!valor) return '';
  return importeParaCampo(valor.replace(/\.?0+$/, ''));
}

// --- Conceptos y condiciones -------------------------------------------------------------------

/** Alta o cambio de un concepto (con su código, en Ganancias) o de una condición del proveedor. */
export function FormularioItem({
  tipo,
  clase,
  item,
}: {
  tipo: TipoRetencionApi;
  clase: 'concepto' | 'condicion';
  item?: ItemRetencionApi;
}) {
  const id = `${clase}-${item?.id ?? `nuevo-${tipo.id}`}`;
  const esConcepto = clase === 'concepto';
  const que = esConcepto ? 'concepto' : 'condición';
  return (
    <Accion
      accion={guardarItem}
      ocultos={{ tipo: tipo.id, clase, ...(item ? { id: item.id } : {}) }}
      texto={item ? 'Editar' : `Agregar ${que}`}
      accesible={item ? `${que} ${item.nombre}` : `de ${tipo.nombre}`}
      titulo={
        item
          ? `${tipo.nombre}: ${que} ${item.nombre}`
          : `${tipo.nombre}: ${que} nueva`.replace('concepto nueva', 'concepto nuevo')
      }
      descripcion={
        esConcepto
          ? 'El tipo de pago según la norma (por ejemplo, en Ganancias, código 78 «Enajenación de bienes muebles»). Cada concepto tiene su regla en cada versión.'
          : 'La situación del proveedor que cambia la retención (por ejemplo, «Inscripto» y «No inscripto», o «Local» y «Convenio Multilateral»).'
      }
      textoConfirmar="Guardar"
      variante={item ? 'secundario' : 'principal'}
    >
      {esConcepto && (
        <>
          <label htmlFor={`${id}-codigo`} className={ETIQUETA}>
            Código <span className="font-normal text-suave">(opcional)</span>
          </label>
          <input
            id={`${id}-codigo`}
            name="codigo"
            maxLength={20}
            defaultValue={item?.codigo}
            placeholder="78"
            className={`${CLASE_CAMPO} max-w-40`}
          />
        </>
      )}
      <label htmlFor={`${id}-nombre`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`${id}-nombre`}
        name="nombre"
        required
        maxLength={160}
        defaultValue={item?.nombre}
        placeholder={esConcepto ? 'Enajenación de bienes muebles' : 'Inscripto'}
        className={CLASE_CAMPO}
      />
      {item && (
        <>
          <label htmlFor={`${id}-activo`} className={ETIQUETA}>
            Estado
          </label>
          <select
            id={`${id}-activo`}
            name="activo"
            defaultValue={item.activo ? 'si' : 'no'}
            aria-describedby={`${id}-activo-ayuda`}
            className={`${CLASE_CAMPO} max-w-48`}
          >
            <option value="si">Activo</option>
            <option value="no">Dado de baja</option>
          </select>
          <p id={`${id}-activo-ayuda`} className={AYUDA}>
            Dado de baja no se ofrece al pagar. No se borra porque queda en los pagos ya hechos.
          </p>
        </>
      )}
    </Accion>
  );
}

// --- Reglas ------------------------------------------------------------------------------------

interface FilaTramo {
  clave: number;
  desde: string;
  hasta: string;
  fijo: string;
  porcentaje: string;
}

function CamposRegla({ id, tipo, regla }: { id: string; tipo: TipoRetencionApi; regla?: ReglaRetencionApi }) {
  const [modo, setModo] = useState<ModoRetencion>(regla?.modo ?? 'alicuota');
  const [tramos, setTramos] = useState<FilaTramo[]>(
    regla && regla.tramos.length > 0
      ? regla.tramos.map((t, n) => ({
          clave: n,
          desde: importeParaCampo(t.desde),
          hasta: t.hasta ? importeParaCampo(t.hasta) : '',
          fijo: importeParaCampo(t.fijo),
          porcentaje: porcentajeCampo(t.porcentaje),
        }))
      : [{ clave: 0, desde: '0', hasta: '', fijo: '0', porcentaje: '' }],
  );
  const conceptos = tipo.conceptos.filter((c) => c.activo || c.id === regla?.concepto_id);
  const condiciones = tipo.condiciones.filter((c) => c.activo || c.id === regla?.condicion_id);
  const cambiar = (n: number, campo: keyof Omit<FilaTramo, 'clave'>, valor: string) =>
    setTramos(tramos.map((t, i) => (i === n ? { ...t, [campo]: valor } : t)));

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`${id}-concepto`} className={ETIQUETA}>
            Concepto
          </label>
          <select
            id={`${id}-concepto`}
            name="concepto_id"
            required
            defaultValue={regla?.concepto_id ?? ''}
            className={CLASE_CAMPO}
          >
            <option value="">Elegí…</option>
            {conceptos.map((c) => (
              <option key={c.id} value={c.id}>
                {nombreConcepto(c)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor={`${id}-condicion`} className={ETIQUETA}>
            Condición del proveedor
          </label>
          <select
            id={`${id}-condicion`}
            name="condicion_id"
            required
            defaultValue={regla?.condicion_id ?? ''}
            className={CLASE_CAMPO}
          >
            <option value="">Elegí…</option>
            {condiciones.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </select>
        </div>
      </div>
      <p className={AYUDA}>Si ya hay una regla para ese concepto y esa condición, se reemplaza.</p>
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Cómo se calcula</legend>
        <div className="mt-1 flex flex-wrap gap-4">
          {MODOS.map((m) => (
            <label key={m.valor} className="flex items-center gap-1.5 text-sm">
              <input
                type="radio"
                name="modo"
                value={m.valor}
                checked={modo === m.valor}
                onChange={() => setModo(m.valor)}
              />
              {m.etiqueta}
            </label>
          ))}
        </div>
        <p className={AYUDA}>{MODOS.find((m) => m.valor === modo)?.ayuda}</p>
      </fieldset>
      {modo === 'alicuota' && (
        <>
          <label htmlFor={`${id}-alicuota`} className={ETIQUETA}>
            Alícuota (%)
          </label>
          <input
            id={`${id}-alicuota`}
            name="alicuota"
            inputMode="decimal"
            required
            defaultValue={porcentajeCampo(regla?.alicuota ?? null)}
            placeholder="2"
            className={`${CLASE_CAMPO} max-w-40 text-right`}
          />
        </>
      )}
      {modo === 'escala' && (
        <fieldset className="mt-4 rounded-md border border-borde p-3">
          <legend className="px-1 text-sm font-medium">Tramos de la escala</legend>
          <p className={AYUDA}>
            Sobre lo sujeto a retención del mes: importe fijo del tramo más el porcentaje sobre lo que excede el
            «desde». El primero empieza en 0, cada uno empieza donde termina el anterior y el último no lleva «hasta».
          </p>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Tramos</caption>
              <thead className="text-left text-xs text-suave">
                <tr>
                  <th scope="col" className="pr-2">
                    Desde $
                  </th>
                  <th scope="col" className="pr-2">
                    Hasta $
                  </th>
                  <th scope="col" className="pr-2">
                    Fijo $
                  </th>
                  <th scope="col" className="pr-2">
                    % sobre el excedente
                  </th>
                  <th scope="col">
                    <span className="sr-only">Quitar</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {tramos.map((t, n) => (
                  <tr key={t.clave}>
                    {(['desde', 'hasta', 'fijo', 'porcentaje'] as const).map((campo) => (
                      <td key={campo} className="py-1 pr-2">
                        <input
                          name={`tramo_${campo}`}
                          aria-label={`Tramo ${n + 1}: ${campo === 'porcentaje' ? 'porcentaje' : campo}`}
                          inputMode="decimal"
                          required={campo === 'porcentaje'}
                          value={t[campo]}
                          onChange={(e) => cambiar(n, campo, e.target.value)}
                          placeholder={campo === 'hasta' && n === tramos.length - 1 ? 'sin fin' : undefined}
                          className={`${CLASE_CAMPO} mt-0 min-w-24 text-right`}
                        />
                      </td>
                    ))}
                    <td className="py-1">
                      {tramos.length > 1 && (
                        <button
                          type="button"
                          onClick={() => setTramos(tramos.filter((_, i) => i !== n))}
                          className="text-sm text-error underline"
                        >
                          Quitar
                          <span className="sr-only"> el tramo {n + 1}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <button
            type="button"
            onClick={() => {
              const ultimo = tramos[tramos.length - 1];
              setTramos([
                ...tramos,
                {
                  clave: Math.max(...tramos.map((t) => t.clave)) + 1,
                  desde: ultimo?.hasta ?? '',
                  hasta: '',
                  fijo: '',
                  porcentaje: '',
                },
              ]);
            }}
            className="mt-2 rounded-md border border-borde bg-white px-3 py-1 text-sm hover:bg-fondo"
          >
            Agregar tramo
          </button>
        </fieldset>
      )}
      {modo !== 'no_retiene' && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor={`${id}-nosujeto`} className={ETIQUETA}>
                Monto no sujeto mensual
              </label>
              <input
                id={`${id}-nosujeto`}
                name="minimo_no_sujeto"
                inputMode="decimal"
                defaultValue={regla ? importeParaCampo(regla.minimo_no_sujeto) : '0'}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
            <div>
              <label htmlFor={`${id}-minret`} className={ETIQUETA}>
                Mínimo de retención
              </label>
              <input
                id={`${id}-minret`}
                name="minimo_retencion"
                inputMode="decimal"
                defaultValue={regla ? importeParaCampo(regla.minimo_retencion) : '0'}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
            <div>
              <label htmlFor={`${id}-tope`} className={ETIQUETA}>
                Tope por pago <span className="font-normal text-suave">(opcional)</span>
              </label>
              <input
                id={`${id}-tope`}
                name="tope"
                inputMode="decimal"
                defaultValue={regla?.tope ? importeParaCampo(regla.tope) : ''}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
          </div>
          <ul className={AYUDA}>
            <li>
              Monto no sujeto: lo que el proveedor cobra en el mes por este concepto sin retención. 0 = todo sujeto.
            </li>
            <li>Mínimo de retención: si la retención calculada no llega a este importe, no se retiene.</li>
            <li>Tope: la retención máxima en un pago. Vacío = sin tope.</li>
          </ul>
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor={`${id}-acumula`} className={ETIQUETA}>
                Se calcula
              </label>
              <select
                id={`${id}-acumula`}
                name="acumula"
                defaultValue={regla && !regla.acumula ? 'no' : 'si'}
                className={CLASE_CAMPO}
              >
                <option value="si">Sobre lo pagado en el mes</option>
                <option value="no">Pago por pago</option>
              </select>
            </div>
            <div>
              <label htmlFor={`${id}-basemin`} className={ETIQUETA}>
                Base mínima por pago
              </label>
              <input
                id={`${id}-basemin`}
                name="base_minima"
                inputMode="decimal"
                defaultValue={regla ? importeParaCampo(regla.base_minima) : '0'}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
            <div>
              <label htmlFor={`${id}-umbral`} className={ETIQUETA}>
                Umbral mensual
              </label>
              <input
                id={`${id}-umbral`}
                name="umbral_mensual"
                inputMode="decimal"
                defaultValue={regla ? importeParaCampo(regla.umbral_mensual) : '0'}
                className={`${CLASE_CAMPO} text-right`}
              />
            </div>
          </div>
          <ul className={AYUDA}>
            <li>
              Sobre lo pagado en el mes: suma los pagos del mes al proveedor por este concepto y descuenta lo ya retenido
              (como Ganancias). Pago por pago: cada pago por separado (como Ingresos Brutos de San Juan).
            </li>
            <li>Base mínima por pago: si el pago (en la base elegida) no llega a este importe, no se retiene. 0 = sin mínimo.</li>
            <li>
              Umbral mensual: no se retiene mientras lo pagado en el mes no lo supere; superado, se retiene sobre todo el
              pago. 0 = sin umbral.
            </li>
          </ul>
        </>
      )}
      <label htmlFor={`${id}-base`} className={ETIQUETA}>
        Se calcula sobre
      </label>
      <select
        id={`${id}-base`}
        name="base"
        defaultValue={regla?.base ?? 'total'}
        aria-describedby={`${id}-base-ayuda`}
        className={`${CLASE_CAMPO} max-w-72`}
      >
        {BASES.map((b) => (
          <option key={b.valor} value={b.valor}>
            {b.etiqueta}
          </option>
        ))}
      </select>
      <ul id={`${id}-base-ayuda`} className={AYUDA}>
        {BASES.map((b) => (
          <li key={b.valor}>
            {b.etiqueta}: {b.ayuda}
          </li>
        ))}
      </ul>
    </>
  );
}

/** Alta o cambio de la regla de un concepto y una condición en una versión sin uso. */
export function FormularioRegla({
  tipo,
  version,
  regla,
}: {
  tipo: TipoRetencionApi;
  version: VersionRetencionApi;
  regla?: ReglaRetencionApi;
}) {
  const id = `regla-${regla?.id ?? `nueva-${version.id}`}`;
  const sinOpciones = tipo.conceptos.length === 0 || tipo.condiciones.length === 0;
  if (!regla && sinOpciones) {
    return (
      <p className="text-sm text-amber-900">
        Para cargar reglas, primero agregá al menos un concepto y una condición del proveedor.
      </p>
    );
  }
  return (
    <Accion
      accion={guardarRegla}
      ocultos={{ tipo: tipo.id, version: version.id }}
      texto={regla ? 'Editar' : 'Agregar regla'}
      accesible={regla ? 'la regla' : `a la versión ${textoVigencia(version.desde, version.hasta)}`}
      titulo={`${tipo.nombre}: regla de la versión ${textoVigencia(version.desde, version.hasta)}`}
      descripcion="Cómo se calcula la retención para un concepto y una condición del proveedor, según la norma de esta versión."
      textoConfirmar="Guardar"
      variante={regla ? 'secundario' : 'principal'}
      ancho="48rem"
    >
      <CamposRegla id={id} tipo={tipo} regla={regla} />
    </Accion>
  );
}

export function BorrarRegla({
  tipo,
  version,
  regla,
  nombre,
}: {
  tipo: TipoRetencionApi;
  version: VersionRetencionApi;
  regla: ReglaRetencionApi;
  nombre: string;
}) {
  return (
    <Accion
      accion={borrarRegla}
      ocultos={{ tipo: tipo.id, version: version.id, regla: regla.id }}
      texto="Borrar"
      accesible={`la regla ${nombre}`}
      titulo={`¿Borrar la regla ${nombre}?`}
      descripcion="Sin regla para un concepto y una condición, el pago con esa combinación no se puede registrar hasta cargarla (o elegir otra)."
      textoConfirmar="Borrar"
      variante="peligro"
    />
  );
}

// --- Proveedores: ficha y certificados de exclusión --------------------------------------------

/** Condición (y concepto habitual) del proveedor en una retención, para no elegirlos en cada pago. */
export function FormularioFicha({ proveedor, tipo }: { proveedor: ProveedorRetencionesApi; tipo: TipoRetencionApi }) {
  const ficha = proveedor.fichas.find((f) => f.tipo_id === tipo.id);
  const id = `ficha-${proveedor.id}-${tipo.id}`;
  return (
    <Accion
      accion={guardarFicha}
      ocultos={{ proveedor: proveedor.id, tipo: tipo.id }}
      texto={ficha ? 'Cambiar' : 'Cargar'}
      accesible={`${tipo.nombre} de ${proveedor.razon_social}`}
      titulo={`${proveedor.razon_social}: ${tipo.nombre}`}
      descripcion="Al pagar se usan esta condición y este concepto. Si los dejás vacíos, Tesorería los elige en cada pago (salvo que haya una sola opción)."
      textoConfirmar="Guardar"
    >
      <p className="mt-2 text-xs text-suave">
        Datos de la inscripción: IVA {proveedor.condicion_iva || '—'} · Ingresos Brutos{' '}
        {proveedor.ingresos_brutos || '—'}
      </p>
      <label htmlFor={`${id}-cond`} className={ETIQUETA}>
        Condición del proveedor
      </label>
      <select id={`${id}-cond`} name="condicion_id" defaultValue={ficha?.condicion_id ?? ''} className={CLASE_CAMPO}>
        <option value="">Elegir en cada pago</option>
        {tipo.condiciones
          .filter((c) => c.activo || c.id === ficha?.condicion_id)
          .map((c) => (
            <option key={c.id} value={c.id}>
              {c.nombre}
            </option>
          ))}
      </select>
      <label htmlFor={`${id}-conc`} className={ETIQUETA}>
        Concepto habitual <span className="font-normal text-suave">(opcional)</span>
      </label>
      <select id={`${id}-conc`} name="concepto_id" defaultValue={ficha?.concepto_id ?? ''} className={CLASE_CAMPO}>
        <option value="">Elegir en cada pago</option>
        {tipo.conceptos
          .filter((c) => c.activo || c.id === ficha?.concepto_id)
          .map((c) => (
            <option key={c.id} value={c.id}>
              {nombreConcepto(c)}
            </option>
          ))}
      </select>
    </Accion>
  );
}

export function FormularioExclusion({
  proveedor,
  tipos,
  hoy,
}: {
  proveedor: ProveedorRetencionesApi;
  tipos: TipoRetencionApi[];
  hoy: string;
}) {
  const id = `exc-${proveedor.id}`;
  return (
    <Accion
      accion={agregarExclusion}
      ocultos={{ proveedor: proveedor.id }}
      texto="Agregar certificado de exclusión"
      accesible={`de ${proveedor.razon_social}`}
      titulo={`${proveedor.razon_social}: certificado de exclusión`}
      descripcion="Mientras esté vigente, la retención se reduce en su porcentaje (100 % = no se retiene). El pago guarda el número y el porcentaje aplicado."
      textoConfirmar="Agregar"
    >
      <label htmlFor={`${id}-tipo`} className={ETIQUETA}>
        Retención
      </label>
      <select id={`${id}-tipo`} name="tipo" required className={CLASE_CAMPO}>
        {tipos.map((t) => (
          <option key={t.id} value={t.id}>
            {t.nombre}
          </option>
        ))}
      </select>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor={`${id}-numero`} className={ETIQUETA}>
            Número del certificado
          </label>
          <input id={`${id}-numero`} name="numero" required maxLength={60} className={CLASE_CAMPO} />
        </div>
        <div>
          <label htmlFor={`${id}-pct`} className={ETIQUETA}>
            Porcentaje de exclusión
          </label>
          <input
            id={`${id}-pct`}
            name="porcentaje"
            inputMode="decimal"
            required
            defaultValue="100"
            className={`${CLASE_CAMPO} max-w-32 text-right`}
          />
        </div>
        <div>
          <label htmlFor={`${id}-desde`} className={ETIQUETA}>
            Vale desde
          </label>
          <CampoFecha id={`${id}-desde`} name="desde" required defaultValue={hoy} className={CLASE_CAMPO} />
        </div>
        <div>
          <label htmlFor={`${id}-hasta`} className={ETIQUETA}>
            Hasta <span className="font-normal text-suave">(vacío = sin fecha de fin)</span>
          </label>
          <CampoFecha id={`${id}-hasta`} name="hasta" className={CLASE_CAMPO} />
        </div>
      </div>
      <label htmlFor={`${id}-obs`} className={ETIQUETA}>
        Observaciones <span className="font-normal text-suave">(opcional)</span>
      </label>
      <textarea id={`${id}-obs`} name="observaciones" rows={2} maxLength={500} className={CLASE_CAMPO} />
    </Accion>
  );
}

export function BorrarExclusion({
  proveedor,
  exclusion,
}: {
  proveedor: ProveedorRetencionesApi;
  exclusion: ExclusionApi;
}) {
  return (
    <Accion
      accion={borrarExclusion}
      ocultos={{ proveedor: proveedor.id, exclusion: exclusion.id }}
      texto="Borrar"
      accesible={`el certificado ${exclusion.numero}`}
      titulo={`¿Borrar el certificado ${exclusion.numero}?`}
      descripcion="Por ejemplo, si se cargó por error. Los pagos ya hechos conservan el porcentaje aplicado y el número."
      textoConfirmar="Borrar"
      variante="peligro"
    />
  );
}
