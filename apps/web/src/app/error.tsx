'use client';

export default function ErrorGeneral({ reset }: { error: Error; reset: () => void }) {
  return (
    <main className="mx-auto max-w-lg px-4 py-16">
      <h1 className="text-xl font-semibold">Algo no salió bien</h1>
      <p className="mt-3 text-suave">
        No pudimos mostrar esta página. Intentá de nuevo; si el problema sigue, avisá al área de sistemas.
      </p>
      <button
        type="button"
        onClick={reset}
        className="mt-6 rounded-md bg-marca-600 px-4 py-2 text-sm font-medium text-white"
      >
        Reintentar
      </button>
    </main>
  );
}
