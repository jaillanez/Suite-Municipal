'use client';

import { ArrowLeft } from 'lucide-react';
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';

import type { ParadaApi } from '@/lib/comercio';
import { almacenDelNavegador as almacen } from '@/lib/inspector/almacen';
import { marcarParada } from '@/lib/inspector/jornada';

import { Buscar } from './Buscar';
import { Credencial } from './Credencial';
import { type Marcado, Ruta } from './Ruta';
import { FichaVisita } from './FichaVisita';
import { prepararSinSenal } from './sinSenal';
import { useJornada } from './useJornada';

/* La vista va en el # de la dirección: así «atrás» del celular funciona también sin señal, sin pedir
 * otra página. #visita/parada/<id>, #visita/comercio/<id>, #visita/nuevo, #buscar, #credencial. */
function escuchar(avisar: () => void) {
  window.addEventListener('hashchange', avisar);
  return () => window.removeEventListener('hashchange', avisar);
}
const vistaActual = () => window.location.hash.slice(1);

const TITULO: Record<string, string> = { visita: 'Visita', buscar: 'Buscar comercio', credencial: 'Mi credencial' };

export function Inspector() {
  const vista = useSyncExternalStore(escuchar, vistaActual, () => '');
  const { jornada, cargada, situacion, ocupada, error, releer, sincronizar, salir } = useJornada();
  const [lista, setLista] = useState(false);
  const [aviso, setAviso] = useState('');
  useEffect(() => prepararSinSenal(() => setLista(true)), []);
  useEffect(() => {
    // Con llaves: en algunos navegadores scrollTo devuelve una promesa, y React la toma por una limpieza.
    window.scrollTo(0, 0);
  }, [vista]);

  const ir = useCallback((destino: string) => {
    setAviso('');
    window.location.hash = destino;
  }, []);

  const { inspector, paquete, ruta } = jornada;
  const [seccion = '', tipo, id] = vista.split('/');

  async function marcar(parada: ParadaApi, m: Marcado) {
    if (!inspector) return;
    await marcarParada(almacen, inspector.id, parada, { ...m, visita: '' });
    await releer();
    void sincronizar();
  }

  function contenido() {
    if (!cargada) return <p className="text-suave">Cargando…</p>;
    if (situacion === 'no-inspector') {
      return (
        <p role="alert" className="rounded-lg border border-borde bg-white p-4">
          Tu usuario no está cargado como inspector. Pedile a Comercio que te agregue en Inspecciones, Inspectores.
        </p>
      );
    }
    if (!inspector || !paquete) {
      return (
        <p className="rounded-lg border border-borde bg-white p-4">
          {ocupada
            ? 'Bajando los comercios y las calles…'
            : 'Todavía no hay nada guardado en este celular. Con conexión, tocá «Actualizar».'}
        </p>
      );
    }
    if (seccion === 'buscar') return <Buscar comercios={paquete.comercios} ir={ir} />;
    if (seccion === 'credencial') {
      return <Credencial credencial={jornada.credencial} conectado={situacion === 'conectado'} releer={releer} />;
    }
    if (seccion === 'visita') {
      const parada = tipo === 'parada' ? ruta?.paradas.find((p) => p.id === id) : undefined;
      const idComercio = tipo === 'comercio' ? id : parada?.padron_id;
      const comercio = paquete.comercios.find((c) => c.id === idComercio);
      if ((tipo === 'parada' && !parada) || (tipo === 'comercio' && !comercio)) {
        return <p className="rounded-lg border border-borde bg-white p-4">Eso ya no está en tu ruta ni en el padrón.</p>;
      }
      return (
        <FichaVisita
          key={vista}
          borrador={`borrador:${inspector.id}:${tipo}:${id ?? ''}`}
          inspector={inspector}
          paquete={paquete}
          parada={parada}
          comercio={comercio}
          alGuardar={async () => {
            await releer();
            ir('');
            setAviso('La visita quedó guardada.');
            void sincronizar();
          }}
        />
      );
    }
    return (
      <Ruta
        jornada={jornada}
        situacion={situacion}
        ocupada={ocupada}
        lista={lista}
        ir={ir}
        marcar={marcar}
        sincronizar={sincronizar}
        salir={salir}
      />
    );
  }

  return (
    <div className="mx-auto max-w-lg px-4 pb-16">
      <header className="flex items-center gap-2 py-4">
        {seccion && (
          <button type="button" onClick={() => ir('')} aria-label="Volver a mi ruta" className="-ml-2 rounded-md p-2">
            <ArrowLeft aria-hidden className="size-6" />
          </button>
        )}
        <div className="min-w-0">
          <h1 className="text-xl font-semibold text-marca-900">{TITULO[seccion] ?? 'Inspecciones'}</h1>
          {!seccion && inspector && <p className="text-sm text-suave">{inspector.nombre}</p>}
        </div>
      </header>
      <main className="space-y-4">
        {situacion === 'sesion-vencida' && (
          <p role="alert" className="rounded-lg border border-amber-300 bg-amber-50 p-3">
            Tu sesión venció. Lo que hiciste está guardado en el celular.{' '}
            {/* Un enlace común: tiene que salir de la página para ingresar. */}
            <a href="/auth/login?volver=/inspector" className="font-medium text-marca-700 underline">
              Ingresar
            </a>
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg border border-borde bg-white p-3 text-error">
            {error}
          </p>
        )}
        <p role="status" className={aviso ? 'rounded-lg border border-borde bg-white p-3 text-exito' : 'sr-only'}>
          {aviso}
        </p>
        {contenido()}
      </main>
    </div>
  );
}
