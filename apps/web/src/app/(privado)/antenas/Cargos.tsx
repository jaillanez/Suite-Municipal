'use client';

import Link from 'next/link';
import { useId, useState, useTransition } from 'react';

import { CampoFecha } from '@/components/CampoFecha';
import { Modal } from '@/components/Modal';
import { PorPaginas } from '@/components/PorPaginas';
import {
  type AccesoAntenasApi,
  type CargoApi,
  debe,
  MARCA_BOLETA,
  MARCA_CARGO,
  type PropuestaApi,
  sumar,
  vaEnPlan,
} from '@/lib/antenas';
import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/lib/clases';
import { fechaCalendario, hoySanJuan, sumarDias } from '@/lib/fechas';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import { anularCargo, calcularPlan, crearPlan, emitirBoleta, type PedidoPlan } from './acciones';
import { Estado, Vacio } from './Partes';

interface Reglas {
  soloVencidas: boolean;
  cuotasMaximas: number;
  diasPrimera: number;
}

/** Lo que se debe y lo que ya se pagó. Se marca y se hace una boleta o un plan de pago. */
export function Cargos({
  cargos,
  acceso,
  plan,
  conAntena = false,
}: {
  cargos: CargoApi[];
  acceso: AccesoAntenasApi;
  /** Sin esto no se arman planes desde acá. */
  plan?: Reglas;
  conAntena?: boolean;
}) {
  const [marcados, setMarcados] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [ocupado, iniciar] = useTransition();
  const [armando, setArmando] = useState(false);
  // Primero lo que falta pagar.
  const ordenados = [...cargos].sort((a, b) => Number(debe(b)) - Number(debe(a)) || a.anio - b.anio);
  const elegidos = cargos.filter((c) => marcados.includes(c.id) && debe(c));
  const conBoleta = elegidos.find((c) => c.boleta);
  const puedePlan = plan && acceso.planes && elegidos.length > 0 && elegidos.every((c) => vaEnPlan(c, plan.soloVencidas));
  if (cargos.length === 0) return <Vacio>Todavía no hay nada cargado para pagar.</Vacio>;

  const emitir = () =>
    iniciar(async () => {
      const r = await emitirBoleta(elegidos.map((c) => c.id));
      if (r && !r.ok) setError(r.mensaje);
    });

  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-md border border-borde bg-white">
        <PorPaginas
          className="w-full text-sm"
          porPagina={8}
          encabezado={
            <thead className="bg-fondo text-left text-suave">
              <tr>
                <th className="w-8 px-3 py-2">
                  <span className="sr-only">Elegir</span>
                </th>
                <th className="px-3 py-2 font-medium">Concepto</th>
                <th className="px-3 py-2 font-medium max-sm:hidden">Vence</th>
                <th className="px-3 py-2 text-right font-medium">A hoy</th>
                <th className="px-3 py-2 font-medium max-sm:hidden">Estado</th>
              </tr>
            </thead>
          }
          renglones={ordenados.map((c) => (
            <tr key={c.id} className="border-t border-borde align-top">
              <td className="px-3 py-2">
                {debe(c) && (acceso.emite || acceso.planes) && (
                  <input
                    type="checkbox"
                    className="size-4"
                    aria-label={`Elegir ${c.detalle}${conAntena ? `, antena ${c.antena}` : ''}`}
                    checked={marcados.includes(c.id)}
                    onChange={(e) => {
                      setError('');
                      setMarcados(e.target.checked ? [...marcados, c.id] : marcados.filter((x) => x !== c.id));
                    }}
                  />
                )}
              </td>
              <td className="px-3 py-2">
                {c.detalle}
                {conAntena && (
                  <Link href={`/antenas/${c.antena_id}`} className="block text-xs text-marca-700 underline">
                    Antena {c.antena}
                  </Link>
                )}
                {c.motivo_anulacion && <span className="block text-xs text-suave">{c.motivo_anulacion}</span>}
                {c.plan_id && (
                  <Link href={`/antenas/planes/${c.plan_id}`} className="block text-xs text-marca-700 underline">
                    Plan {c.plan}
                  </Link>
                )}
                {c.boleta && (
                  <Link href={`/antenas/boletas/${c.boleta.id}`} className="block text-xs text-marca-700 underline">
                    Boleta {c.boleta.numero} ({MARCA_BOLETA[c.boleta.estado].etiqueta.toLowerCase()})
                  </Link>
                )}
                <span className="mt-1 block sm:hidden">
                  <Estado marca={MARCA_CARGO[c.estado]} />
                </span>
              </td>
              <td className="whitespace-nowrap px-3 py-2 max-sm:hidden">
                {c.vence_el ? fechaCalendario(c.vence_el) : 'Antes de habilitar'}
              </td>
              <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                {pesos(c.total)}
                {Number(c.interes) > 0 && (
                  <span className="block text-xs text-suave">Incluye {pesos(c.interes)} de interés</span>
                )}
              </td>
              <td className="px-3 py-2 max-sm:hidden">
                <Estado marca={MARCA_CARGO[c.estado]} />
              </td>
            </tr>
          ))}
        />
      </div>
      {(acceso.emite || acceso.planes) && cargos.some(debe) && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-borde bg-white p-3 text-sm">
          <p className="mr-auto" aria-live="polite">
            {elegidos.length === 0 ? (
              'Marcá lo que se va a pagar.'
            ) : (
              <>
                Elegiste {elegidos.length}: <strong className="tabular-nums">{pesos(sumar(elegidos.map((c) => c.total)))}</strong> a hoy
              </>
            )}
          </p>
          {elegidos.length === 1 && acceso.anula && !conBoleta && elegidos[0] && (
            <Accion
              accion={anularCargo}
              ocultos={{ id: elegidos[0].id }}
              texto="Anular"
              titulo={`Anular «${elegidos[0].detalle}»`}
              descripcion="Deja de deberse. Queda en la lista como anulado."
              observacion="obligatoria"
              etiquetaObservacion="Motivo"
              variante="peligro"
            />
          )}
          {plan && acceso.planes && (
            <button type="button" disabled={!puedePlan} onClick={() => setArmando(true)} className={`${CLASE_BOTON_SECUNDARIO} disabled:opacity-50`}>
              Armar plan de pago
            </button>
          )}
          {acceso.emite && (
            <button
              type="button"
              disabled={ocupado || elegidos.length === 0 || !!conBoleta}
              onClick={emitir}
              className={CLASE_BOTON_PRINCIPAL}
            >
              {ocupado ? 'Emitiendo…' : 'Emitir boleta'}
            </button>
          )}
          {conBoleta && <p className="w-full text-xs text-suave">«{conBoleta.detalle}» ya tiene una boleta para pagar.</p>}
          {plan && elegidos.length > 0 && !puedePlan && acceso.planes && (
            <p className="w-full text-xs text-suave">
              El plan de pago es para {plan.soloVencidas ? 'deuda vencida' : 'deuda'} de inspecciones anuales, no para una habilitación.
            </p>
          )}
          {error && (
            <p role="alert" className="w-full text-error">
              {error}
            </p>
          )}
        </div>
      )}
      {plan && (
        <Modal abierto={armando} alCerrar={() => setArmando(false)} idTitulo="armar-plan" titulo="Armar plan de pago" ancho="40rem">
          <ArmarPlan cargos={elegidos.map((c) => c.id)} reglas={plan} cerrar={() => setArmando(false)} />
        </Modal>
      )}
    </div>
  );
}

