'use client';

import {
  BookOpen,
  BadgeCheck,
  Calculator,
  FolderOpen,
  House,
  Landmark,
  Menu,
  RadioTower,
  ReceiptText,
  Settings,
  ShoppingCart,
  Stamp,
  Store,
  Truck,
  X,
} from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';

import type { ItemMenu } from '@/lib/menu';

const ICONOS = {
  inicio: House,
  expedientes: FolderOpen,
  compras: ShoppingCart,
  gasto: Stamp,
  tesoreria: Landmark,
  proveedores: Store,
  contabilidad: BookOpen,
  presupuesto: Calculator,
  flota: Truck,
  rentas: ReceiptText,
  comercio: BadgeCheck,
  antenas: RadioTower,
  configuracion: Settings,
} as const;

function Enlaces({ items, alElegir }: { items: ItemMenu[]; alElegir?: () => void }) {
  const ruta = usePathname();
  return (
    <ul className="flex flex-col gap-1">
      {items.map((item) => {
        const Icono = ICONOS[item.icono];
        const activo = [item.ruta, ...(item.tambien ?? [])].some((r) => ruta === r || ruta.startsWith(`${r}/`));
        return (
          <li key={item.ruta}>
            <Link
              href={item.ruta}
              onClick={alElegir}
              aria-current={activo ? 'page' : undefined}
              className={`flex items-center gap-3 rounded-md px-3 py-2 text-sm ${
                activo ? 'bg-marca-50 font-medium text-marca-700' : 'text-tinta hover:bg-fondo'
              }`}
            >
              <Icono aria-hidden className="size-4" />
              {item.etiqueta}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

export function MenuEscritorio({ items }: { items: ItemMenu[] }) {
  return (
    <nav aria-label="Menú principal" className="hidden w-56 shrink-0 border-r border-borde bg-white p-3 md:block print:hidden">
      <Enlaces items={items} />
    </nav>
  );
}

export function MenuMovil({ items }: { items: ItemMenu[] }) {
  const [abierto, setAbierto] = useState(false);
  return (
    <div className="md:hidden">
        <button
          type="button"
          onClick={() => setAbierto(true)}
          aria-expanded={abierto}
          aria-controls="menu-movil"
          className="inline-flex items-center gap-2 rounded-md border border-borde bg-white px-3 py-2 text-sm"
        >
          <Menu aria-hidden className="size-4" />
          Menú
        </button>
        {abierto && (
          <div className="fixed inset-0 z-40 flex" role="dialog" aria-modal="true" aria-label="Menú principal">
            <button
              type="button"
              aria-label="Cerrar menú"
              className="absolute inset-0 bg-black/30"
              onClick={() => setAbierto(false)}
            />
            <nav id="menu-movil" className="relative z-10 h-full w-64 bg-white p-3 shadow-lg">
              <div className="mb-3 flex justify-end">
                <button
                  type="button"
                  onClick={() => setAbierto(false)}
                  className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-sm"
                >
                  <X aria-hidden className="size-4" />
                  Cerrar
                </button>
              </div>
              <Enlaces items={items} alElegir={() => setAbierto(false)} />
            </nav>
          </div>
        )}
    </div>
  );
}
