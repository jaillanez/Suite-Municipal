'use client';

import { useRouter } from 'next/navigation';
import { useRef, useState, useTransition } from 'react';

import { CLASE_BOTON_PRINCIPAL, CLASE_BOTON_SECUNDARIO, CLASE_CAMPO } from '@/components/Modal';
import { pesos } from '@/lib/presupuesto';
import {
  type CalculoApi,
  ETIQUETA_OBJETO,
  type HistorialApi,
  type ObjetoLiquidacion,
  sumar,
  type ValorApi,
} from '@/lib/rentas';

import { buscarHistorial, calcularArancel, emitirLiquidacion } from '../../acciones';
import { CamposArancel } from '../../CamposArancel';
import { Historial } from './Historial';

const ETIQUETA = 'mt-4 block text-sm font-medium';

const OBJETOS: Record<ObjetoLiquidacion, string> = {
  inmueble: 'Un inmueble',
  comercio: 'Un comercio',
  ninguno: 'Ninguno de los dos (por ejemplo, un sellado)',
};

interface Renglon {
  clave: number;
  codigo: string;
  nombre: string;
  cantidades: string[];
  calculo: CalculoApi;
}

const soloNumeros = (texto: string) => texto.replace(/\D/g, '');

/** Primero quién paga, con lo que ya pagó; después qué paga. Con `aviso` todavía no se puede
 * liquidar: queda la consulta de la persona. */
