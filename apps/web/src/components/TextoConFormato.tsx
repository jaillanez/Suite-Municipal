import { Fragment } from 'react';

import type { BloqueApi, TramoApi } from '@/lib/expedientes';

const ALINEACION: Record<string, string> = {
  izquierda: 'text-left',
  centro: 'text-center',
  derecha: 'text-right',
  justificado: 'text-justify',
};

function Tramo({ t }: { t: TramoApi }) {
  let contenido: React.ReactNode = t.texto.split('\n').map((linea, i) => (
    <Fragment key={i}>
      {i > 0 && <br />}
      {linea}
    </Fragment>
  ));
  if (t.subrayado) contenido = <u>{contenido}</u>;
  if (t.cursiva) contenido = <em>{contenido}</em>;
  if (t.negrita) contenido = <strong>{contenido}</strong>;
  return <>{contenido}</>;
}

/** Texto de una actuación con su formato. Se arma con elementos de React a partir de los bloques
 * que devuelve la API (sin insertar HTML). */
export function TextoConFormato({ bloques }: { bloques: BloqueApi[] }) {
  const grupos: { lista: string | null; bloques: BloqueApi[] }[] = [];
  for (const b of bloques) {
    const ultimo = grupos[grupos.length - 1];
    if (b.lista && ultimo && ultimo.lista === b.lista) ultimo.bloques.push(b);
    else grupos.push({ lista: b.lista, bloques: [b] });
  }
  return (
    <div className="texto-nota text-sm">
      {grupos.map((g, i) => {
        if (!g.lista) {
          const b = g.bloques[0]!;
          return (
            <p key={i} className={`${ALINEACION[b.alineacion] ?? ''} ${b.sangria ? 'indent-10' : ''}`}>
              {b.tramos.map((t, j) => (
                <Tramo key={j} t={t} />
              ))}
            </p>
          );
        }
        const Lista = g.lista === 'numerada' ? 'ol' : 'ul';
        return (
          <Lista key={i}>
            {g.bloques.map((b, j) => (
              <li key={j}>
                {b.tramos.map((t, k) => (
                  <Tramo key={k} t={t} />
                ))}
              </li>
            ))}
          </Lista>
        );
      })}
    </div>
  );
}
