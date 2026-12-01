import { LogOut } from 'lucide-react';

export function BotonSalir({ className = '' }: { className?: string }) {
  return (
    <form action="/auth/logout" method="post">
      <button
        type="submit"
        className={`inline-flex items-center gap-2 rounded-md border border-borde bg-white px-3 py-2 text-sm hover:bg-fondo ${className}`}
      >
        <LogOut aria-hidden className="size-4" />
        Salir
      </button>
    </form>
  );
}
