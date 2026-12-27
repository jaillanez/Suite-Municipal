import type { Metadata } from 'next';

import { elegida, Pestanas } from '@/components/Pestanas';
import type { ConfiguracionAntenasApi, RenglonApi } from '@/lib/antenas';
import { medida } from '@/lib/antenas';
import { CLASE_CAMPO } from '@/lib/clases';
import { fechaHora, MESES } from '@/lib/fechas';

import { Accion } from '../../presupuesto/Accion';
import { guardarAccesos, guardarCobro, guardarInspeccion, guardarPlanes, guardarRenglon } from '../acciones';
import { ANTENAS, leer } from '../datos';
import { ErrorDeCarga } from '../Partes';
import { Formulario } from './Formulario';

export const metadata: Metadata = { title: 'Configuración · Antenas' };

const CAMPO = `${CLASE_CAMPO} font-normal`;
const PESTANAS = [
  { clave: 'accesos', titulo: 'Quién hace qué' },
  { clave: 'cobro', titulo: 'Cobro' },
  { clave: 'planes', titulo: 'Planes de pago' },
  { clave: 'habilitacion', titulo: 'Papeles' },
  { clave: 'inspeccion', titulo: 'Inspección' },
];

export default async function Configuracion({ searchParams }: { searchParams: Promise<Record<string, string | string[]>> }) {
  const actual = elegida(PESTANAS, (await searchParams).ver);
  const r = await leer<ConfiguracionAntenasApi>(`${ANTENAS}/configuracion`, 'No pudimos cargar la configuración.');
  if (!r.ok) return <ErrorDeCarga mensaje={r.mensaje} />;
  const c = r.datos;
  return (
    <div className="space-y-4">
      <Pestanas base="/antenas/configuracion" pestanas={PESTANAS} actual={actual} />
      {actual === 'accesos' && <Accesos c={c} />}
      {actual === 'cobro' && <Cobro c={c} />}
      {actual === 'planes' && <Planes c={c} />}
      {actual === 'habilitacion' && (
        <Renglones lista="documentos" titulo="Papeles que se piden para habilitar" boton="Agregar papel" renglones={c.documentos} />
      )}
      {actual === 'inspeccion' && <Inspeccion c={c} />}
      <p className="text-xs text-suave">
        Último cambio: {fechaHora(c.actualizado_en)}, {c.actualizado_por}.
      </p>
    </div>
  );
}

function Tilde({ nombre, valor, children }: { nombre: string; valor: boolean; children: React.ReactNode }) {
  return (
    <label className="flex items-start gap-2">
      <input type="checkbox" name={nombre} defaultChecked={valor} className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </label>
  );
}

function Numero({ nombre, valor, children }: { nombre: string; valor: number | string; children: React.ReactNode }) {
  return (
    <label className="font-medium">
      {children}
      <input name={nombre} inputMode="decimal" required maxLength={6} defaultValue={valor} className={CAMPO} />
    </label>
  );
}

function Accesos({ c }: { c: ConfiguracionAntenasApi }) {
  const a = c.ajustes;
  return (
    <Formulario accion={guardarAccesos}>
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-3">
          <label className="block font-medium">
            Oficina del municipio que se ocupa
            <select name="oficina" defaultValue={a.oficina} disabled={!c.elige_oficinas} className={CAMPO}>
              <option value="">La oficina de Rentas</option>
              {c.oficinas.map((o) => (
                <option key={o.codigo} value={o.codigo}>
                  {o.nombre}
                </option>
              ))}
            </select>
          </label>
          <fieldset disabled={!c.elige_oficinas}>
            <legend className="font-medium">Oficinas que solo consultan</legend>
            <p className="text-xs text-suave">Rentas ya puede consultar.</p>
            <div className="mt-1 max-h-40 space-y-1 overflow-y-auto rounded-md border border-borde p-2">
              {c.oficinas.map((o) => (
                <label key={o.codigo} className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    name="oficinas_consulta"
                    value={o.codigo}
                    defaultChecked={a.oficinas_consulta.includes(o.codigo)}
                  />
                  {o.nombre}
                </label>
              ))}
            </div>
          </fieldset>
          {!c.elige_oficinas && <p className="text-xs text-suave">Las oficinas las elige un administrador.</p>}
        </div>
        <div className="space-y-3">
          <label className="block font-medium">
            Empresa que inspecciona
            <input name="empresa" required minLength={3} maxLength={120} defaultValue={a.empresa} className={CAMPO} />
          </label>
          <fieldset className="space-y-2">
            <legend className="font-medium">Qué puede hacer la empresa</legend>
            <Tilde nombre="empresa_carga" valor={a.empresa_carga}>
              Cargar, corregir y dar de baja antenas y contribuyentes
            </Tilde>
            <Tilde nombre="empresa_carga_existentes" valor={a.empresa_carga_existentes}>
              Cargar antenas que ya estaban instaladas
            </Tilde>
            <Tilde nombre="empresa_inspecciona" valor={a.empresa_inspecciona}>
              Registrar inspecciones
            </Tilde>
            <Tilde nombre="empresa_emite" valor={a.empresa_emite}>
              Cargar lo que se paga y emitir boletas
            </Tilde>
            <Tilde nombre="empresa_planes" valor={a.empresa_planes}>
              Armar planes de pago
            </Tilde>
            <Tilde nombre="empresa_deuda" valor={a.empresa_deuda}>
              Cargar deuda anterior
            </Tilde>
            <Tilde nombre="empresa_habilita" valor={a.empresa_habilita}>
              Habilitar una antena nueva
            </Tilde>
            <Tilde nombre="empresa_anula" valor={a.empresa_anula}>
              Anular deudas y boletas, y dar de baja planes
            </Tilde>
          </fieldset>
        </div>
      </div>
    </Formulario>
  );
}

