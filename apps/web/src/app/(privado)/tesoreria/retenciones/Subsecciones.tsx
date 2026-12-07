import Link from 'next/link';

/** Dentro de «Retenciones»: las practicadas en el mes y los parámetros con sus versiones. */
export function Subsecciones({ actual }: { actual: 'practicadas' | 'parametros' }) {
  const items = [
    { clave: 'practicadas', ruta: '/tesoreria/retenciones', etiqueta: 'Practicadas en el mes' },
    { clave: 'parametros', ruta: '/tesoreria/retenciones/parametros', etiqueta: 'Parámetros y versiones' },
  ] as const;
  return (
    <nav aria-label="Secciones de retenciones" className="flex flex-wrap gap-4 text-sm print:hidden">
      {items.map((i) => (
        <Link
          key={i.clave}
          href={i.ruta}
          aria-current={i.clave === actual ? 'page' : undefined}
          className={i.clave === actual ? 'font-medium text-marca-700 underline' : 'text-suave hover:underline'}
        >
          {i.etiqueta}
        </Link>
      ))}
    </nav>
  );
}
