import type { ReactNode } from "react";
import { LogoMark } from "./Brand";

export function AuthLayout({ title, subtitle, children, footer, top }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode; top?: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex h-16 items-center px-6">
        <div className="flex items-center gap-2 font-semibold tracking-tight">
          <LogoMark />
          <span className="text-md">Lumen</span>
          <span className="ml-1 hidden text-sm font-normal text-ink-3 sm:inline">Learning Management</span>
        </div>
      </header>
      <main className="flex flex-1 items-start justify-center px-4 pb-16 pt-6 sm:pt-14">
        <div className="w-full max-w-[400px]">
          {top}
          <div className="mb-6">
            <h1 className="text-2xl font-semibold">{title}</h1>
            {subtitle && <p className="mt-1.5 text-base text-ink-2">{subtitle}</p>}
          </div>
          <div className="panel p-5 shadow-xs sm:p-6">{children}</div>
          {footer && <div className="mt-5 text-center text-sm text-ink-2">{footer}</div>}
        </div>
      </main>
      <footer className="px-6 py-5 text-center text-xs text-ink-3">
        Department of Computer Science · Course portal
      </footer>
    </div>
  );
}
