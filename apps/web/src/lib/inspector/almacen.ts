/** Lo que el celular del inspector guarda para trabajar sin señal, en la base del navegador. */

import type { RutaApi } from '@/lib/comercio';

import type { Descargo } from './acta';
import type { ComercioLocal } from './buscar';
import type { Entrada } from './cola';

export interface Paquete {
  version: string;
  bajadoEn: string;
  comercios: ComercioLocal[];
  calles: { id: string; nombre: string; cardinal: string }[];
  control: { id: string; texto: string; orden: number }[];
  descargo: Descargo;
  sin_senal_horas: number;
}

export interface Inspector {
  id: string;
  nombre: string;
}

export interface Credencial {
  nombre: string;
  vence_en: string;
  direccion: string;
  qr: string;
  tiene_foto: boolean;
}

/** Un valor por clave. Los borradores usan `borrador:<inspector>:<visita>`. */
export interface Datos {
  inspector: Inspector;
  /** Última vez que el servidor contestó a este inspector (milisegundos). */
  validado: number;
  paquete: Paquete;
  ruta: RutaApi;
  credencial: Credencial;
}

export interface Almacen {
  leer<T>(clave: string): Promise<T | undefined>;
  guardar(clave: string, valor: unknown): Promise<void>;
  borrar(clave: string): Promise<void>;
  cola(): Promise<Entrada[]>;
  ponerEnCola(e: Entrada): Promise<void>;
  sacarDeCola(clave: string): Promise<void>;
}

const [DATOS, COLA] = ['datos', 'cola'];

let abierta: Promise<IDBDatabase> | null = null;

function abrir(): Promise<IDBDatabase> {
  abierta ??= new Promise<IDBDatabase>((resolver, rechazar) => {
    const pedido = indexedDB.open('inspector-1908', 1);
    pedido.onupgradeneeded = () => {
      pedido.result.createObjectStore(DATOS);
      pedido.result.createObjectStore(COLA, { keyPath: 'clave' });
    };
    pedido.onsuccess = () => {
      // Si el navegador la cierra (poco espacio, otra pestaña), se vuelve a abrir en el próximo uso.
      pedido.result.onclose = () => (abierta = null);
      resolver(pedido.result);
    };
    pedido.onerror = () => {
      abierta = null;
      rechazar(pedido.error);
    };
  });
  return abierta;
}

/** Termina cuando el navegador confirmó que quedó escrito, no antes. */
async function operar<T>(tabla: string, modo: IDBTransactionMode, hacer: (t: IDBObjectStore) => IDBRequest): Promise<T> {
  const db = await abrir();
  return new Promise<T>((resolver, rechazar) => {
    const tx = db.transaction(tabla, modo);
    const pedido = hacer(tx.objectStore(tabla));
    tx.oncomplete = () => resolver(pedido.result as T);
    tx.onerror = tx.onabort = () => rechazar(tx.error);
  });
}

export const almacenDelNavegador: Almacen = {
  leer: (clave) => operar(DATOS, 'readonly', (t) => t.get(clave)),
  guardar: (clave, valor) => operar(DATOS, 'readwrite', (t) => t.put(valor, clave)),
  borrar: (clave) => operar(DATOS, 'readwrite', (t) => t.delete(clave)),
  cola: () => operar(COLA, 'readonly', (t) => t.getAll()),
  ponerEnCola: (e) => operar(COLA, 'readwrite', (t) => t.put(e)),
  sacarDeCola: (clave) => operar(COLA, 'readwrite', (t) => t.delete(clave)),
};
