import Link from 'next/link';

export default function NoEncontrada() {
  return (
    <main className="mx-auto max-w-lg px-4 py-16">
      <h1 className="text-xl font-semibold">Página no encontrada</h1>
      <p className="mt-3 text-suave">La dirección no existe o cambió.</p>
      <Link href="/" className="mt-6 inline-block text-marca-600 underline">
        Ir al inicio
      </Link>
    </main>
  );
}
