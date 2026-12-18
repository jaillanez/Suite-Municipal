'use client';

import { Extension } from '@tiptap/core';
import TextAlign from '@tiptap/extension-text-align';
import { EditorContent, useEditor, useEditorState, type Editor, type JSONContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import {
  AlignCenter,
  AlignJustify,
  AlignLeft,
  AlignRight,
  Bold,
  IndentIncrease,
  Italic,
  List,
  ListOrdered,
  Redo2,
  Underline,
  Undo2,
} from 'lucide-react';
import { useEffect, useState } from 'react';

import { BuscadorModelos } from '@/components/BuscadorModelos';
import { cambioAlFinal, parrafosDe, registrarEditor } from '@/lib/editores';
import type { ModeloBuscable } from '@/lib/modelosNota';

/** Sangría de primera línea en los párrafos (como en las notas en papel). */
const Sangria = Extension.create({
  name: 'sangria',
  addGlobalAttributes() {
    return [
      {
        types: ['paragraph'],
        attributes: {
          sangria: {
            default: false,
            parseHTML: (el) => el.hasAttribute('data-sangria') || /[1-9]/.test(el.style.textIndent),
            renderHTML: (attrs) => (attrs.sangria ? { 'data-sangria': '1', style: 'text-indent: 2.5em' } : {}),
          },
        },
      },
    ];
  },
});

/** Un modelo de nota listo para poner en el editor. */
export interface ModeloParaEditor extends ModeloBuscable {
  clave: string;
  titulo: string;
  html: string;
}

function textoPlano(editor: Editor): string {
  return editor.getText({ blockSeparator: '\n\n' });
}

function contenidoDe(texto: string): JSONContent {
  return {
    type: 'doc',
    content: parrafosDe(texto).map((lineas) => ({
      type: 'paragraph',
      content: lineas.flatMap((l, i) => [
        ...(i > 0 ? [{ type: 'hardBreak' }] : []),
        ...(l ? [{ type: 'text', text: l }] : []),
      ]),
    })),
  };
}

/** Deja el editor con `nuevo`. Si solo cambió el final del último párrafo (el dictado agrega así),
 * se toca solo eso y se conserva el formato de lo anterior; si no, se reemplaza todo. */
function escribirEn(editor: Editor, nuevo: string) {
  const actual = textoPlano(editor);
  const { borrar, agregar } = cambioAlFinal(actual, nuevo);
  const ultimo = editor.state.doc.lastChild;
  const enElUltimo = ultimo?.isTextblock && borrar <= ultimo.textContent.length && !agregar.includes('\n');
  if (actual && enElUltimo) {
    const fin = editor.state.doc.content.size - 1;
    editor
      .chain()
      .command(({ tr }) => {
        if (borrar > 0) tr.delete(fin - borrar, fin);
        if (agregar) tr.insertText(agregar, fin - borrar);
        return true;
      })
      .run();
    return;
  }
  editor.commands.setContent(contenidoDe(nuevo));
}

function Boton({
  activo,
  alTocar,
  etiqueta,
  children,
}: {
  activo?: boolean;
  alTocar: () => void;
  etiqueta: string;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onMouseDown={(e) => e.preventDefault()} // no saca el foco del texto
      onClick={alTocar}
      aria-label={etiqueta}
      aria-pressed={activo}
      title={etiqueta}
      className={`flex size-9 items-center justify-center rounded ${activo ? 'bg-marca-600 text-white' : 'hover:bg-fondo'}`}
    >
      {children}
    </button>
  );
}

/**
 * Editor de la nota con formato: negrita, cursiva, subrayado, alineación, sangría y listas. Manda
 * el texto plano (`name`) y el formato en HTML (`nombreFormato`); el servidor vuelve a leer el
 * formato con una lista cerrada de lo permitido. El membrete, el lugar y la fecha y la firma los
 * agrega el sistema al bajar la nota en PDF o Word.
 */
export function EditorNota({
  id,
  name,
  nombreFormato = 'formato',
  etiqueta,
  sugerencia = '',
  maxLength = 20000,
  modelos = [],
  inicial = '',
  sugerido,
}: {
  id: string;
  name: string;
  nombreFormato?: string;
  etiqueta: string;
  /** Texto sugerido (modelo de Configuración): se ofrece mientras el editor está vacío. */
  sugerencia?: string;
  maxLength?: number;
  /** Modelos de nota para elegir de la lista (HTML ya completado con los datos del expediente). */
  modelos?: ModeloParaEditor[];
  /** Contenido de entrada (HTML), por ejemplo al modificar un modelo en Configuración. */
  inicial?: string;
  /** Modelo que corresponde al momento del expediente: se pone solo al abrir (se puede cambiar). */
  sugerido?: { clave: string; motivo: string } | null;
}) {
  const [plano, setPlano] = useState('');
  const [html, setHtml] = useState('');
  const [elegido, setElegido] = useState<{
    titulo: string;
    motivo?: string;
    volver: () => void;
  } | null>(null);

  const editor = useEditor({
    immediatelyRender: false,
    content: inicial || undefined,
    onCreate: ({ editor: e }) => {
      // Sin contenido de entrada, el modelo que corresponde ya queda puesto.
      const m = !inicial && sugerido ? modelos.find((x) => x.clave === sugerido.clave) : undefined;
      if (m) {
        e.commands.setContent(m.html, { emitUpdate: false });
        setElegido({ titulo: m.titulo, motivo: sugerido?.motivo, volver: () => e.commands.clearContent(true) });
      }
      if (!inicial && !m) return;
      setPlano(textoPlano(e));
      setHtml(e.isEmpty ? '' : e.getHTML());
    },
    extensions: [
      StarterKit.configure({
        heading: false,
        code: false,
        codeBlock: false,
        blockquote: false,
        horizontalRule: false,
        strike: false,
        link: false,
      }),
      TextAlign.configure({
        types: ['paragraph'],
        alignments: ['left', 'center', 'right', 'justify'],
      }),
      Sangria,
    ],
    editorProps: {
      attributes: {
        id: `${id}-editor`,
        role: 'textbox',
        'aria-multiline': 'true',
        'aria-label': etiqueta,
        class: 'texto-nota min-h-48 px-3 py-2 focus:outline-none',
      },
    },
    onUpdate: ({ editor: e }) => {
      setPlano(textoPlano(e));
      setHtml(e.isEmpty ? '' : e.getHTML());
    },
  });

  const estado = useEditorState({
    editor,
    selector: ({ editor: e }) =>
      e
        ? {
            negrita: e.isActive('bold'),
            cursiva: e.isActive('italic'),
            subrayado: e.isActive('underline'),
            izquierda: e.isActive({ textAlign: 'left' }),
            centro: e.isActive({ textAlign: 'center' }),
            derecha: e.isActive({ textAlign: 'right' }),
            justificado: e.isActive({ textAlign: 'justify' }),
            sangria: Boolean(e.getAttributes('paragraph').sangria),
            vinetas: e.isActive('bulletList'),
            numerada: e.isActive('orderedList'),
            vacio: e.isEmpty,
          }
        : null,
  });

  // El dictado y la IA escriben a través del registro (ver lib/editores).
  useEffect(() => {
    if (!editor) return;
    return registrarEditor(id, {
      leer: () => textoPlano(editor),
      escribir: (nuevo) => escribirEn(editor, nuevo.slice(0, maxLength)),
      guardar: () => {
        const copia = editor.getJSON();
        return () => editor.commands.setContent(copia, { emitUpdate: true });
      },
    });
  }, [editor, id, maxLength]);

  const usarSugerencia = () => {
    if (!editor || !sugerencia) return;
    editor.commands.setContent(contenidoDe(sugerencia), { emitUpdate: true });
    editor.commands.focus('end');
  };
  const usarModelo = (m: ModeloParaEditor) => {
    if (!editor) return;
    const copia = editor.getJSON();
    editor.commands.setContent(m.html, { emitUpdate: true });
    editor.commands.focus('start');
    setElegido({
      titulo: m.titulo,
      volver: () => editor.commands.setContent(copia, { emitUpdate: true }),
    });
  };
  const largo = plano.length;
  const conSugerencia = Boolean(sugerencia) && (estado?.vacio ?? true);

  return (
    <div>
      {modelos.length > 0 && (
        <div className="mt-1 mb-2 space-y-1.5">
          {elegido && (
            <p role="status" className="rounded-md bg-marca-50 px-3 py-2 text-xs text-marca-900">
              {elegido.motivo ? 'Modelo sugerido' : 'Modelo'}: <strong>{elegido.titulo}</strong>
              {elegido.motivo ? ` (${elegido.motivo})` : ''}. Completá lo que está entre [corchetes].{' '}
              <button
                type="button"
                onClick={() => {
                  elegido.volver();
                  setElegido(null);
                }}
                className="text-marca-700 underline"
              >
                {elegido.motivo ? 'Empezar en blanco' : 'Volver a lo que había'}
              </button>
            </p>
          )}
          <BuscadorModelos
            id={`${id}-modelo`}
            modelos={modelos}
            alElegir={usarModelo}
            etiqueta={elegido ? 'Buscar otro modelo' : 'Buscar un modelo de nota'}
          />
        </div>
      )}
      <div className="mt-1 rounded-md border border-borde bg-white focus-within:border-marca-600">
        <div
          role="toolbar"
          aria-label={`Formato de ${etiqueta.toLowerCase()}`}
          className="flex flex-wrap gap-0.5 border-b border-borde p-1"
        >
          <Boton etiqueta="Negrita" activo={estado?.negrita} alTocar={() => editor?.chain().focus().toggleBold().run()}>
            <Bold className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Cursiva"
            activo={estado?.cursiva}
            alTocar={() => editor?.chain().focus().toggleItalic().run()}
          >
            <Italic className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Subrayado"
            activo={estado?.subrayado}
            alTocar={() => editor?.chain().focus().toggleUnderline().run()}
          >
            <Underline className="size-4" aria-hidden />
          </Boton>
          <span aria-hidden className="mx-1 w-px self-stretch bg-borde" />
          <Boton
            etiqueta="Alinear a la izquierda"
            activo={estado?.izquierda}
            alTocar={() => editor?.chain().focus().setTextAlign('left').run()}
          >
            <AlignLeft className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Centrar"
            activo={estado?.centro}
            alTocar={() => editor?.chain().focus().setTextAlign('center').run()}
          >
            <AlignCenter className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Alinear a la derecha"
            activo={estado?.derecha}
            alTocar={() => editor?.chain().focus().setTextAlign('right').run()}
          >
            <AlignRight className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Justificar"
            activo={estado?.justificado}
            alTocar={() => editor?.chain().focus().setTextAlign('justify').run()}
          >
            <AlignJustify className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Sangría de primera línea"
            activo={estado?.sangria}
            alTocar={() =>
              editor
                ?.chain()
                .focus()
                .updateAttributes('paragraph', {
                  sangria: !editor.getAttributes('paragraph').sangria,
                })
                .run()
            }
          >
            <IndentIncrease className="size-4" aria-hidden />
          </Boton>
          <span aria-hidden className="mx-1 w-px self-stretch bg-borde" />
          <Boton
            etiqueta="Lista con viñetas"
            activo={estado?.vinetas}
            alTocar={() => editor?.chain().focus().toggleBulletList().run()}
          >
            <List className="size-4" aria-hidden />
          </Boton>
          <Boton
            etiqueta="Lista numerada"
            activo={estado?.numerada}
            alTocar={() => editor?.chain().focus().toggleOrderedList().run()}
          >
            <ListOrdered className="size-4" aria-hidden />
          </Boton>
          <span aria-hidden className="mx-1 w-px self-stretch bg-borde" />
          <Boton etiqueta="Deshacer" alTocar={() => editor?.chain().focus().undo().run()}>
            <Undo2 className="size-4" aria-hidden />
          </Boton>
          <Boton etiqueta="Rehacer" alTocar={() => editor?.chain().focus().redo().run()}>
            <Redo2 className="size-4" aria-hidden />
          </Boton>
        </div>
        <div
          onKeyDown={(e) => {
            if (e.key === 'Tab' && !e.shiftKey && conSugerencia) {
              e.preventDefault();
              usarSugerencia();
            }
          }}
        >
          <EditorContent editor={editor} />
        </div>
      </div>
      {/* Lo que se envía: el texto plano (para buscar y para el asistente) y el formato. El campo con
          el id es el que usan el dictado y la IA para encontrar este editor. */}
      <textarea id={id} name={name} value={plano} readOnly hidden aria-hidden />
      <input type="hidden" name={nombreFormato} value={html} />
      {conSugerencia ? (
        <div id={`${id}-sugerencia`} className="mt-2 rounded-md border border-dashed border-borde bg-fondo p-3 text-sm">
          <p className="text-xs font-medium text-suave">Texto sugerido (modelo de Configuración)</p>
          <p className="mt-1 whitespace-pre-line text-gray-500">{sugerencia}</p>
          <button
            type="button"
            onClick={usarSugerencia}
            className="mt-2 rounded border border-borde bg-white px-2 py-1 text-xs text-marca-700 hover:bg-fondo"
          >
            Usar el texto sugerido
          </button>
          <span className="ml-2 text-xs text-suave">(o Tab en el editor)</span>
        </div>
      ) : (
        <p className={`mt-1 text-right text-xs ${largo > maxLength ? 'text-error' : 'text-suave'}`}>
          {largo.toLocaleString('es-AR')} de {maxLength.toLocaleString('es-AR')} caracteres
        </p>
      )}
    </div>
  );
}
