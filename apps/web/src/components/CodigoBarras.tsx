import { code128 } from '@/lib/codigo-barras';

const MARGEN = 10; // módulos en blanco a cada lado, el mínimo para que lo tome el lector
const MODULO_MM = 0.4;

/** Código de barras para imprimir, con sus números abajo. */
export function CodigoBarras({ numeros }: { numeros: string }) {
  const { barras, ancho } = code128(numeros);
  const total = ancho + 2 * MARGEN;
  return (
    <figure data-testid="codigo-barras" className="mt-2 w-fit bg-white">
      <svg
        role="img"
        aria-label={`Código de barras ${numeros}`}
        viewBox={`0 0 ${total} 40`}
        preserveAspectRatio="none"
        shapeRendering="crispEdges"
        style={{ width: `${total * MODULO_MM}mm`, height: '16mm' }}
      >
        <rect width={total} height="40" fill="#fff" />
        {barras.map((b) => (
          <rect key={b.x} x={b.x + MARGEN} width={b.ancho} height="40" fill="#000" />
        ))}
      </svg>
      <figcaption className="text-center font-mono text-xs">{numeros.replace(/(\d{4})(?=\d)/g, '$1 ')}</figcaption>
    </figure>
  );
}
