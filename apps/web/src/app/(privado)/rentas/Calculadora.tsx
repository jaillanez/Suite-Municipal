'use client';

import { startTransition, useActionState, useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/components/Modal';
import { fechaCalendario } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';
import {
  type CalculoApi,
  ETIQUETA_MODO,
  type EstadoCalculo,
  porGrupo,
  type RegimenApi,
  type ValorApi,
  valorVisible,
} from '@/lib/rentas';

import { calcularArancel, calcularComercio, calcularInmueble } from './acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';
const CASILLA = 'mt-2 flex items-start gap-2 text-sm';

const TRIBUTOS = [
  { clave: 'inmueble', nombre: 'Inmuebles' },
  { clave: 'comercio', nombre: 'Comercio' },
  { clave: 'arancel', nombre: 'Aranceles y otros derechos' },
] as const;
type Tributo = (typeof TRIBUTOS)[number]['clave'];

interface Props {
  fecha: string;
  /** Todavía no rige ninguna norma: se abre con el primer día que tiene valores. */
  adelantada: boolean;
  regimenes: RegimenApi[];
  grupos: Record<string, string>;
  aranceles: ValorApi[];
}

export function Calculadora({ fecha: inicial, adelantada, regimenes, grupos, aranceles }: Props) {
  const [tributo, setTributo] = useState<Tributo>('inmueble');
  const [fecha, setFecha] = useState(inicial);
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
        <div className="w-48">
          <label htmlFor="r-fecha" className="block text-sm font-medium">
            Valores vigentes al
          </label>
          <CampoFecha id="r-fecha" value={fecha} alCambiar={setFecha} required className={CLASE_CAMPO} />
        </div>
        <div role="group" aria-label="Qué se calcula" className="flex flex-wrap gap-2">
          {TRIBUTOS.map((t) => (
            <button
              key={t.clave}
              type="button"
              aria-pressed={tributo === t.clave}
              onClick={() => setTributo(t.clave)}
              className={`rounded-md border px-4 py-2 text-sm ${
                tributo === t.clave ? 'border-marca-600 bg-marca-50 font-medium text-marca-700' : 'border-borde bg-white'
              }`}
            >
              {t.nombre}
            </button>
          ))}
        </div>
      </div>
      {adelantada && (
        <p className="text-sm text-suave">
          Los valores cargados empiezan a regir el {fechaCalendario(inicial)}: por eso la calculadora abre con esa fecha.
        </p>
      )}
      {tributo === 'inmueble' && <Inmueble fecha={fecha} />}
      {tributo === 'comercio' && <Comercio fecha={fecha} regimenes={regimenes} />}
      {tributo === 'arancel' && <Arancel fecha={fecha} grupos={grupos} aranceles={aranceles} />}
    </div>
  );
}

function Formulario({
  fecha,
  accion,
  children,
}: {
  fecha: string;
  accion: (anterior: EstadoCalculo | null, datos: FormData) => Promise<EstadoCalculo>;
  children: React.ReactNode;
}) {
  const [estado, ejecutar, calculando] = useActionState<EstadoCalculo | null, FormData>(accion, null);
  // Si se cambia un dato, el resultado anterior ya no corresponde: se oculta hasta calcular de nuevo.
  const [cambiado, setCambiado] = useState(false);
  const [fechaCalculada, setFechaCalculada] = useState(fecha);
  const vigente = estado && !cambiado && fechaCalculada === fecha ? estado : null;
  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <form
        className="rounded-lg border border-borde bg-white p-4"
        onChange={() => setCambiado(true)}
        onSubmit={(e) => {
          e.preventDefault();
          const datos = new FormData(e.currentTarget);
          setCambiado(false);
          setFechaCalculada(fecha);
          startTransition(() => ejecutar(datos));
        }}
      >
        <input type="hidden" name="fecha" value={fecha} />
        {children}
        <button type="submit" disabled={calculando} className={`mt-5 ${CLASE_BOTON_PRINCIPAL}`}>
          {calculando ? 'Calculando…' : 'Calcular'}
        </button>
      </form>
      <div aria-live="polite">
        {calculando ? null : !vigente ? (
          <p className="rounded-lg border border-dashed border-borde p-4 text-sm text-suave">
            Completá los datos y tocá «Calcular». La calculadora no guarda nada ni emite boletas.
          </p>
        ) : vigente.ok ? (
          <Resultado calculo={vigente.calculo} />
        ) : (
          <p role="alert" className="rounded-lg border border-error/40 bg-white p-4 text-sm text-error">
            {vigente.mensaje}
          </p>
        )}
      </div>
    </div>
  );
}