export function Formulario({
  hoy,
  grupos,
  aranceles,
  aviso,
}: {
  hoy: string;
  grupos: Record<string, string>;
  aranceles: ValorApi[];
  aviso?: string;
}) {
  const router = useRouter();
  const [renglones, setRenglones] = useState<Renglon[]>([]);
  const [errorArancel, setErrorArancel] = useState('');
  const [error, setError] = useState('');
  const [objeto, setObjeto] = useState<ObjetoLiquidacion | ''>('');
  const [documento, setDocumento] = useState('');
  const [nombre, setNombre] = useState('');
  const [historial, setHistorial] = useState<{ documento: string; datos: HistorialApi } | null>(null);
  const [errorBusqueda, setErrorBusqueda] = useState('');
  const buscado = useRef(''); // el último documento que se buscó
  const completado = useRef(''); // el nombre que puso la búsqueda, para no pisar uno escrito a mano
  const [buscando, buscar] = useTransition();
  const [calculando, calcular] = useTransition();
  const [emitiendo, emitir] = useTransition();
  const ultima = renglones[renglones.length - 1]?.clave ?? 0;

  function buscarPersona() {
    const doc = soloNumeros(documento);
    if (doc === buscado.current) return;
    if (doc.length < 7) {
      setErrorBusqueda('Escribí el DNI o CUIT, con 7 a 11 números.');
      return;
    }
    buscado.current = doc;
    setErrorBusqueda('');
    buscar(async () => {
      const r = await buscarHistorial(doc);
      if (buscado.current !== doc) return; // mientras tanto se buscó otro
      if (!r.ok) {
        buscado.current = '';
        setErrorBusqueda(r.mensaje);
        return;
      }
      setHistorial({ documento: doc, datos: r.historial });
      const anterior = completado.current;
      completado.current = r.historial.nombre;
      setNombre((actual) => (actual.trim() === '' || actual === anterior ? r.historial.nombre : actual));
    });
  }

  function agregar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    calcular(async () => {
      setErrorArancel('');
      const r = await calcularArancel(null, datos);
      if (!r.ok) {
        setErrorArancel(r.mensaje);
        return;
      }
      const codigo = String(datos.get('codigo'));
      setRenglones((todos) => [
        ...todos,
        {
          clave: (todos[todos.length - 1]?.clave ?? 0) + 1,
          codigo,
          nombre: aranceles.find((a) => a.codigo === codigo)?.nombre ?? codigo,
          cantidades: datos.getAll('cantidad').map(String),
          calculo: r.calculo,
        },
      ]);
    });
  }

  function enviar(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    if (renglones.length === 0) {
      setError('Agregá al menos un arancel.');
      return;
    }
    emitir(async () => {
      setError('');
      const r = await emitirLiquidacion({
        contribuyente: String(datos.get('contribuyente')),
        documento: String(datos.get('documento')),
        objeto: String(datos.get('objeto')),
        objeto_numero: String(datos.get('objeto_numero') ?? ''),
        referencia: String(datos.get('referencia')),
        renglones: renglones.map(({ codigo, cantidades }) => ({ codigo, cantidades })),
      });
      if (r.ok) router.push(`/rentas/liquidaciones/${r.id}`);
      else setError(r.mensaje);
    });
  }

  const actual = historial?.documento === soloNumeros(documento) ? historial.datos : null;

  return (
    <div className="grid items-start gap-5 lg:grid-cols-2" onChange={() => setError('')}>
      <div className="rounded-lg border border-borde bg-white p-4">
        <form id="f-emitir" onSubmit={enviar} aria-label="Quién paga">
          <h3 className="font-semibold">1. Quién paga</h3>
          <label htmlFor="n-doc" className="mt-3 block text-sm font-medium">
            DNI o CUIT
          </label>
          <div className="flex items-start gap-2">
            <input
              id="n-doc"
              name="documento"
              required
              maxLength={13}
              inputMode="numeric"
              autoComplete="off"
              value={documento}
              onChange={(e) => {
                setDocumento(e.target.value);
                setErrorBusqueda('');
              }}
              onBlur={() => documento.trim() && buscarPersona()}
              onKeyDown={(e) => {
                if (e.key !== 'Enter') return;
                e.preventDefault(); // busca, no emite
                buscarPersona();
              }}
              className={`${CLASE_CAMPO} max-w-56`}
            />
            <button type="button" onClick={buscarPersona} disabled={buscando} className={`mt-1 ${CLASE_BOTON_SECUNDARIO}`}>
              {buscando ? 'Buscando…' : 'Buscar'}
            </button>
          </div>
          {errorBusqueda && (
            <p role="alert" className="mt-2 text-sm text-error">
              {errorBusqueda}
            </p>
          )}
          {aviso ? (
            actual?.nombre && <p className="mt-3 font-medium">{actual.nombre}</p>
          ) : (
            <>
              <label htmlFor="n-contrib" className={ETIQUETA}>
                Nombre y apellido o razón social
              </label>
              <input
                id="n-contrib"
                name="contribuyente"
                required
                minLength={3}
                maxLength={200}
                autoComplete="off"
                value={nombre}
                onChange={(e) => setNombre(e.target.value)}
                className={CLASE_CAMPO}
              />
              <fieldset className="mt-4">
                <legend className="text-sm font-medium">El trámite es de</legend>
                {(Object.keys(OBJETOS) as ObjetoLiquidacion[]).map((o) => (
                  <label key={o} className="mt-1 flex items-start gap-2 text-sm">
                    <input
                      type="radio"
                      name="objeto"
                      value={o}
                      required
                      checked={objeto === o}
                      onChange={() => setObjeto(o)}
                      className="mt-1"
                    />
                    {OBJETOS[o]}
                  </label>
                ))}
              </fieldset>
              {(objeto === 'inmueble' || objeto === 'comercio') && (
                <>
                  <label htmlFor="n-objeto" className={ETIQUETA}>
                    {ETIQUETA_OBJETO[objeto]}
                  </label>
                  <input
                    key={objeto}
                    id="n-objeto"
                    name="objeto_numero"
                    required
                    maxLength={objeto === 'inmueble' ? 25 : 20}
                    inputMode={objeto === 'inmueble' ? 'numeric' : undefined}
                    aria-describedby={objeto === 'inmueble' ? 'n-objeto-ayuda' : undefined}
                    className={`${CLASE_CAMPO} max-w-72`}
                  />
                  {objeto === 'inmueble' && (
                    <p id="n-objeto-ayuda" className="mt-1 text-xs text-suave">
                      12 números, como en la boleta de inmuebles, o 15 con la nomenclatura nueva.
                    </p>
                  )}
                </>
              )}
              <label htmlFor="n-ref" className={ETIQUETA}>
                Referencia <span className="font-normal text-suave">(opcional)</span>
              </label>
              <input
                id="n-ref"
                name="referencia"
                maxLength={200}
                placeholder="Expediente, dirección…"
                className={CLASE_CAMPO}
              />
            </>
          )}
        </form>
        {actual && <Historial historial={actual} />}
      </div>
      <div className="rounded-lg border border-borde bg-white p-4">
        {aviso ? (
          <>
            <h3 className="font-semibold">2. Qué paga</h3>
            <p className="mt-3 text-sm">{aviso}</p>
          </>
        ) : (
          <>
            <form onSubmit={agregar} aria-label="Agregar arancel">
              <h3 className="mb-3 font-semibold">2. Qué paga</h3>
              <input type="hidden" name="fecha" value={hoy} />
              <CamposArancel key={ultima} grupos={grupos} aranceles={aranceles} />
              {errorArancel && (
                <p role="alert" className="mt-3 text-sm text-error">
                  {errorArancel}
                </p>
              )}
              <button type="submit" disabled={calculando} className={`mt-5 ${CLASE_BOTON_SECUNDARIO}`}>
                {calculando ? 'Calculando…' : 'Agregar a la liquidación'}
              </button>
            </form>
            <h4 className="mt-5 border-t border-borde pt-4 text-sm font-medium">Aranceles de esta liquidación</h4>
            {renglones.length === 0 ? (
              <p className="mt-1 text-sm text-suave">Todavía no agregaste ninguno.</p>
            ) : (
              <ul className="mt-1 text-sm">
                {renglones.map((r) => (
                  <li key={r.clave} className="flex items-start justify-between gap-3 border-t border-borde py-2">
                    <span>
                      {r.nombre}
                      {r.calculo.avisos.map((a) => (
                        <span key={a} className="block text-xs text-suave">
                          {a}
                        </span>
                      ))}
                    </span>
                    <span className="flex shrink-0 items-center gap-3">
                      <span className="tabular-nums">{pesos(r.calculo.total)}</span>
                      <button
                        type="button"
                        onClick={() => setRenglones((todos) => todos.filter((x) => x.clave !== r.clave))}
                        className="rounded-md border border-borde px-2 py-1"
                      >
                        Quitar<span className="sr-only"> {r.nombre}</span>
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 border-t border-borde pt-2 text-right">
              Total:{' '}
              <strong data-testid="total" className="text-lg">
                {pesos(sumar(renglones.map((r) => r.calculo.total)))}
              </strong>
            </p>
            {error && (
              <p role="alert" className="mt-3 text-sm text-error">
                {error}
              </p>
            )}
            <button type="submit" form="f-emitir" disabled={emitiendo} className={`mt-4 ${CLASE_BOTON_PRINCIPAL}`}>
              {emitiendo ? 'Emitiendo…' : 'Emitir liquidación'}
            </button>
            <p className="mt-2 text-xs text-suave">
              Una vez emitida no se corrige: si hay un error, se anula y se hace otra.
            </p>
          </>
        )}
      </div>
    </div>
  );
}
