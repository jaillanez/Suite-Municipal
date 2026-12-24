import { describe, expect, it } from 'vitest';

import type { CuentaBancoApi, ExtractoBreveApi, MovimientoApi } from './bancos';
import {
  agruparPorDia,
  bancoElegido,
  porBanco,
  tamanio,
  aCentavos,
  coincideComision,
  comisionEsperada,
  dondeEsta,
  explicarDiferenciaCanal,
  restoDiferencia,
  avisoComisionLote,
  porcentajeTexto,
  proponerCombinacion,
  claseSentido,
  deCentavos,
  fechaValida,
  filtrarMovimientos,
  filtrarPendientes,
  filtrarRenglones,
  leerFiltroConciliacion,
  leerCentavos,
  leerMes,
  mesCompleto,
  nombrePeriodo,
  porGrupo,
  porcentaje,
  primeroDelMes,
  rangoDelMes,
  situacionConciliacion,
  sumar,
} from './bancos';

describe('bancos y caja', () => {
  it('suma importes con signo sin coma flotante', () => {
    expect(aCentavos('-1500.5')).toBe(-150050n);
    expect(sumar(['0.10', '0.20'])).toBe('0.30');
    expect(sumar(['100000.00', '-117650.00'])).toBe('-17650.00');
    expect(sumar([])).toBe('0.00');
  });

  it('colorea según entre o salga plata', () => {
    expect(claseSentido('-1.00')).toContain('error');
    expect(claseSentido('1.00')).toContain('exito');
  });

  it('lee fechas de los filtros', () => {
    expect(primeroDelMes('2026-12-04')).toBe('2026-12-01');
    expect(fechaValida('2026-02-28')).toBe('2026-02-28');
    expect(fechaValida('2026-02-31')).toBeNull();
    expect(fechaValida('04/12/2026')).toBeNull();
    expect(fechaValida(undefined)).toBeNull();
  });
});

describe('porGrupo', () => {
  it('agrupa las filas de vínculos contables sin cambiar su orden', () => {
    const fila = (clave: string, grupo: string) => ({ clave, grupo, nombre: clave, cuenta: null });
    const grupos = porGrupo([
      fila('banco:1', 'Cuentas bancarias'),
      fila('tipo:pago', 'Movimientos del libro banco'),
      fila('banco:2', 'Cuentas bancarias'),
    ]);
    expect(grupos.map(([g, f]) => [g, f.map((x) => x.clave)])).toEqual([
      ['Cuentas bancarias', ['banco:1', 'banco:2']],
      ['Movimientos del libro banco', ['tipo:pago']],
    ]);
  });
});

describe("leerMes", () => {
  it("lee el mes del selector y rechaza lo inválido", () => {
    expect(leerMes("2026-11")).toEqual([2026, 11]);
    expect(leerMes("2026-13")).toBeNull();
    expect(leerMes("11/2026")).toBeNull();
    expect(leerMes(undefined)).toBeNull();
  });
});

describe('leerCentavos y deCentavos', () => {
  it('lee importes como los escribe Tesorería', () => {
    expect(leerCentavos('96.324,46')).toBe(9632446n);
    expect(leerCentavos('1234.5')).toBe(123450n);
    expect(leerCentavos('1.000')).toBe(100000n);
    expect(leerCentavos('$ 5,763.54')).toBe(576354n);
    expect(leerCentavos('')).toBe(0n);
    expect(leerCentavos('12,345')).toBeNull();
    expect(leerCentavos('abc')).toBeNull();
  });
  it('vuelve a texto de la API', () => {
    expect(deCentavos(8935058n)).toBe('89350.58');
    expect(deCentavos(-5n)).toBe('-0.05');
  });
});

describe("porcentaje", () => {
  it("muestra el porcentaje del colector con coma decimal", () => {
    expect(porcentaje("10.00")).toBe("10 %");
    expect(porcentaje("7.50")).toBe("7,5 %");
  });
});

