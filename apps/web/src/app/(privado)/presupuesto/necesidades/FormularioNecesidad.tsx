'use client';

import { Pencil, Plus } from 'lucide-react';
import { useActionState, useMemo, useState } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO, Modal } from '@/components/Modal';
import {
  aDecimal,
  aTexto,
  type EstadoAccion,
  type ItemCatalogoApi,
  type NecesidadApi,
  pesosNumero,
  type SectorBreve,
} from '@/lib/presupuesto';

import { guardarNecesidad } from '../acciones';
import { useAviso } from '../Avisos';

const PRIORIDADES = [
  { valor: 'alta', etiqueta: 'Alta' },
  { valor: 'media', etiqueta: 'Media' },
  { valor: 'baja', etiqueta: 'Baja' },
];

function Campo({
  id,
  etiqueta,
  ayuda,
  children,
  opcional,
}: {
  id: string;
  etiqueta: string;
  ayuda?: string;
  opcional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">
        {etiqueta}
        {opcional && <span className="font-normal text-suave"> (opcional)</span>}
      </label>
      {children}
      {ayuda && <p className="mt-1 text-xs text-suave">{ayuda}</p>}
    </div>
  );
}

/** Botón y formulario para cargar (sin `necesidad`) o corregir una necesidad. */
export function FormularioNecesidad({
  anio,
  sectores,
  catalogo,
  necesidad,
}: {
  anio: number;
  sectores: SectorBreve[];
  catalogo: ItemCatalogoApi[];
  necesidad?: NecesidadApi;
}) {
  const [abierto, setAbierto] = useState(false);
  const avisar = useAviso();
  const [estado, accion, guardando] = useActionState<EstadoAccion | null, FormData>(async (anterior, datos) => {
    const r = await guardarNecesidad(anterior, datos);
    if (r.ok) {
      setAbierto(false);
      avisar(r.mensaje);
    }
    return r;
  }, null);

  const activos = (c: string) => catalogo.filter((i) => i.categoria === c && i.activo);
  const tipos = activos('tipo');
  const [tipo, setTipo] = useState(necesidad?.tipo ?? '');
  const rubros = activos('rubro').filter((r) => r.tipo_padre === tipo);
  const frecuencias = activos('frecuencia');
  const [cantidad, setCantidad] = useState(aTexto(necesidad?.cantidad));
  const [frecuencia, setFrecuencia] = useState(necesidad?.frecuencia ?? '');
  const [unitario, setUnitario] = useState(aTexto(necesidad?.costo_unitario));
  const [manual, setManual] = useState(necesidad?.costo_total_manual ?? false);

  // Vista previa del cálculo. El importe que vale es el que calcula y guarda la API.
  const calculado = useMemo(() => {
    const c = aDecimal(cantidad);
    const u = aDecimal(unitario);
    const m = frecuencias.find((f) => f.valor === frecuencia)?.multiplicador;
    if (c === null || u === null || !m) return null;
    return { anual: Number(c) * Number(m), total: Number(c) * Number(m) * Number(u), veces: Number(m) };
  }, [cantidad, unitario, frecuencia, frecuencias]);

  const sufijo = necesidad?.id ?? 'nueva';
  const ident = (c: string) => `${c}-${sufijo}`;

  return (
    <>
      <button
        type="button"
        onClick={() => setAbierto(true)}
        className={
          necesidad
            ? 'inline-flex items-center gap-1 rounded-md border border-borde bg-white px-3 py-1.5 text-sm hover:bg-fondo'
            : 'inline-flex items-center gap-1 rounded-md bg-marca-600 px-3 py-2 text-sm font-medium text-white'
        }
      >
        {necesidad ? <Pencil aria-hidden className="size-4" /> : <Plus aria-hidden className="size-4" />}
        {necesidad ? 'Modificar' : 'Nueva necesidad'}
        {necesidad && <span className="sr-only"> la necesidad {necesidad.descripcion}</span>}
      </button>
      <Modal
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
        idTitulo={`t-necesidad-${sufijo}`}
        titulo={necesidad ? 'Corregir necesidad' : `Nueva necesidad para ${anio}`}
        ancho="48rem"
      >
        <form action={accion} className="space-y-5">
          {necesidad && <input type="hidden" name="id" value={necesidad.id} />}
          <input type="hidden" name="anio" value={anio} />
          {necesidad?.estado === 'devuelta' && necesidad.observacion_hacienda && (
            <p className="mt-3 rounded-md bg-red-50 p-2 text-sm text-error">
              Hacienda pide: {necesidad.observacion_hacienda}
            </p>
          )}

          <fieldset className="mt-3 grid gap-3 sm:grid-cols-3">
            <legend className="mb-2 text-sm font-semibold text-marca-700">Quién lo pide</legend>
            <Campo id={ident('sector')} etiqueta="Sector">
              <select
                id={ident('sector')}
                name="sector_codigo"
                required
                defaultValue={necesidad?.sector_codigo ?? (sectores.length === 1 ? sectores[0]?.codigo : '')}
                className={CLASE_CAMPO}
              >
                {sectores.length > 1 && <option value="">Elegí el sector</option>}
                {sectores.map((s) => (
                  <option key={s.codigo} value={s.codigo}>
                    {s.nombre}
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={ident('dependencia')} etiqueta="Dependencia" opcional>
              <input
                id={ident('dependencia')}
                name="dependencia"
                maxLength={240}
                defaultValue={necesidad?.dependencia}
                placeholder="Ej.: Dirección de Servicios Públicos"
                className={CLASE_CAMPO}
              />
            </Campo>
            <Campo id={ident('programa')} etiqueta="Programa, actividad o proyecto" opcional>
              <input
                id={ident('programa')}
                name="programa"
                maxLength={240}
                defaultValue={necesidad?.programa}
                className={CLASE_CAMPO}
              />
            </Campo>
          </fieldset>

          <fieldset className="grid gap-3 sm:grid-cols-3">
            <legend className="mb-2 text-sm font-semibold text-marca-700">Qué se necesita</legend>
            <Campo id={ident('tipo')} etiqueta="Tipo de necesidad">
              <select
                id={ident('tipo')}
                name="tipo"
                required
                value={tipo}
                onChange={(e) => setTipo(e.target.value)}
                className={CLASE_CAMPO}
              >
                <option value="">Elegí el tipo</option>
                {tipos.map((t) => (
                  <option key={t.id} value={t.valor}>
                    {t.valor}
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={ident('rubro')} etiqueta="Rubro" ayuda={tipo ? undefined : 'Primero elegí el tipo.'}>
              <select
                id={ident('rubro')}
                name="rubro"
                required
                defaultValue={necesidad?.rubro ?? ''}
                key={tipo}
                disabled={!tipo}
                className={CLASE_CAMPO}
              >
                <option value="">Elegí el rubro</option>
                {rubros.map((r) => (
                  <option key={r.id} value={r.valor}>
                    {r.valor}
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={ident('prioridad')} etiqueta="Prioridad">
              <select
                id={ident('prioridad')}
                name="prioridad"
                required
                defaultValue={necesidad?.prioridad ?? 'media'}
                className={CLASE_CAMPO}
              >
                {PRIORIDADES.map((p) => (
                  <option key={p.valor} value={p.valor}>
                    {p.etiqueta}
                  </option>
                ))}
              </select>
            </Campo>
            <div className="sm:col-span-3">
              <Campo id={ident('descripcion')} etiqueta="Descripción" ayuda="Qué se necesita, con el detalle suficiente para cotizarlo.">
                <textarea
                  id={ident('descripcion')}
                  name="descripcion"
                  required
                  minLength={3}
                  maxLength={4000}
                  rows={2}
                  defaultValue={necesidad?.descripcion}
                  className={CLASE_CAMPO}
                />
              </Campo>
            </div>
            <div className="sm:col-span-3">
              <Campo
                id={ident('fundamentacion')}
                etiqueta="Fundamentación"
                ayuda="Para qué se necesita. Es obligatoria para enviarla a Hacienda."
              >
                <textarea
                  id={ident('fundamentacion')}
                  name="fundamentacion"
                  maxLength={4000}
                  rows={2}
                  defaultValue={necesidad?.fundamentacion}
                  className={CLASE_CAMPO}
                />
              </Campo>
            </div>
          </fieldset>

          <fieldset className="grid gap-3 sm:grid-cols-4">
            <legend className="mb-2 text-sm font-semibold text-marca-700">Cantidad y costo</legend>
            <Campo id={ident('cantidad')} etiqueta="Cantidad por vez">
              <input
                id={ident('cantidad')}
                name="cantidad"
                required
                inputMode="decimal"
                value={cantidad}
                onChange={(e) => setCantidad(e.target.value)}
                className={CLASE_CAMPO}
              />
            </Campo>
            <Campo id={ident('unidad')} etiqueta="Unidad de medida">
              <select id={ident('unidad')} name="unidad" required defaultValue={necesidad?.unidad ?? ''} className={CLASE_CAMPO}>
                <option value="">Elegí</option>
                {activos('unidad').map((u) => (
                  <option key={u.id} value={u.valor}>
                    {u.valor}
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={ident('frecuencia')} etiqueta="Frecuencia">
              <select
                id={ident('frecuencia')}
                name="frecuencia"
                required
                value={frecuencia}
                onChange={(e) => setFrecuencia(e.target.value)}
                className={CLASE_CAMPO}
              >
                <option value="">Elegí</option>
                {frecuencias.map((f) => (
                  <option key={f.id} value={f.valor}>
                    {f.valor} ({Number(f.multiplicador)} {Number(f.multiplicador) === 1 ? 'vez' : 'veces'} por año)
                  </option>
                ))}
              </select>
            </Campo>
            <Campo id={ident('unitario')} etiqueta="Costo unitario ($)">
              <input
                id={ident('unitario')}
                name="costo_unitario"
                required
                inputMode="decimal"
                placeholder="Ej.: 1.500,50"
                value={unitario}
                onChange={(e) => setUnitario(e.target.value)}
                className={CLASE_CAMPO}
              />
            </Campo>
            <p className="rounded-md bg-fondo p-2 text-sm sm:col-span-4" aria-live="polite">
              {calculado
                ? `Cantidad anual: ${calculado.anual.toLocaleString('es-AR')} · Costo anual calculado: ${pesosNumero(calculado.total)}`
                : 'Completá cantidad, frecuencia y costo unitario para ver el costo anual.'}
            </p>
            <div className="sm:col-span-4">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" name="manual" checked={manual} onChange={(e) => setManual(e.target.checked)} />
                El costo total no es cantidad por costo unitario (por ejemplo, un presupuesto cerrado)
              </label>
            </div>
            {manual && (
              <>
                <Campo id={ident('total')} etiqueta="Costo total excepcional ($)">
                  <input
                    id={ident('total')}
                    name="costo_total_manual"
                    required
                    inputMode="decimal"
                    defaultValue={necesidad?.costo_total_manual ? aTexto(necesidad.costo_total) : ''}
                    className={CLASE_CAMPO}
                  />
                </Campo>
                <div className="sm:col-span-3">
                  <Campo id={ident('motivo')} etiqueta="Motivo">
                    <input
                      id={ident('motivo')}
                      name="motivo_costo_manual"
                      required
                      minLength={3}
                      maxLength={1000}
                      defaultValue={necesidad?.motivo_costo_manual}
                      className={CLASE_CAMPO}
                    />
                  </Campo>
                </div>
              </>
            )}
            <div className="sm:col-span-4">
              <Campo id={ident('fuente')} etiqueta="Fuente o antecedente del precio" opcional>
                <input
                  id={ident('fuente')}
                  name="fuente_costo"
                  maxLength={240}
                  placeholder="Ej.: cotización del proveedor, compra anterior"
                  defaultValue={necesidad?.fuente_costo}
                  className={CLASE_CAMPO}
                />
              </Campo>
            </div>
          </fieldset>

          <fieldset className="grid gap-3 sm:grid-cols-2">
            <legend className="mb-2 text-sm font-semibold text-marca-700">Otros datos</legend>
            <Campo id={ident('ubicacion')} etiqueta="Lugar de entrega o ejecución" opcional>
              <input
                id={ident('ubicacion')}
                name="ubicacion"
                maxLength={240}
                defaultValue={necesidad?.ubicacion}
                className={CLASE_CAMPO}
              />
            </Campo>
            <Campo id={ident('observaciones')} etiqueta="Observaciones" opcional>
              <input
                id={ident('observaciones')}
                name="observaciones"
                maxLength={4000}
                defaultValue={necesidad?.observaciones}
                className={CLASE_CAMPO}
              />
            </Campo>
          </fieldset>

          {estado && !estado.ok && (
            <p role="alert" className="text-sm text-error">
              {estado.mensaje}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAbierto(false)} className={CLASE_BOTON_SECUNDARIO}>
              Cancelar
            </button>
            <button type="submit" disabled={guardando} className={CLASE_BOTON_PRINCIPAL}>
              {guardando ? 'Guardando…' : 'Guardar borrador'}
            </button>
          </div>
        </form>
      </Modal>
    </>
  );
}
