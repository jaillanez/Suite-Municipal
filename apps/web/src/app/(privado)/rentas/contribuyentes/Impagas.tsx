/** Cuántas cuotas impagas tiene un plan (o los planes de un inmueble). */
export function Impagas({ n }: { n: number }) {
  return (
    <span
      className={`inline-block rounded-full border px-2 py-0.5 text-xs whitespace-nowrap ${
        n > 0 ? 'border-error/40 bg-white text-error' : 'border-green-300 bg-green-50 text-green-900'
      }`}
    >
      {n === 0 ? 'Sin cuotas impagas' : n === 1 ? '1 cuota impaga' : `${n} cuotas impagas`}
    </span>
  );
}