function ArmarPlan({ cargos, reglas, cerrar }: { cargos: string[]; reglas: Reglas; cerrar: () => void }) {
  const id = useId();
  const [modalidad, setModalidad] = useState<'normal' | 'contado'>('normal');
  const [cuotas, setCuotas] = useState(Math.min(6, reglas.cuotasMaximas));
  const [primera, setPrimera] = useState(sumarDias(hoySanJuan(), reglas.diasPrimera));
  const [hecho, setHecho] = useState<{ pedido: PedidoPlan; p: PropuestaApi } | null>(null);
  const [error, setError] = useState('');
  const [ocupado, iniciar] = useTransition();
  const cambiar = () => {
    setHecho(null);
    setError('');
  };

  const calcular = () =>
    iniciar(async () => {
      const pedido = { cargos, modalidad, cuotas: modalidad === 'contado' ? 1 : cuotas, primera: modalidad === 'contado' ? null : primera || null };
      const r = await calcularPlan(pedido);
      setError(r.ok ? '' : r.mensaje);
      setHecho(r.ok ? { pedido, p: r.datos } : null);
    });
  const confirmar = () =>
    iniciar(async () => {
      if (!hecho) return;
      const r = await crearPlan(hecho.pedido, hecho.p.total);
      if (r && !r.ok) setError(r.mensaje);
    });

  const p = hecho?.p;
  const ultima = p?.cuotas.at(-1);
  return (
    <div className="mt-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="font-medium">
          Forma de pago
          <select
            value={modalidad}
            onChange={(e) => {
              setModalidad(e.target.value === 'contado' ? 'contado' : 'normal');
              cambiar();
            }}
            className={`${CLASE_CAMPO} font-normal`}
          >
            <option value="normal">En cuotas</option>
            <option value="contado">Contado, con quita</option>
          </select>
        </label>
        {modalidad === 'normal' && (
          <>
            <label className="font-medium">
              Cuotas
              <select
                value={cuotas}
                onChange={(e) => {
                  setCuotas(Number(e.target.value));
                  cambiar();
                }}
                className={`${CLASE_CAMPO} font-normal`}
              >
                {Array.from({ length: reglas.cuotasMaximas }, (_, i) => i + 1).map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <div>
              <label htmlFor={`${id}-primera`} className="font-medium">
                Primera cuota
              </label>
              <CampoFecha
                id={`${id}-primera`}
                className={`${CLASE_CAMPO} font-normal`}
                value={primera}
                alCambiar={(v) => {
                  setPrimera(v);
                  cambiar();
                }}
              />
            </div>
          </>
        )}
      </div>
      <div aria-live="polite">
        {p && (
          <div data-testid="propuesta" className="mt-4 rounded-md border border-borde bg-fondo p-3">
            <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 tabular-nums">
              <dt>Deuda</dt>
              <dd className="text-right">{pesos(p.capital)}</dd>
              <dt>Interés por mora a hoy</dt>
              <dd className="text-right">{pesos(p.interes_mora)}</dd>
              {Number(p.quita) > 0 && (
                <>
                  <dt>Quita por pagar de contado</dt>
                  <dd className="text-right">−{pesos(p.quita)}</dd>
                </>
              )}
              {modalidad === 'normal' && (
                <>
                  <dt>Financiación, {pesos(p.tasa).replace('$ ', '')} % anual</dt>
                  <dd className="text-right">{pesos(sumar(p.cuotas.map((c) => c.interes)))}</dd>
                </>
              )}
              <dt className="border-t border-borde pt-1 font-semibold">Total</dt>
              <dd className="border-t border-borde pt-1 text-right font-semibold">{pesos(p.total)}</dd>
            </dl>
            {p.cuotas[0] && ultima && (
              <p className="mt-2">
                {p.cuotas.length === 1
                  ? `Un pago de ${pesos(p.cuotas[0].importe)}, hasta el ${fechaCalendario(p.cuotas[0].vence_el)}.`
                  : `${p.cuotas.length} cuotas de ${pesos(p.cuotas[0].importe)}, desde el ${fechaCalendario(p.cuotas[0].vence_el)} hasta el ${fechaCalendario(ultima.vence_el)}.`}
              </p>
            )}
            {p.boletas.length > 0 && (
              <p className="mt-2 text-amber-900">Se anula lo que está sin pagar: boleta {p.boletas.join(', ')}.</p>
            )}
          </div>
        )}
        {error && (
          <p role="alert" className="mt-3 text-error">
            {error}
          </p>
        )}
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" onClick={cerrar} className={CLASE_BOTON_SECUNDARIO}>
          Cancelar
        </button>
        {p ? (
          <button type="button" onClick={confirmar} disabled={ocupado} className={CLASE_BOTON_PRINCIPAL}>
            {ocupado ? 'Guardando…' : 'Confirmar plan'}
          </button>
        ) : (
          <button type="button" onClick={calcular} disabled={ocupado} className={CLASE_BOTON_PRINCIPAL}>
            {ocupado ? 'Calculando…' : 'Calcular'}
          </button>
        )}
      </div>
    </div>
  );
}
