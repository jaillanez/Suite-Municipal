/**
 * Editores de texto con formato abiertos en la pantalla, por el id de su campo. El dictado y el
 * asistente de IA escriben a través de esto cuando el campo es un editor (y no un área de texto
 * común), para no perder el formato de lo que ya estaba escrito.
 */
export interface EditorRegistrado {
  /** Texto plano actual (párrafos separados por una línea en blanco). */
  leer(): string;
  /** Deja el texto en `nuevo`: si solo se agregó al final, conserva el formato de lo anterior. */
  escribir(nuevo: string): void;
  /** Guarda el contenido actual con su formato; devuelve cómo volver a él. */
  guardar(): () => void;
}

const editores = new Map<string, EditorRegistrado>();

export function registrarEditor(id: string, editor: EditorRegistrado): () => void {
  editores.set(id, editor);
  return () => {
    if (editores.get(id) === editor) editores.delete(id);
  };
}

export function editorDe(id: string): EditorRegistrado | undefined {
  return editores.get(id);
}

/** Cuántos caracteres hay que borrar del final de `actual` y qué agregar para llegar a `nuevo`. */
export function cambioAlFinal(actual: string, nuevo: string): { borrar: number; agregar: string } {
  let comun = 0;
  const tope = Math.min(actual.length, nuevo.length);
  while (comun < tope && actual[comun] === nuevo[comun]) comun += 1;
  return { borrar: actual.length - comun, agregar: nuevo.slice(comun) };
}

/** Párrafos (separados por una línea en blanco) y, dentro de cada uno, sus líneas. */
export function parrafosDe(texto: string): string[][] {
  const normal = texto.replace(/\r\n?/g, '\n').trim();
  if (!normal) return [];
  return normal.split(/\n\s*\n/).map((p) => p.split('\n'));
}
