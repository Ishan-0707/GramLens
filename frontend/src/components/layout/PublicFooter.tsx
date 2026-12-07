import { Link } from "react-router-dom";

import { BrandMark } from "@/components/layout/BrandMark";

export function PublicFooter() {
  return (
    <footer className="border-t border-border bg-card">
      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-4 py-10 sm:px-6 md:flex-row md:items-center md:justify-between">
        <div>
          <BrandMark />
          <p className="mt-2 max-w-md text-xs leading-relaxed text-muted-foreground">
            Rural Development Intelligence &amp; Planning Platform. Designed for transparent,
            geospatially grounded infrastructure evaluation and capital prioritization.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-6 text-xs text-muted-foreground">
          <a href="#overview" className="hover:text-foreground">
            Overview
          </a>
          <a href="#capabilities" className="hover:text-foreground">
            Capabilities
          </a>
          <a href="#workflow" className="hover:text-foreground">
            Workflow
          </a>
          <a href="#developers" className="hover:text-foreground">
            Developers
          </a>
          <Link to="/app" className="hover:text-foreground">
            Dashboard Shell
          </Link>
          <Link to="/login" className="hover:text-foreground">
            Sign In
          </Link>
        </div>
      </div>
      <div className="border-t border-border bg-muted/40">
        <div className="mx-auto flex max-w-6xl flex-col justify-between gap-2 px-4 py-3 text-[11px] text-muted-foreground sm:flex-row sm:px-6">
          <span>GramLens — Rural Development Intelligence &amp; Planning Platform</span>
          <span>Architecture: React + Vite + FastAPI + PostgreSQL/PostGIS</span>
        </div>
      </div>
    </footer>
  );
}
