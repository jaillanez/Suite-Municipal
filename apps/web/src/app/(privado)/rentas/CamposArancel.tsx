'use client';

import { useState } from 'react';

import { CLASE_CAMPO } from '@/components/Modal';
import { ETIQUETA_MODO, porGrupo, type ValorApi, valorVisible } from '@/lib/rentas';

const ETIQUETA = 'mt-4 block text-sm font-medium';

/** En una obra privada, la primera y única vivienda familiar tiene metros exentos (OTA, artículo 42). */
function PreguntaVivienda() {
  const [unica, setUnica] = useState('');
  return (
    <>
      <label htmlFor="r-vivienda" className={ETIQUETA}>
        ¿Es la primera y única vivienda familiar?
      </label>
      <select
        id="r-vivienda"
        name="vivienda_unica"
        required
        value={unica}
        onChange={(e) => setUnica(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="">Elegí una</option>
        <option value="si">Sí, se descuentan los metros exentos</option>
        <option value="no">No, paga todos los metros</option>
      </select>
      {unica === 'si' && (
        <>
          <label htmlFor="r-construidos" className={ETIQUETA}>
            Metros ya construidos <span className="font-normal text-suave">(solo si es una ampliación)</span>
          </label>
          <input id="r-construidos" name="metros_construidos" inputMode="decimal" className={CLASE_CAMPO} />
        </>
      )}
    </>
  );
}

/** Rubro, arancel y sus cantidades. Viajan como `codigo` y un `cantidad` por cada una. */
export function CamposArancel({ grupos, aranceles }: { grupos: Record<string, string>; aranceles: ValorApi[] }) {
  const lista = porGrupo(grupos, aranceles);
  const [grupo, setGrupo] = useState(lista[0]?.titulo ?? '');
  const [codigo, setCodigo] = useState('');
  const elegido = aranceles.find((a) => a.codigo === codigo);
  return (
    <>
      <label htmlFor="r-grupo" className="block text-sm font-medium">
        Rubro
      </label>
      <select
        id="r-grupo"
        value={grupo}
        onChange={(e) => {
          setGrupo(e.target.value);
          setCodigo('');
        }}
        className={CLASE_CAMPO}
      >
        {lista.map((g) => (
          <option key={g.titulo}>{g.titulo}</option>
        ))}
      </select>
      <label htmlFor="r-codigo" className={ETIQUETA}>
        Arancel
      </label>
      <select
        id="r-codigo"
        name="codigo"
        required
        value={codigo}
        onChange={(e) => setCodigo(e.target.value)}
        className={CLASE_CAMPO}
      >
        <option value="">Elegí uno</option>
        {lista
          .find((g) => g.titulo === grupo)
          ?.valores.map((a) => (
            <option key={a.codigo} value={a.codigo}>
              {a.nombre}
            </option>
          ))}
      </select>
      {elegido && (
        <p className="mt-2 text-sm text-suave">
          {elegido.valor !== null && valorVisible(elegido.tipo, elegido.valor)}
          {elegido.multiplicadores.length > 0 && ` × ${elegido.multiplicadores.map((m) => m.nombre.toLowerCase()).join(' × ')}`}
          {elegido.articulo && ` (art. ${elegido.articulo})`}
        </p>
      )}
      {elegido?.multiplicadores.map((m, i) => (
        <div key={`${codigo}-${i}`}>
          <label htmlFor={`r-cantidad-${i}`} className={ETIQUETA}>
            {m.nombre} <span className="font-normal text-suave">({ETIQUETA_MODO[m.modo]})</span>
          </label>
          <input
            id={`r-cantidad-${i}`}
            name="cantidad"
            required
            inputMode={m.modo === 'entera' ? 'numeric' : 'decimal'}
            className={CLASE_CAMPO}
          />
        </div>
      ))}
      {elegido?.pregunta_vivienda && <PreguntaVivienda />}
    </>
  );
}
