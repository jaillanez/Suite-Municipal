/* Usuarios FICTICIOS de prueba (los carga `python -m municipal.modules.identidad.usuarios_prueba`).
 * Se ingresa con el DNI; las pruebas siguen nombrándolos como antes (admin.prueba, etc.). */
const DNI = {
  'admin.prueba': '99000001',
  'usuario.prueba': '99000002',
  'revisor.prueba': '99000003',
  'contador.prueba': '99000004',
  'hacienda.prueba': '99000005',
  'sector.prueba': '99000006',
  'mesa.prueba': '99000007',
  'compras.prueba': '99000008',
  'sin.acceso': '99000009',
};

function dniDe(usuario) {
  const dni = DNI[usuario];
  if (!dni) throw new Error(`No hay usuario de prueba «${usuario}»`);
  return dni;
}

module.exports = { DNI, dniDe };
