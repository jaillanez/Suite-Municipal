/** Une lo que ya estaba escrito con una frase dictada, sin pasarse del largo máximo del campo. */
export function unirDictado(actual: string, dictado: string, maximo?: number): string {
  let frase = dictado.trim().replace(/\s+/g, ' ');
  if (!frase) return actual;
  const base = actual.replace(/\s+$/, '');
  // Si el campo estaba vacío o la frase anterior terminó con punto, empieza con mayúscula.
  if (!base || /[.!?]$/.test(base)) frase = frase.charAt(0).toLocaleUpperCase('es-AR') + frase.slice(1);
  const unido = base ? `${base} ${frase}` : frase;
  return maximo !== undefined ? unido.slice(0, maximo) : unido;
}
