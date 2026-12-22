'use client';

import { Plus, Trash2 } from 'lucide-react';
import Link from 'next/link';
import { useActionState, useState } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { CLASE_BOTON_PRINCIPAL, CLASE_CAMPO } from '@/components/Modal';
import { porGrupo } from '@/lib/bancos';
import type { EstadoAccion } from '@/lib/contabilidad';
import { type CuentaDiarioApi, type LineaFormulario, deCentavos, totalesFormulario } from '@/lib/diario';
import { pesos } from '@/lib/presupuesto';

import { registrarAsiento } from '../../acciones-diario';

const VACIA: LineaFormulario = { cuenta: '', debe: '', haber: '', detalle: '' };

export function FormularioAsiento({ cuentas, hoy }: { cuentas: CuentaDiarioApi[]; hoy: string }) {
  const [lineas, setLineas] = useState<LineaFormulario[]>([VACIA, VACIA]);
  // Campos controlados: React vacía los campos sueltos de un formulario después de cada envío, y
  // ante un error la persona no tiene que volver a escribirlos.
  const [fecha, setFecha] = useState(hoy);
  const [concepto, setConcepto] = useState('');
  const [estado, accion, enviando] = useActionState<EstadoAccion | null, FormData>(async (a, d) => {
    const r = await registrarAsiento(a, d);
    if (r.ok) {
      setLineas([VACIA, VACIA]);
      setConcepto('');
    }
    return r;
  }, null);
  const t = totalesFormulario(lineas);
  const diferencia = t.debe - t.haber;
  const cambiar = (i: number, campo: keyof LineaFormulario, valor: string) =>
    setLineas((ls) => ls.map((l, j) => (j === i ? { ...l, [campo]: valor } : l)));
  const grupos = porGrupo(cuentas);

  if (cuentas.length === 0) {
    return (
      <p className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
        No hay cuentas para usar: cargá las cuentas patrimoniales en{' '}
        <Link href="/contabilidad/cuentas-patrimoniales" className="underline">
          Cuentas patrimoniales
        </Link>
        .
      </p>
    );
  }

  return (
    <form action={accion} className="space-y-4 rounded-lg border border-borde bg-white p-4">
      <input type="hidden" name="lineas" value={JSON.stringify(lineas)} />
      <fieldset className="grid gap-3 sm:grid-cols-[12rem_1fr]">
        <legend className="sr-only">Datos del asiento</legend>
        <div>
          <label htmlFor="a-fecha" className="block text-sm font-medium">
            Fecha
          </label>
          <CampoFecha id="a-fecha" name="fecha" required max={hoy} value={fecha} alCambiar={setFecha} className={CLASE_CAMPO} />
        </div>
        <div>
          <label htmlFor="a-concepto" className="block text-sm font-medium">
            Concepto
          </label>
          <input
            id="a-concepto"
            name="concepto"
            required
            minLength={3}
            maxLength={300}
            value={concepto}
            onChange={(e) => setConcepto(e.target.value)}
            placeholder="Por ejemplo: Saldo inicial de la cuenta Banco San Juan"
            className={CLASE_CAMPO}
          />
        </div>
      </fieldset>

      <fieldset>
        <legend className="text-sm font-medium">Líneas</legend>
        <ul className="mt-2 space-y-3">
          {lineas.map((l, i) => (
            <li key={i} className="grid gap-2 rounded-md border border-borde p-3 md:grid-cols-[1fr_9rem_9rem_auto]">
              <div className="md:col-span-1">
                <label htmlFor={`l-cuenta-${i}`} className="block text-xs text-suave">
                  Cuenta (línea {i + 1})
                </label>
                <select
                  id={`l-cuenta-${i}`}
                  value={l.cuenta}
                  onChange={(e) => cambiar(i, 'cuenta', e.target.value)}
                  className={CLASE_CAMPO}
                >
                  <option value="">Elegí la cuenta…</option>
                  {grupos.map(([grupo, cs]) => (
                    <optgroup key={grupo} label={grupo}>
                      {cs.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.codigo} {c.nombre}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor={`l-debe-${i}`} className="block text-xs text-suave">
                  Debe
                </label>
                <input
                  id={`l-debe-${i}`}
                  inputMode="decimal"
                  value={l.debe}
                  onChange={(e) => cambiar(i, 'debe', e.target.value)}
                  placeholder="0,00"
                  className={`${CLASE_CAMPO} text-right`}
                />
              </div>
              <div>
                <label htmlFor={`l-haber-${i}`} className="block text-xs text-suave">
                  Haber
                </label>
                <input
                  id={`l-haber-${i}`}
                  inputMode="decimal"
                  value={l.haber}
                  onChange={(e) => cambiar(i, 'haber', e.target.value)}
                  placeholder="0,00"
                  className={`${CLASE_CAMPO} text-right`}
                />
              </div>
              <div className="flex items-end">
                <button
                  type="button"
                  disabled={lineas.length <= 2}
                  onClick={() => setLineas((ls) => ls.filter((_, j) => j !== i))}
                  className="inline-flex items-center gap-1 rounded-md border border-borde px-3 py-2 text-sm disabled:opacity-40"
                >
                  <Trash2 aria-hidden className="size-4" />
                  Quitar<span className="sr-only"> la línea {i + 1}</span>
                </button>
              </div>
              <div className="md:col-span-4">
                <label htmlFor={`l-detalle-${i}`} className="block text-xs text-suave">
                  Detalle (opcional)
                </label>
                <input
                  id={`l-detalle-${i}`}
                  value={l.detalle}
                  maxLength={200}
                  onChange={(e) => cambiar(i, 'detalle', e.target.value)}
                  className={CLASE_CAMPO}
                />
              </div>
            </li>
          ))}
        </ul>
        <button
          type="button"
          onClick={() => setLineas((ls) => [...ls, VACIA])}
          className="mt-3 inline-flex items-center gap-1 rounded-md border border-borde px-3 py-1.5 text-sm"
        >
          <Plus aria-hidden className="size-4" />
          Agregar línea
        </button>
      </fieldset>

      <div aria-live="polite" className="rounded-md bg-fondo p-3 text-sm">
        <p>
          Debe: <strong>{pesos(deCentavos(t.debe))}</strong> · Haber: <strong>{pesos(deCentavos(t.haber))}</strong>
          {diferencia === 0n && t.debe > 0n ? (
            <span className="ml-2 text-exito">Balancea</span>
          ) : (
            <span className="ml-2 text-error">Diferencia: {pesos(deCentavos(diferencia < 0n ? -diferencia : diferencia))}</span>
          )}
        </p>
        {t.invalidas.length > 0 && (
          <p className="text-error">Revisá el importe de la línea {t.invalidas.join(', ')} (por ejemplo, 1.234,56).</p>
        )}
      </div>

      {estado && (
        <p role={estado.ok ? 'status' : 'alert'} className={`text-sm ${estado.ok ? 'text-exito' : 'text-error'}`}>
          {estado.mensaje}{' '}
          {estado.ok && (
            <Link href="/contabilidad/diario" className="underline">
              Ver el libro diario
            </Link>
          )}
        </p>
      )}
      <div className="flex justify-end">
        <button type="submit" disabled={enviando} className={CLASE_BOTON_PRINCIPAL}>
          {enviando ? 'Registrando…' : 'Registrar asiento'}
        </button>
      </div>
    </form>
  );
}