describe('tamanio', () => {
  it('muestra el tamaño de un adjunto en B, KB o MB', () => {
    expect(tamanio(512)).toBe('512 B');
    expect(tamanio(250 * 1024)).toBe('250 KB');
    expect(tamanio(3.5 * 1024 * 1024)).toBe('3,5 MB');
  });

  it('arma el período de un mes completo (con febrero bisiesto)', () => {
    expect(rangoDelMes(2026, 6)).toEqual({
      desde: '2026-06-01',
      hasta: '2026-06-30',
    });
    expect(rangoDelMes(2026, 12)).toEqual({
      desde: '2026-12-01',
      hasta: '2026-12-31',
    });
    expect(rangoDelMes(2028, 2)).toEqual({
      desde: '2028-02-01',
      hasta: '2028-02-29',
    });
    expect(rangoDelMes(2026, 2)).toEqual({
      desde: '2026-02-01',
      hasta: '2026-02-28',
    });
  });

  it('reconoce si el período es un mes completo', () => {
    expect(mesCompleto('2026-06-01', '2026-06-30')).toBe('2026-06');
    expect(mesCompleto('2026-12-01', '2026-12-18')).toBeNull();
    expect(mesCompleto('2026-05-01', '2026-06-30')).toBeNull();
  });

  it('filtra el libro por texto, tipo, estado e importe', () => {
    const base = {
      tipo: 'x',
      sentido: 'ingreso',
      importe_con_signo: '0',
      origen: 'manual',
      anulado: false,
      motivo_anulacion: '',
      saldo: null,
      creado_por: '',
      anulable: true,
      canal_id: null,
      bruto: null,
    } as const;
    const movs: MovimientoApi[] = [
      {
        ...base,
        id: '1',
        fecha: '2026-10-01',
        tipo_etiqueta: 'Ingreso',
        importe: '543149.50',
        concepto: 'RECAUD. RED LINK',
        comprobante: '10000864653',
        conciliado: false,
      },
      {
        ...base,
        id: '2',
        fecha: '2026-10-01',
        tipo_etiqueta: 'Comisión',
        importe: '12000.00',
        concepto: 'Área Género',
        comprobante: '777',
        conciliado: true,
      },
      {
        ...base,
        id: '3',
        fecha: '2026-10-02',
        tipo_etiqueta: 'Ingreso',
        importe: '12000.00',
        concepto: 'Pago Fácil',
        comprobante: '',
        conciliado: false,
        anulado: true,
      },
    ];
    const ids = (f: Partial<Parameters<typeof filtrarMovimientos>[1]>) =>
      filtrarMovimientos(movs, {
        texto: '',
        tipo: '',
        estado: '',
        importe: '',
        ...f,
      }).map((m) => m.id);
    expect(ids({})).toEqual(['1', '2', '3']);
    expect(ids({ texto: 'red link' })).toEqual(['1']);
    expect(ids({ texto: 'genero' })).toEqual(['2']);
    expect(ids({ texto: '8646' })).toEqual(['1']);
    expect(ids({ tipo: 'Ingreso' })).toEqual(['1', '3']);
    expect(ids({ estado: 'sin_conciliar' })).toEqual(['1']);
    expect(ids({ estado: 'conciliado' })).toEqual(['2']);
    expect(ids({ estado: 'anulado' })).toEqual(['3']);
    expect(ids({ importe: '543.149,50' })).toEqual(['1']);
    expect(ids({ importe: '$ 12.000' })).toEqual(['2', '3']);
    expect(ids({ importe: 'abc' })).toEqual(['1', '2', '3']);
  });

  it('agrupa el libro por día con lo que entró, salió y el saldo al cierre', () => {
    const base = {
      tipo: 'x', tipo_etiqueta: 'x', sentido: 'ingreso', importe: '0', origen: 'manual', anulado: false,
      motivo_anulacion: '', creado_por: '', anulable: true, canal_id: null, bruto: null, concepto: '',
      comprobante: '', conciliado: false,
    } as const;
    const todos: MovimientoApi[] = [
      { ...base, id: '1', fecha: '2026-10-01', importe_con_signo: '100.50', saldo: '1100.50' },
      { ...base, id: '2', fecha: '2026-10-01', importe_con_signo: '-40.00', saldo: '1060.50' },
      { ...base, id: '3', fecha: '2026-10-01', importe_con_signo: '999.00', saldo: null, anulado: true },
      { ...base, id: '4', fecha: '2026-10-02', importe_con_signo: '10.00', saldo: '1070.50' },
    ];
    const dias = agruparPorDia(todos, todos);
    expect(dias.map((d) => [d.fecha, d.movimientos.length, d.entro, d.salio, d.saldo_cierre])).toEqual([
      ['2026-10-01', 3, '100.50', '-40.00', '1060.50'],
      ['2026-10-02', 1, '10.00', '0.00', '1070.50'],
    ]);
    // Filtrado: los totales son de lo mostrado, el saldo al cierre es el real del día.
    const filtrado = agruparPorDia([todos[0]!], todos);
    expect(filtrado.map((d) => [d.entro, d.salio, d.saldo_cierre])).toEqual([['100.50', '0.00', '1060.50']]);
  });

  it('filtra la conciliación: por defecto solo los sin conciliar', () => {
    const r = (id: string, fecha: string, importe: string, grupo: string | null, concepto = 'PRUEBA') => ({
      id, fecha, importe, grupo_id: grupo, concepto, comprobante: `C${id}`,
    });
    const renglones = [
      r('1', '2026-01-02', '60751.35', null, 'CR POR DEBIN PRUEBA'),
      r('2', '2026-01-02', '-6727.37', 'g1', 'DB COMISION BOTON DE PAGO'),
      r('3', '2026-01-05', '-12268.70', null, 'FV COM CONVENIO'),
    ];
    const ids = (p: Record<string, string>) => filtrarRenglones(renglones, leerFiltroConciliacion(p)).map((x) => x.id);
    expect(ids({})).toEqual(['1', '3']);
    expect(ids({ estado: 'raro' })).toEqual(['1', '3']);
    expect(ids({ estado: 'conciliado' })).toEqual(['2']);
    expect(ids({ estado: 'todos' })).toEqual(['1', '2', '3']);
    expect(ids({ estado: 'todos', texto: 'comision' })).toEqual(['2']);
    expect(ids({ texto: 'c3' })).toEqual(['3']);
    expect(ids({ importe: '12.268,70' })).toEqual(['3']);
    expect(ids({ desde: '2026-01-03' })).toEqual(['3']);
    expect(ids({ hasta: '2026-01-02', estado: 'todos' })).toEqual(['1', '2']);
    expect(ids({ desde: '2026-13-01' })).toEqual(['1', '3']);
    const base = {
      tipo: 'x', tipo_etiqueta: 'x', sentido: 'egreso', importe_con_signo: '-1', origen: 'manual', anulado: false,
      motivo_anulacion: '', saldo: null, creado_por: '', anulable: true, canal_id: null, bruto: null, conciliado: false,
    } as const;
    const pend: MovimientoApi[] = [
      { ...base, id: 'a', fecha: '2026-01-02', importe: '100.00', concepto: 'Cheque KAZAN', comprobante: '6893' },
      { ...base, id: 'b', fecha: '2026-01-09', importe: '200.00', concepto: 'Cheque OTRO', comprobante: '6895' },
    ];
    expect(filtrarPendientes(pend, leerFiltroConciliacion({ texto: 'kazan' })).map((m) => m.id)).toEqual(['a']);
    expect(filtrarPendientes(pend, leerFiltroConciliacion({ importe: '200' })).map((m) => m.id)).toEqual(['b']);
  });
});