function Resultado({ calculo: c }: { calculo: CalculoApi }) {
  return (
    <section aria-label="Resultado" className="rounded-lg border border-borde bg-white p-4">
      <p className="text-sm text-suave">{c.titulo}</p>
      <p data-testid="total" className="mt-1 text-3xl font-semibold">
        {pesos(c.total)}
      </p>
      <h2 className="mt-4 text-sm font-semibold">Cómo se calculó</h2>
      <ol className="mt-1 text-sm">
        {c.pasos.map((p, i) => (
          <li key={i} className="flex justify-between gap-4 border-t border-borde py-2">
            <span>
              {p.detalle}
              {p.articulo && <span className="text-suave"> (art. {p.articulo})</span>}
            </span>
            {p.importe !== null && <span className="shrink-0 tabular-nums">{pesos(p.importe)}</span>}
          </li>
        ))}
      </ol>
      {c.avisos.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-suave">
          {c.avisos.map((a) => (
            <li key={a}>{a}</li>
          ))}
        </ul>
      )}
      <p className="mt-3 text-xs text-suave">Con los valores de {c.normas.join(' y ')}.</p>
      {c.sin_confirmar.length > 0 && (
        <p className="mt-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          Es orientativo: {c.sin_confirmar.join(' y ')} todavía no está confirmada en «Valores de la OTA».
        </p>
      )}
    </section>
  );
}

function PagoYBonificaciones({ soloMensual = false }: { soloMensual?: boolean }) {
  return (
    <>
      {!soloMensual && (
        <>
          <label htmlFor="r-pago" className={ETIQUETA}>
            Forma de pago
          </label>
          <select id="r-pago" name="pago" className={CLASE_CAMPO}>
            <option value="mensual">Por mes</option>
            <option value="semestral">Primer semestre por adelantado</option>
            <option value="anual">Todo el año por adelantado</option>
          </select>
        </>
      )}
      <fieldset className="mt-4">
        <legend className="text-sm font-medium">Bonificaciones que le corresponden</legend>
        <label className={CASILLA}>
          <input type="checkbox" name="responsable" className="mt-1" />
          Vecino Responsable (sin deuda exigible al cierre del año anterior)
        </label>
        <label className={CASILLA}>
          <input type="checkbox" name="riva" className="mt-1" />
          Adherido a la Tarjeta RIVA+
        </label>
        <label className={CASILLA}>
          <input type="checkbox" name="electronico" className="mt-1" />
          Paga por la página web del municipio
        </label>
      </fieldset>
    </>
  );
}

