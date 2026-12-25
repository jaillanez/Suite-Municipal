import { readdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { NextRequest } from 'next/server';
import { ResponseBodyError, refreshTokenGrant } from 'openid-client';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { COOKIE_SESION, abrirSesion, sellarSesion } from '@/lib/sesion';

import { config, proxy } from './proxy';

vi.mock('server-only', () => ({}));
vi.mock('@/lib/oidc', () => ({ proveedor: async () => ({}) }));
vi.mock('openid-client', async (original) => ({
  ...(await original<typeof import('openid-client')>()),
  refreshTokenGrant: vi.fn(),
}));

const SECRETO = 'solo-pruebas-no-es-un-secreto-real-0123';
vi.stubEnv('APP_URL', 'http://localhost:3000');
vi.stubEnv('SESSION_SECRET', SECRETO);

const renovar = vi.mocked(refreshTokenGrant);
const ahora = () => Math.floor(Date.now() / 1000);

async function pedido(venceEn: number | null, method = 'GET') {
  const r = new NextRequest('http://localhost:3000/tesoreria/parte?dia=1', { method });
  if (venceEn !== null) {
    r.cookies.set(COOKIE_SESION, await sellarSesion({ accessToken: 'viejo', refreshToken: 'rt', venceEn }, SECRETO));
  }
  return r;
}

function rechazo() {
  return new ResponseBodyError('rechazado', {
    cause: { error: 'invalid_grant' },
    response: new Response(null, { status: 400 }),
  });
}

beforeEach(() => {
  renovar.mockReset();
  vi.spyOn(console, 'error').mockImplementation(() => undefined);
});

describe('proxy de la sesión', () => {
  it('cubre todas las carpetas del área privada', () => {
    const privado = fileURLToPath(new URL('./app/(privado)', import.meta.url));
    const carpetas = readdirSync(privado, { withFileTypes: true })
      .filter((e) => e.isDirectory())
      .map((e) => `/${e.name}/:path*`);
    // La del inspector está afuera porque abre sin señal, pero también pide sesión.
    expect([...config.matcher].sort()).toEqual([...carpetas, '/inspector/:path*', '/mi-cuenta/:path*'].sort());
  });

  it('no renueva mientras el token sirve', async () => {
    const r = await proxy(await pedido(ahora() + 200));
    expect(renovar).not.toHaveBeenCalled();
    expect(r.headers.get('x-middleware-next')).toBe('1');
  });

  it.each(['GET', 'POST'])('renueva el token vencido (%s)', async (metodo) => {
    renovar.mockResolvedValue({ access_token: 'nuevo', refresh_token: 'rt2', expires_in: 300 } as never);
    const r = await proxy(await pedido(ahora() - 60, metodo));
    expect(r.headers.get('x-middleware-next')).toBe('1');
    const sesion = await abrirSesion(r.cookies.get(COOKIE_SESION)?.value, SECRETO);
    expect(sesion).toMatchObject({ accessToken: 'nuevo', refreshToken: 'rt2' });
  });

  it('al abrir una pantalla con la sesión terminada, manda al ingreso y recuerda a dónde volver', async () => {
    renovar.mockRejectedValue(rechazo());
    const r = await proxy(await pedido(ahora() - 60));
    expect(r.headers.get('location')).toBe('http://localhost:3000/auth/login?volver=%2Ftesoreria%2Fparte%3Fdia%3D1');
  });

  it('un pedido de fondo con la sesión terminada no empieza un ingreso', async () => {
    const p = await pedido(null);
    p.headers.set('sec-fetch-mode', 'cors');
    const r = await proxy(p);
    expect(r.status).toBe(401);
    expect(r.headers.get('location')).toBeNull();
    expect(r.cookies.getAll()).toEqual([]);
  });

  it.each([ahora() - 60, null])('al guardar con la sesión terminada, no redirige', async (venceEn) => {
    renovar.mockRejectedValue(rechazo());
    const r = await proxy(await pedido(venceEn, 'POST'));
    expect(r.headers.get('location')).toBeNull();
    expect(r.headers.get('x-middleware-next')).toBe('1');
  });

  it('si Keycloak no responde, no borra la sesión', async () => {
    renovar.mockRejectedValue(new TypeError('fetch failed'));
    const r = await proxy(await pedido(ahora() - 60));
    expect(r.headers.get('location')).toBeNull();
    expect(r.cookies.get(COOKIE_SESION)).toBeUndefined();
  });
});