function Cobro({ c }: { c: ConfiguracionAntenasApi }) {
  const a = c.ajustes;
  const importes = c.importes.map((i) => (
    <option key={i.valor} value={i.valor}>
      {i.etiqueta}
    </option>
  ));
  return (
    <Formulario accion={guardarCobro}>
      <p className="mb-3 text-suave">Los importes son los de la ordenanza y se cambian en Rentas, Valores de la OTA.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid grid-cols-2 gap-3">
          <Numero nombre="vence_dia" valor={a.vence_dia}>
            La anual vence el día
          </Numero>
          <label className="font-medium">
            del mes de
            <select name="vence_mes" defaultValue={a.vence_mes} className={CAMPO}>
              {MESES.map((m, i) => (
                <option key={m} value={i + 1}>
                  {m}
                </option>
              ))}
            </select>
          </label>
        </div>
        <Numero nombre="altura_corte" valor={medida(a.altura_corte)}>
          En azotea, paga más si supera (metros)
        </Numero>
        <Numero nombre="dias_boleta" valor={a.dias_boleta}>
          Días para pagar la boleta de una habilitación
        </Numero>
        <Numero nombre="dias_boleta_vencida" valor={a.dias_boleta_vencida}>
          Días para pagar una boleta con mora
        </Numero>
        <label className="font-medium">
          Una torre en azotea paga por año como
          <select name="torre_azotea" defaultValue={a.torre_azotea} className={CAMPO}>
            <option value="">Sin definir: no se cobra</option>
            {importes}
          </select>
        </label>
        <label className="font-medium">
          En la azotea de una vivienda paga como
          <select name="azotea_vivienda" defaultValue={a.azotea_vivienda} className={CAMPO}>
            <option value="">Sin definir: no se cobra</option>
            {importes}
          </select>
        </label>
        <div className="sm:col-span-2">
          <Tilde nombre="alta_paga_anual" valor={a.alta_paga_anual}>
            Una antena nueva paga también la inspección del mismo año
          </Tilde>
        </div>
      </div>
    </Formulario>
  );
}

function Planes({ c }: { c: ConfiguracionAntenasApi }) {
  const a = c.ajustes;
  return (
    <Formulario accion={guardarPlanes}>
      <p className="mb-3 text-suave">Los porcentajes de interés y la quita se cambian en Rentas, Valores de la OTA.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Numero nombre="cuotas_maximas" valor={a.cuotas_maximas}>
          Cantidad máxima de cuotas
        </Numero>
        <Numero nombre="dias_primera_cuota" valor={a.dias_primera_cuota}>
          Días hasta la primera cuota
        </Numero>
        <label className="font-medium sm:col-span-2">
          Cómo se calcula el interés de las cuotas
          <select name="sistema_interes" defaultValue={a.sistema_interes} className={CAMPO}>
            <option value="sobre_saldo">Sobre lo que falta pagar, con cuota fija</option>
            <option value="directo">Sobre toda la deuda, repartido en partes iguales</option>
          </select>
        </label>
        <div className="sm:col-span-2">
          <Tilde nombre="plan_solo_vencidas" valor={a.plan_solo_vencidas}>
            El plan es solo para deuda vencida
          </Tilde>
        </div>
      </div>
    </Formulario>
  );
}

function Inspeccion({ c }: { c: ConfiguracionAntenasApi }) {
  return (
    <div className="space-y-4">
      <Formulario accion={guardarInspeccion}>
        <div className="grid items-end gap-4 sm:grid-cols-2">
          <Numero nombre="dias_subsanar" valor={c.ajustes.dias_subsanar}>
            Días para corregir lo observado
          </Numero>
          <Tilde nombre="exige_inspeccion" valor={c.ajustes.exige_inspeccion}>
            Para habilitar hace falta una inspección conforme
          </Tilde>
        </div>
      </Formulario>
      <Renglones lista="controles" titulo="Qué se controla en cada inspección" boton="Agregar punto" renglones={c.controles} />
    </div>
  );
}

function Renglones({
  lista,
  titulo,
  boton,
  renglones,
}: {
  lista: 'documentos' | 'controles';
  titulo: string;
  boton: string;
  renglones: RenglonApi[];
}) {
  const campos = (r?: RenglonApi) => (
    <div className="mt-3 space-y-3 text-sm">
      <label className="block font-medium">
        Nombre
        <input name="texto" required minLength={3} maxLength={200} defaultValue={r?.texto} className={CAMPO} />
      </label>
      {lista === 'documentos' && (
        <Tilde nombre="obligatorio" valor={r?.obligatorio ?? true}>
          Obligatorio para habilitar
        </Tilde>
      )}
      <Tilde nombre="activo" valor={r?.activo ?? true}>
        Se pide
      </Tilde>
    </div>
  );
  return (
    <section>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">{titulo}</h2>
        <Accion accion={guardarRenglon} ocultos={{ lista }} texto={boton} titulo={boton} textoConfirmar="Guardar">
          {campos()}
        </Accion>
      </div>
      <ul className="mt-2 divide-y divide-borde rounded-md border border-borde bg-white text-sm">
        {renglones.map((r) => (
          <li key={r.id} className="flex items-center justify-between gap-3 px-3 py-1.5">
            <span className={r.activo ? '' : 'text-suave line-through'}>
              {r.texto}
              {!r.obligatorio && ' (opcional)'}
            </span>
            <Accion
              accion={guardarRenglon}
              ocultos={{ lista, id: r.id }}
              texto="Cambiar"
              accesible={r.texto}
              titulo="Cambiar"
              textoConfirmar="Guardar"
            >
              {campos(r)}
            </Accion>
          </li>
        ))}
      </ul>
    </section>
  );
}