describe('cuentas para una conciliación nueva', () => {
  const cuenta = (extra: Partial<CuentaBancoApi>): CuentaBancoApi => ({
    id: 'c1', banco: 'PRUEBA', numero: '1', denominacion: '', activa: true, libro_abierto: true, fecha_inicio: null,
    saldo_inicial: null, saldo: null, cheques_sin_debitar: 0, importe_cheques_sin_debitar: '0.00',
    conciliaciones_abiertas: [], conciliada_hasta: null, ...extra,
  });
  it('nombra el mes entero o las dos fechas', () => {
    expect(nombrePeriodo('2026-01-01', '2026-01-31')).toBe('enero de 2026');
    expect(nombrePeriodo('2028-02-01', '2028-02-29')).toBe('febrero de 2028');
    expect(nombrePeriodo('2026-10-01', '2026-10-15')).toBe('01/10/2026 al 15/10/2026');
  });

  it('separa las conciliaciones por banco y por cuenta', () => {
    const e = (id: string, cuenta_id: string, cerrado = false): ExtractoBreveApi => ({
      id, cuenta_id, cuenta: '', desde: '2026-01-01', hasta: '2026-01-31', saldo_inicial: '0', saldo_final: '0',
      cerrado, renglones: 0, sueltos: 0, cerrado_por: null,
    });
    const cuentas = [
      cuenta({ id: 's', banco: 'PRUEBA Sur' }),
      cuenta({ id: 'n1', banco: 'PRUEBA Nación', numero: '1' }),
      cuenta({ id: 'n2', banco: 'prueba  nacion', numero: '2' }),
      cuenta({ id: 'x', banco: 'PRUEBA Sin libro', libro_abierto: false }),
      cuenta({ id: 'v', banco: 'PRUEBA Vieja', activa: false }),
    ];
    const bancos = porBanco(cuentas, [e('1', 's'), e('2', 's'), e('3', 'n2', true), e('4', 'v', true)]);
    expect(bancos.map((b) => [b.clave, b.enCurso, b.cuentas.map((c) => c.id)])).toEqual([
      ['prueba-nacion', 0, ['n1', 'n2']],
      ['prueba-sur', 2, ['s']],
      ['prueba-vieja', 0, ['v']],
    ]);
    expect(bancos[0]?.cuentas[1]?.cerradas.map((x) => x.id)).toEqual(['3']);
    const elegido = (banco: string, c: string) => bancoElegido(bancos, { banco, cuenta: c })?.clave;
    expect(elegido('prueba-nacion', '')).toBe('prueba-nacion');
    expect(elegido('', 'v')).toBe('prueba-vieja');
    expect(elegido('', '')).toBe('prueba-sur'); // el primero con algo en curso
    expect(bancoElegido([], { banco: '', cuenta: '' })).toBeUndefined();
  });

  it('dice qué tiene conciliado y en curso', () => {
    const abiertas = [
      { id: 'e1', desde: '2026-02-01', hasta: '2026-02-28' },
      { id: 'e2', desde: '2026-03-01', hasta: '2026-03-15' },
    ];
    expect(situacionConciliacion(cuenta({}))).toBe('');
    expect(situacionConciliacion(cuenta({ libro_abierto: false }))).toBe('falta cargar el saldo inicial de su libro');
    expect(situacionConciliacion(cuenta({ conciliada_hasta: '2026-01-31', conciliaciones_abiertas: abiertas }))).toBe(
      'conciliada hasta el 31/01/2026; en curso: febrero de 2026, 01/03/2026 al 15/03/2026',
    );
  });
});

