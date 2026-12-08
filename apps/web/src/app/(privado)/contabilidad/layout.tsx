import { Pestanas } from './Pestanas';

export default function LayoutContabilidad({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-2xl font-semibold">Contabilidad</h1>
      <p className="mt-1 text-suave">
        Plan de cuentas (partidas del presupuesto), clasificadores, cuentas patrimoniales y los libros contables: diario,
        mayor y balance de sumas y saldos.
      </p>
      <Pestanas />
      <div className="mt-5">{children}</div>
    </div>
  );
}
