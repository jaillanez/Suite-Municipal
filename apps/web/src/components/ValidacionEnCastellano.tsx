'use client';

import { useEffect } from 'react';

import { mensajeValidacion } from '@/lib/validacion';

type Campo = HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;

/**
 * Pone en castellano los avisos que muestra el navegador al enviar un formulario con un campo mal
 * cargado. Se monta una sola vez, en la página raíz, y vale para todos los formularios.
 */
export function ValidacionEnCastellano() {
  useEffect(() => {
    const marcados = new Set<Campo>();

    function alFallar(e: Event) {
      const campo = e.target as Campo;
      if (!('validity' in campo)) return;
      // Un aviso propio del campo (por ejemplo, el de CampoFecha) ya está en castellano.
      if (campo.validity.customError && !marcados.has(campo)) return;
      campo.setCustomValidity('');
      if (campo.validity.valid) return;
      const entrada = campo instanceof HTMLInputElement ? campo : null;
      campo.setCustomValidity(
        mensajeValidacion(campo.validity, {
          tipo: campo.type,
          largo: campo.value.length,
          min: entrada?.min,
          max: entrada?.max,
          minLargo: 'minLength' in campo ? campo.minLength : undefined,
          maxLargo: 'maxLength' in campo ? campo.maxLength : undefined,
          patron: entrada?.pattern,
          titulo: campo.title,
        }),
      );
      marcados.add(campo);
    }

    // El aviso se saca antes del próximo intento: si quedara puesto, el campo seguiría trabado.
    function limpiar() {
      marcados.forEach((c) => c.setCustomValidity(''));
      marcados.clear();
    }

    const eventos = ['input', 'change', 'click', 'keydown', 'reset'] as const;
    document.addEventListener('invalid', alFallar, true);
    eventos.forEach((n) => document.addEventListener(n, limpiar, true));
    return () => {
      document.removeEventListener('invalid', alFallar, true);
      eventos.forEach((n) => document.removeEventListener(n, limpiar, true));
    };
  }, []);
  return null;
}
