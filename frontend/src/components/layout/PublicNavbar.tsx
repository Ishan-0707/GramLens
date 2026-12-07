import { ArrowRight, Menu, X } from "lucide-react";
import * as React from "react";
import { Link } from "react-router-dom";

import { BrandMark } from "@/components/layout/BrandMark";
import { ThemeToggle } from "@/components/shared/ThemeToggle";
import { Button } from "@/components/ui/button";

export function PublicNavbar() {
  const [mobileOpen, setMobileOpen] = React.useState(false);

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-card/90 backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4 sm:px-6">
        <Link to="/" aria-label="GramLens Home">
          <BrandMark />
        </Link>

        <nav className="hidden items-center gap-6 text-sm text-muted-foreground md:flex">
          <a href="#overview" className="transition-colors hover:text-foreground">
            Overview
          </a>
          <a href="#capabilities" className="transition-colors hover:text-foreground">
            Capabilities
          </a>
          <a href="#workflow" className="transition-colors hover:text-foreground">
            Workflow
          </a>
          <a href="#about" className="transition-colors hover:text-foreground">
            About
          </a>
          <a href="#developers" className="transition-colors hover:text-foreground">
            Developers
          </a>
        </nav>

        <div className="hidden items-center gap-2 md:flex">
          <ThemeToggle />
          <Button variant="outline" size="sm" asChild>
            <Link to="/login">Sign In</Link>
          </Button>
          <Button size="sm" asChild>
            <Link to="/app">
              Open Workspace
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
        </div>

        <div className="flex items-center gap-2 md:hidden">
          <ThemeToggle />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Toggle navigation menu"
            onClick={() => setMobileOpen((prev) => !prev)}
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </Button>
        </div>
      </div>

      {mobileOpen ? (
        <div className="border-t border-border bg-card px-4 py-3 md:hidden">
          <div className="flex flex-col gap-2 text-sm">
            <a
              href="#overview"
              onClick={() => setMobileOpen(false)}
              className="rounded px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Overview
            </a>
            <a
              href="#capabilities"
              onClick={() => setMobileOpen(false)}
              className="rounded px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Capabilities
            </a>
            <a
              href="#workflow"
              onClick={() => setMobileOpen(false)}
              className="rounded px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Workflow
            </a>
            <a
              href="#about"
              onClick={() => setMobileOpen(false)}
              className="rounded px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              About
            </a>
            <a
              href="#developers"
              onClick={() => setMobileOpen(false)}
              className="rounded px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              Developers
            </a>
            <div className="mt-2 flex gap-2 border-t border-border pt-3">
              <Button variant="outline" size="sm" className="flex-1" asChild>
                <Link to="/login">Sign In</Link>
              </Button>
              <Button size="sm" className="flex-1" asChild>
                <Link to="/app">Open Workspace</Link>
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </header>
  );
}