describe('comisión de la empresa', () => {
  it('muestra el porcentaje sin ceros de más', () => {
    expect(porcentajeTexto('4.8400')).toBe('4,84');
    expect(porcentajeTexto('3.5695')).toBe('3,5695');
    expect(porcentajeTexto('5.0000')).toBe('5');
  });

  it('reconoce la comisión con el mismo margen que el servidor', () => {
    expect(comisionEsperada(1_000_000n, '4.8400')).toBe(48_400n);
    expect(coincideComision(1_000_000n, 48_490n, '4.8400')).toBe(true);
    expect(coincideComision(1_000_000n, 48_501n, '4.8400')).toBe(false);
    expect(coincideComision(100_000_000n, 4_845_000n, '4.8400')).toBe(true);
    expect(coincideComision(100_000_000n, 4_845_001n, '4.8400')).toBe(false);
    expect(coincideComision(1_000_000n, 48_400n, null)).toBe(false);
    expect(coincideComision(1_000_000n, -48_400n, '4.8400')).toBe(false);
  });
});

describe('combinaciones de «Ver el día»', () => {
  const x = (id: string, fecha: string, importe: string) => ({ id, fecha, importe });
  const D = '2026-05-05';

  it('elige la suma exacta de varios lotes, aunque sean de otro día', () => {
    const lotes = [x('a', '2026-05-04', '100.10'), x('b', '2026-05-06', '200.20'), x('c', D, '999.00')];
    const r = proponerCombinacion(lotes, [x('m', D, '300.30'), x('n', '2026-05-04', '50.00')], D);
    expect(r).toEqual({ tipo: 'exacta', lotes: ['a', 'b'], cobros: ['m'], diferencia: 0n });
  });

  it('un lote con varios cobros', () => {
    const r = proponerCombinacion([x('a', D, '300.30')], [x('m', D, '100.10'), x('n', D, '200.20')], D);
    expect(r).toMatchObject({ tipo: 'exacta', lotes: ['a'], cobros: ['m', 'n'] });
  });

  it('sin suma exacta, prefiere el casi igual con los mismos centavos a una suma más cercana', () => {
    const lotes = [x('a', '2026-05-04', '4384370.66'), x('b', D, '2478925.89'), x('c', D, '1920744.00')];
    const r = proponerCombinacion(lotes, [x('m', D, '4399670.66')], D);
    expect(r).toEqual({ tipo: 'centavos', lotes: ['a'], cobros: ['m'], diferencia: 1_530_000n });
  });

  it('si no hay nada mejor, avisa que es solo la más cercana', () => {
    const r = proponerCombinacion([x('a', D, '100.00'), x('b', D, '70.05')], [x('m', D, '165.00')], D);
    expect(r).toEqual({ tipo: 'cercana', lotes: ['a', 'b'], cobros: ['m'], diferencia: -505n });
  });

  it('si la empresa descuenta, solo lo exacto o lo que explica su porcentaje', () => {
    const lotes = [x('a', D, '9516.00')];
    const cobros = [x('m', D, '9500.00'), x('n', D, '10000.00')];
    expect(proponerCombinacion(lotes, cobros, D, true, '4.8400')).toMatchObject({ cobros: ['n'], tipo: 'exacta' });
    expect(proponerCombinacion(lotes, cobros, D, true, null)).toBeNull();
  });

  it('no propone nada que no incluya algo del día, ni sin candidatos', () => {
    const otro = '2026-05-04';
    expect(proponerCombinacion([x('a', otro, '10.00')], [x('m', otro, '10.00')], D)).toBeNull();
    expect(proponerCombinacion([], [x('m', D, '10.00')], D)).toBeNull();
  });
});