function Inmueble({ fecha }: { fecha: string }) {
  const [ph, setPh] = useState(false);
  const [baldio, setBaldio] = useState(false);
  const [categoria, setCategoria] = useState('');
  const exenta = categoria === 'A';
  return (
    <Formulario fecha={fecha} accion={calcularInmueble}>
      <label htmlFor="r-categoria" className="block text-sm font-medium">
        Categoría del inmueble
      </label>
      <select
        id="r-categoria"
        name="categoria"
        required
        value={categoria}
        onChange={(e) => setCategoria(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="">Elegí una</option>
        <option value="A">A (exenta)</option>
        {['B', 'C', 'D', 'E', 'F'].map((c) => (
          <option key={c}>{c}</option>
        ))}
      </select>
      {!exenta && (
        <>
          <label className={`${CASILLA} mt-4`}>
            <input
              type="checkbox"
              name="propiedad_horizontal"
              checked={ph}
              onChange={(e) => setPh(e.target.checked)}
              className="mt-1"
            />
            Es propiedad horizontal (PH)
          </label>
          <label className={CASILLA}>
            <input
              type="checkbox"
              name="baldio"
              checked={baldio}
              onChange={(e) => setBaldio(e.target.checked)}
              className="mt-1"
            />
            Es un baldío
          </label>
          {!ph && !baldio && (
            <>
              <label htmlFor="r-excedentes" className={ETIQUETA}>
                Unidades excedentes <span className="font-normal text-suave">(si tiene más de una sin subdividir)</span>
              </label>
              <input
                id="r-excedentes"
                name="unidades_excedentes"
                inputMode="numeric"
                placeholder="Ej.: 2"
                className={CLASE_CAMPO}
              />
            </>
          )}
          <PagoYBonificaciones />
        </>
      )}
    </Formulario>
  );
}

const POR_INGRESOS = new Set(['agropecuaria', 'frutas', 'minas']);

function Comercio({ fecha, regimenes }: { fecha: string; regimenes: RegimenApi[] }) {
  const [regimen, setRegimen] = useState('monotributo');
  const [alta, setAlta] = useState(false);
  const mono = regimen === 'monotributo';
  const elegido = regimenes.find((r) => r.codigo === regimen);
  const pideImporte = ['general', 'bebidas', 'combustibles'].includes(regimen) || POR_INGRESOS.has(regimen);
  const etiquetaImporte =
    regimen === 'combustibles'
      ? 'Margen del mes (venta menos compra)'
      : POR_INGRESOS.has(regimen)
        ? 'Ingresos brutos del mes'
        : 'Facturación mensual';
  return (
    <Formulario fecha={fecha} accion={calcularComercio}>
      <label htmlFor="r-regimen" className="block text-sm font-medium">
        Régimen
      </label>
      <select
        id="r-regimen"
        name="regimen"
        value={regimen}
        onChange={(e) => setRegimen(e.target.value)}
        className={CLASE_CAMPO}
      >
        {regimenes.map((r) => (
          <option key={r.codigo} value={r.codigo}>
            {r.nombre}
          </option>
        ))}
      </select>
      {mono && (
        <>
          <label htmlFor="r-mono" className={ETIQUETA}>
            Categoría de monotributo en ARCA
          </label>
          <select id="r-mono" name="categoria" required defaultValue="" className={CLASE_CAMPO}>
            <option value="">Elegí una</option>
            {[...'ABCDEFGHIJK'].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
          <label className={`${CASILLA} mt-4`}>
            <input
              type="checkbox"
              name="alta_nueva"
              checked={alta}
              onChange={(e) => setAlta(e.target.checked)}
              className="mt-1"
            />
            Es un alta nueva y está en los primeros meses exentos
          </label>
        </>
      )}
      {pideImporte && (
        <>
          <label htmlFor="r-facturacion" className={ETIQUETA}>
            {etiquetaImporte}
          </label>
          <input
            id="r-facturacion"
            name="facturacion"
            inputMode="decimal"
            required
            placeholder="Ej.: 25.000.000"
            className={CLASE_CAMPO}
          />
        </>
      )}
      {regimen === 'educativo' && (
        <>
          <label htmlFor="r-alumnos" className={ETIQUETA}>
            Cantidad de alumnos
          </label>
          <input
            id="r-alumnos"
            name="alumnos"
            inputMode="numeric"
            required
            placeholder="Ej.: 180"
            className={CLASE_CAMPO}
          />
        </>
      )}
      {elegido?.lleva_zona && (
        <>
          <label htmlFor="r-zona" className={ETIQUETA}>
            Zona del comercio
          </label>
          <select id="r-zona" name="zona" required defaultValue="" className={CLASE_CAMPO}>
            <option value="">Elegí una</option>
            <option value="A">Zona A</option>
            <option value="B">Zona B</option>
          </select>
        </>
      )}
      {!(mono && alta) && <PagoYBonificaciones soloMensual={POR_INGRESOS.has(regimen)} />}
    </Formulario>
  );
}

function Arancel({ fecha, grupos, aranceles }: { fecha: string; grupos: Record<string, string>; aranceles: ValorApi[] }) {
  const lista = porGrupo(grupos, aranceles);
  const [grupo, setGrupo] = useState(lista[0]?.titulo ?? '');
  const [codigo, setCodigo] = useState('');
  const elegido = aranceles.find((a) => a.codigo === codigo);
  return (
    <Formulario fecha={fecha} accion={calcularArancel}>
      <label htmlFor="r-grupo" className="block text-sm font-medium">
        Rubro
      </label>
      <select
        id="r-grupo"
        value={grupo}
        onChange={(e) => {
          setGrupo(e.target.value);
          setCodigo('');
        }}
        className={CLASE_CAMPO}
      >
        {lista.map((g) => (
          <option key={g.titulo}>{g.titulo}</option>
        ))}
      </select>
      <label htmlFor="r-codigo" className={ETIQUETA}>
        Arancel
      </label>
      <select
        id="r-codigo"
        name="codigo"
        required
        value={codigo}
        onChange={(e) => setCodigo(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="">Elegí uno</option>
        {lista
          .find((g) => g.titulo === grupo)
          ?.valores.map((a) => (
            <option key={a.codigo} value={a.codigo}>
              {a.nombre}
            </option>
          ))}
      </select>
      {elegido && (
        <p className="mt-2 text-sm text-suave">
          {elegido.valor !== null && valorVisible(elegido.tipo, elegido.valor)}
          {elegido.multiplicadores.length > 0 && ` × ${elegido.multiplicadores.map((m) => m.nombre.toLowerCase()).join(' × ')}`}
          {elegido.articulo && ` (art. ${elegido.articulo})`}
        </p>
      )}
      {elegido?.multiplicadores.map((m, i) => (
        <div key={`${codigo}-${i}`}>
          <label htmlFor={`r-cantidad-${i}`} className={ETIQUETA}>
            {m.nombre} <span className="font-normal text-suave">({ETIQUETA_MODO[m.modo]})</span>
          </label>
          <input
            id={`r-cantidad-${i}`}
            name="cantidad"
            required
            inputMode={m.modo === 'entera' ? 'numeric' : 'decimal'}
            className={CLASE_CAMPO}
          />
        </div>
      ))}
    </Formulario>
  );
}
