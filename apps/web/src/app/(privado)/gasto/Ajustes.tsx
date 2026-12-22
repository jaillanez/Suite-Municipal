'use client';

import { CLASE_CAMPO } from '@/components/Modal';
import type { OficinaApi } from '@/lib/expedientes';
import { importeParaCampo, PASOS_OFICINA, type AccesoGastoApi, type FormaApi, type SaldoApi } from '@/lib/gasto';
import { pesos } from '@/lib/presupuesto';

import { Accion } from '../presupuesto/Accion';
import { actualizarForma, configurar, crearForma, fijarAfectado, fijarNumeracion } from './acciones';

const ETIQUETA = 'mt-4 block text-sm font-medium';

export function EditarAfectado({ saldo, anio }: { saldo: SaldoApi; anio: number }) {
  return (
    <Accion
      accion={fijarAfectado}
      ocultos={{ partida: saldo.partida, anio: String(anio) }}
      texto="Editar"
      accesible={`lo afectado de ${saldo.partida_formateada}`}
      titulo={`Afectado antes del sistema: ${saldo.partida_formateada}`}
      descripcion={`${saldo.descripcion}. Crédito vigente ${pesos(saldo.credito_vigente)}. Escribí lo que ya está afectado en el sistema anterior de Contaduría (preventivas de ${anio} hechas fuera de este sistema).`}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`af-${saldo.partida}`} className={ETIQUETA}>
        Importe afectado
      </label>
      <input
        id={`af-${saldo.partida}`}
        name="importe"
        inputMode="decimal"
        required
        defaultValue={importeParaCampo(saldo.afectado_previo)}
        className={`${CLASE_CAMPO} max-w-56 text-right`}
      />
    </Accion>
  );
}

export function EditarNumero({
  tipo,
  anio,
  proximo,
}: {
  tipo: 'preventiva' | 'intervencion' | 'compromiso' | 'orden_compra';
  anio: number;
  proximo: number;
}) {
  const que = {
    preventiva: 'preventiva',
    intervencion: 'intervención de Auditoría',
    compromiso: 'compromiso de gastos',
    orden_compra: 'orden de compra',
  }[tipo];
  return (
    <Accion
      accion={fijarNumeracion}
      ocultos={{ tipo, anio: String(anio) }}
      texto="Cambiar"
      accesible={`el próximo número de ${que}`}
      titulo={`Próximo número de ${que} (${anio})`}
      descripcion="Para seguir la numeración que se usa hoy. No puede ser menor que un número ya usado en el año."
      textoConfirmar="Guardar"
    >
      <label htmlFor={`nu-${tipo}`} className={ETIQUETA}>
        Próximo número
      </label>
      <input
        id={`nu-${tipo}`}
        name="proximo"
        inputMode="numeric"
        pattern="\d{1,6}"
        required
        defaultValue={proximo}
        className={`${CLASE_CAMPO} max-w-40`}
      />
    </Accion>
  );
}

export function EditarOficinas({ acceso, oficinas }: { acceso: AccesoGastoApi; oficinas: OficinaApi[] }) {
  return (
    <Accion
      accion={configurar}
      ocultos={{}}
      texto="Editar"
      titulo="Qué oficina hace cada paso"
      textoConfirmar="Guardar"
      variante="principal"
    >
      {PASOS_OFICINA.map((p) => (
        <div key={p.campo}>
          <label htmlFor={`co-${p.campo}`} className={ETIQUETA}>
            {p.etiqueta}
          </label>
          <select id={`co-${p.campo}`} name={p.campo} defaultValue={String(acceso[p.campo])} className={CLASE_CAMPO}>
            {oficinas
              .filter((o) => o.activa)
              .map((o) => (
                <option key={o.codigo} value={o.codigo}>
                  {o.nombre}
                </option>
              ))}
          </select>
        </div>
      ))}
    </Accion>
  );
}

export function AgregarForma() {
  return (
    <Accion
      accion={crearForma}
      ocultos={{}}
      texto="Agregar forma"
      titulo="Agregar forma de contratación"
      textoConfirmar="Agregar"
      variante="principal"
    >
      <label htmlFor="fo-nombre" className={ETIQUETA}>
        Nombre
      </label>
      <input
        id="fo-nombre"
        name="nombre"
        required
        minLength={3}
        maxLength={120}
        placeholder="Por ejemplo: Concurso de precios"
        className={CLASE_CAMPO}
      />
    </Accion>
  );
}

export function EditarForma({ forma }: { forma: FormaApi }) {
  return (
    <Accion
      accion={actualizarForma}
      ocultos={{ id: forma.id }}
      texto="Editar"
      accesible={forma.nombre}
      titulo={`Editar «${forma.nombre}»`}
      textoConfirmar="Guardar"
    >
      <label htmlFor={`fe-${forma.id}`} className={ETIQUETA}>
        Nombre
      </label>
      <input
        id={`fe-${forma.id}`}
        name="nombre"
        required
        minLength={3}
        maxLength={120}
        defaultValue={forma.nombre}
        className={CLASE_CAMPO}
      />
      <label htmlFor={`fa-${forma.id}`} className={ETIQUETA}>
        Estado
      </label>
      <select id={`fa-${forma.id}`} name="activa" defaultValue={forma.activa ? 'si' : 'no'} className={CLASE_CAMPO}>
        <option value="si">Activa</option>
        <option value="no">Dada de baja</option>
      </select>
    </Accion>
  );
}
