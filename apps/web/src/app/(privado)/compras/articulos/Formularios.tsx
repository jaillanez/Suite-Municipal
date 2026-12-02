'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { ArticuloApi } from '@/lib/compras';

import { Accion } from '../../presupuesto/Accion';
import { actualizarArticulo, crearArticulo } from '../acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

export function NuevoArticulo() {
  return (
    <Accion accion={crearArticulo} ocultos={{}} texto="Agregar artículo" titulo="Agregar artículo al catálogo" textoConfirmar="Agregar" variante="principal">
      <label htmlFor="ar-codigo" className={ETIQUETA}>
        Código
      </label>
      <input
        id="ar-codigo"
        name="codigo"
        required
        maxLength={20}
        pattern="[A-Za-z0-9.\/\-]{1,20}"
        aria-describedby="ar-codigo-ayuda"
        className={`${CLASE_CAMPO} max-w-48 uppercase`}
      />
      <p id="ar-codigo-ayuda" className="mt-1 text-xs text-suave">
        El mismo código que usa Compras (por ejemplo, 16047). No se puede cambiar después.
      </p>
      <label htmlFor="ar-desc" className={ETIQUETA}>
        Descripción
      </label>
      <input id="ar-desc" name="descripcion" required minLength={3} maxLength={200} placeholder="Azúcar de 1 kg" className={CLASE_CAMPO} />
      <label htmlFor="ar-unidad" className={ETIQUETA}>
        Unidad de medida
      </label>
      <input id="ar-unidad" name="unidad" required maxLength={40} placeholder="Kilogramo" className={CLASE_CAMPO} />
    </Accion>
  );
}

export function EditarArticulo({ articulo }: { articulo: ArticuloApi }) {
  const id = `ed-${articulo.id}`;
  return (
    <Accion
      accion={actualizarArticulo}
      ocultos={{ id: articulo.id }}
      texto="Editar"
      accesible={articulo.codigo}
      titulo={`Editar el artículo ${articulo.codigo}`}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`${id}-desc`} className={ETIQUETA}>
        Descripción
      </label>
      <input id={`${id}-desc`} name="descripcion" required minLength={3} maxLength={200} defaultValue={articulo.descripcion} className={CLASE_CAMPO} />
      <label htmlFor={`${id}-unidad`} className={ETIQUETA}>
        Unidad de medida
      </label>
      <input id={`${id}-unidad`} name="unidad" required maxLength={40} defaultValue={articulo.unidad} className={CLASE_CAMPO} />
      <label htmlFor={`${id}-activo`} className={ETIQUETA}>
        Estado
      </label>
      <select id={`${id}-activo`} name="activo" defaultValue={articulo.activo ? 'si' : 'no'} className={CLASE_CAMPO}>
        <option value="si">Activo</option>
        <option value="no">De baja (no se asigna a pedidos nuevos)</option>
      </select>
    </Accion>
  );
}