describe('explicarDiferenciaCanal', () => {
  it('solo nombra la comisión si la empresa la descuenta de lo que deposita', () => {
    expect(explicarDiferenciaCanal('15300.00', true)).toContain('comisión');
    expect(explicarDiferenciaCanal('15300.00', false)).toBe('el libro tiene más: cobrado y todavía no acreditado');
    expect(explicarDiferenciaCanal('-10.00', false)).toBe('el banco acreditó más: cobros de otros días');
  });
});

describe('restoDiferencia', () => {
  it('lo del banco resta y lo del libro suma, con su signo', () => {
    expect(restoDiferencia('15300.00', [])).toBe('15300.00');
    expect(restoDiferencia('15300.00', [{ importe: '15000.00', es_banco: true }])).toBe('300.00');
    expect(restoDiferencia('15300.00', [{ importe: '-15300.00', es_banco: false }])).toBe('0.00');
    expect(restoDiferencia('-20.00', [{ importe: '-20.00', es_banco: true }])).toBe('0.00');
  });
});

describe('comisión debitada junto a su depósito', () => {
  const c = {
    importe: '830.00', iva: '174.30', lotes: 1, total_lotes: '40000.00', tasa: '2.1500', esperada: '860.00', coincide: false,
  };

  it('dice cuánto falta y qué importe quedaría sin comisión', () => {
    const texto = avisoComisionLote(c)?.replace(/\u00a0/g, ' ');
    expect(texto).toBe(
      'No da el porcentaje: al 2,15 % serían $ 860,00. El banco cobró $ 30,00 de menos, como si unos $ 1.395,00 no hubieran pagado comisión.',
    );
    expect(avisoComisionLote({ ...c, importe: '870.00' })).toMatch(/10,00 de más\.$/);
  });

  it('no avisa si coincide o si no se sabe de qué depósito es', () => {
    expect(avisoComisionLote({ ...c, coincide: true })).toBeNull();
    expect(avisoComisionLote({ ...c, tasa: null, esperada: null, lotes: 0 })).toBeNull();
  });
});

describe('partes de un cobro armado', () => {
  const parte = { id: '1', fecha: '2025-12-12', comprobante: '', importe: '10.00' };
  it('dice en qué período está cada depósito, si no es el que se mira', () => {
    expect(dondeEsta({ ...parte, desde: null, hasta: null }, '2026-01-01')).toBe('antes del comienzo del libro');
    expect(dondeEsta({ ...parte, desde: '2026-02-01', hasta: '2026-02-28' }, '2026-01-01')).toBe('en febrero de 2026');
    expect(dondeEsta({ ...parte, desde: '2026-01-01', hasta: '2026-01-31' }, '2026-01-01')).toBe('');
  });
});
