import { EncryptJWT } from 'jose';
import { describe, expect, it } from 'vitest';

import {
  abrirSesion,
  dniValido,
  limpiarDni,
  requiereRenovacion,
  rutaInternaSegura,
  sellarSesion,
  type Sesion,
} from './sesion';

const SECRETO = 'secreto-de-prueba-con-mas-de-32-caracteres';
const OTRO_SECRETO = 'otro-secreto-de-prueba-con-mas-de-32-caracteres';
const SESION: Sesion = { accessToken: 'at-prueba', refreshToken: 'rt-prueba', venceEn: 2_000_000_000 };

describe('cookie de sesión', () => {
  it('se sella y se abre con el mismo secreto', async () => {
    const valor = await sellarSesion(SESION, SECRETO);
    expect(valor).not.toContain('at-prueba');
    expect(await abrirSesion(valor, SECRETO)).toEqual(SESION);
  });

  it('no se abre con otro secreto', async () => {
    const valor = await sellarSesion(SESION, SECRETO);
    expect(await abrirSesion(valor, OTRO_SECRETO)).toBeNull();
  });

  it('rechaza un valor alterado o vacío', async () => {
    const valor = await sellarSesion(SESION, SECRETO);
    const alterado = valor.slice(0, -4) + (valor.endsWith('AAAA') ? 'BBBB' : 'AAAA');
    expect(await abrirSesion(alterado, SECRETO)).toBeNull();
    expect(await abrirSesion(undefined, SECRETO)).toBeNull();
    expect(await abrirSesion('basura', SECRETO)).toBeNull();
  });

  it('rechaza una cookie vencida', async () => {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(SECRETO));
    const vencida = await new EncryptJWT({ ...SESION })
      .setProtectedHeader({ alg: 'dir', enc: 'A256GCM' })
      .setIssuedAt(1_000)
      .setExpirationTime(2_000)
      .encrypt(new Uint8Array(digest));
    expect(await abrirSesion(vencida, SECRETO)).toBeNull();
  });
});

describe('requiereRenovacion', () => {
  it('pide renovar con menos de 60 segundos de vida', () => {
    expect(requiereRenovacion({ ...SESION, venceEn: 1_000 }, 941)).toBe(true);
    expect(requiereRenovacion({ ...SESION, venceEn: 1_000 }, 940)).toBe(false);
  });
});

describe('rutaInternaSegura', () => {
  it.each([
    ['/configuracion', '/configuracion'],
    ['/inicio?x=1', '/inicio?x=1'],
    ['//evil.example', '/inicio'],
    ['/\\evil.example', '/inicio'],
    ['https://evil.example', '/inicio'],
    ['', '/inicio'],
    [undefined, '/inicio'],
  ])('%s → %s', (entrada, esperado) => {
    expect(rutaInternaSegura(entrada)).toBe(esperado);
  });
});

describe('DNI', () => {
  it('acepta puntos y espacios y exige de 7 a 9 dígitos', () => {
    expect(limpiarDni('20.123.456')).toBe('20123456');
    expect(dniValido(limpiarDni(' 20 123 456 '))).toBe(true);
    expect(dniValido('123456')).toBe(false);
    expect(dniValido('20123456a')).toBe(false);
  });
});
