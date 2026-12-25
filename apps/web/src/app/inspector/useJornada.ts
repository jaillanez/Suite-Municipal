'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { RutaApi } from '@/lib/comercio';
import { type Credencial, type Inspector, type Paquete, almacenDelNavegador as almacen } from '@/lib/inspector/almacen';
import { type Entrada, SesionVencida, SinConexion, adelantar, enviarPendientes } from '@/lib/inspector/cola';
import {
  actualizarCredencial,
  actualizarPaquete,
  actualizarRuta,
  borrarLoBajado,
  borrarSiVencio,
  identificar,
} from '@/lib/inspector/jornada';

import { enviar, leer } from './red';

export interface Jornada {
  inspector: Inspector | null;
  paquete: Paquete | null;
  ruta: RutaApi | null;
  credencial: Credencial | null;
  /** Lo que este inspector hizo y todavía no llegó. */
  pendientes: Entrada[];
  /** Lo que dejó sin mandar otra persona en este mismo celular. */
  ajenas: number;
}

export type Situacion = 'conectado' | 'sin-senal' | 'sesion-vencida' | 'no-inspector';

const VACIA: Jornada = { inspector: null, paquete: null, ruta: null, credencial: null, pendientes: [], ajenas: 0 };
const CADA_CUANTO_EL_PADRON = 10 * 60_000;

async function leerJornada(): Promise<Jornada> {
  const [inspector, paquete, ruta, credencial, cola] = await Promise.all([
    almacen.leer<Inspector>('inspector'),
    almacen.leer<Paquete>('paquete'),
    almacen.leer<RutaApi>('ruta'),
    almacen.leer<Credencial>('credencial'),
    almacen.cola(),
  ]);
  const mias = cola.filter((e) => e.inspector === inspector?.id).sort((a, b) => a.orden - b.orden);
  return {
    inspector: inspector ?? null,
    paquete: paquete ?? null,
    ruta: ruta ?? null,
    credencial: credencial ?? null,
    pendientes: mias,
    ajenas: cola.length - mias.length,
  };
}

/** Una sincronización a la vez, también si la página quedó abierta en dos pestañas. */
async function deAUna(tarea: () => Promise<void>): Promise<void> {
  if (!navigator.locks) return tarea();
  await navigator.locks.request('inspector-1908', tarea);
}

export function useJornada() {
  const [jornada, setJornada] = useState<Jornada>(VACIA);
  const [cargada, setCargada] = useState(false);
  const [situacion, setSituacion] = useState<Situacion>('conectado');
  const [ocupada, setOcupada] = useState(false);
  const [error, setError] = useState('');
  const ultimoPadron = useRef(0);
  const saliendo = useRef(false);

  const releer = useCallback(async () => setJornada(await leerJornada()), []);

  /** `todo` vuelve a pedir también el padrón y reintenta lo que estaba esperando. */
  const sincronizar = useCallback(
    async (todo = false) => {
      setOcupada(true);
      setError('');
      try {
        await deAUna(async () => {
          if (saliendo.current) return;
          const yo = await identificar(almacen, leer);
          if (!yo.habilitado) {
            setSituacion('no-inspector');
            return;
          }
          setSituacion('conectado');
          const { id } = yo.inspector;
          if (todo) await adelantar(almacen, id);
          await enviarPendientes(almacen, id, enviar);
          await actualizarRuta(almacen, leer, id);
          await releer();
          const falta = !(await almacen.leer('paquete'));
          if (todo || falta || Date.now() - ultimoPadron.current > CADA_CUANTO_EL_PADRON) {
            await actualizarPaquete(almacen, leer);
            await actualizarCredencial(almacen, leer);
            ultimoPadron.current = Date.now();
          }
        });
      } catch (e) {
        if (e instanceof SinConexion) setSituacion('sin-senal');
        else if (e instanceof SesionVencida) setSituacion('sesion-vencida');
        else setError(e instanceof Error ? e.message : 'No se pudo actualizar.');
      } finally {
        await releer();
        setOcupada(false);
      }
    },
    [releer],
  );

  useEffect(() => {
    void (async () => {
      try {
        await borrarSiVencio(almacen);
        await releer();
      } catch {
        setError('Este navegador no deja guardar datos. Abrí la página fuera del modo incógnito.');
      }
      setCargada(true);
      // Pide que el navegador no borre lo guardado si falta espacio.
      void navigator.storage?.persist?.();
      await sincronizar();
    })();
    const alVolver = () => {
      if (document.visibilityState === 'visible') void sincronizar();
    };
    const conSenal = () => void sincronizar();
    const sinSenal = () => setSituacion('sin-senal');
    document.addEventListener('visibilitychange', alVolver);
    window.addEventListener('online', conSenal);
    window.addEventListener('offline', sinSenal);
    return () => {
      document.removeEventListener('visibilitychange', alVolver);
      window.removeEventListener('online', conSenal);
      window.removeEventListener('offline', sinSenal);
    };
  }, [releer, sincronizar]);

  // Mientras quede algo sin mandar, se prueba cada minuto.
  const quedan = jornada.pendientes.length > 0;
  useEffect(() => {
    if (!quedan) return;
    const reloj = setInterval(() => void sincronizar(), 60_000);
    return () => clearInterval(reloj);
  }, [quedan, sincronizar]);

  /** Borra lo bajado y recién ahí sale: una actualización a medio hacer lo volvería a guardar. */
  const salir = useCallback(async (form: HTMLFormElement) => {
    saliendo.current = true;
    await deAUna(() => borrarLoBajado(almacen)).catch(() => undefined);
    form.submit();
  }, []);

  return { jornada, cargada, situacion, ocupada, error, releer, sincronizar, salir };
}
