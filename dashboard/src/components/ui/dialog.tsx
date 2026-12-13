import * as D from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

export const Dialog = D.Root;
export const DialogTrigger = D.Trigger;
export const DialogClose = D.Close;

export function DialogContent({ className, children, title, description, ...p }:
  React.ComponentProps<typeof D.Content> & { title: string; description?: string }) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm data-[state=open]:animate-[fadein_150ms]" />
      <D.Content
        className={cn("fixed left-1/2 top-1/2 z-50 w-[min(92vw,30rem)] -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-elevated p-5 shadow-2xl focus:outline-none data-[state=open]:animate-slide-in", className)}
        {...p}
      >
        <D.Title className="text-base font-semibold">{title}</D.Title>
        {description && <D.Description className="mt-1 text-sm text-muted-foreground">{description}</D.Description>}
        <div className="mt-4">{children}</div>
        <D.Close aria-label="Close" className="absolute right-3 top-3 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
          <X className="h-4 w-4" aria-hidden />
        </D.Close>
      </D.Content>
    </D.Portal>
  );
}

/** Side drawer (sheet) for detail panels. */
export function SheetContent({ className, children, title, description, ...p }:
  React.ComponentProps<typeof D.Content> & { title: string; description?: string }) {
  return (
    <D.Portal>
      <D.Overlay className="fixed inset-0 z-50 bg-black/50 data-[state=open]:animate-[fadein_150ms]" />
      <D.Content
        className={cn("fixed inset-y-0 right-0 z-50 flex w-[min(100vw,36rem)] flex-col border-l border-border bg-elevated shadow-2xl focus:outline-none data-[state=open]:animate-[fadein_150ms]", className)}
        {...p}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border p-4">
          <div className="min-w-0">
            <D.Title className="truncate text-base font-semibold">{title}</D.Title>
            {description && <D.Description className="mt-0.5 text-sm text-muted-foreground">{description}</D.Description>}
          </div>
          <D.Close aria-label="Close panel" className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
            <X className="h-4 w-4" aria-hidden />
          </D.Close>
        </div>
        <div className="flex-1 overflow-y-auto p-4">{children}</div>
      </D.Content>
    </D.Portal>
  );
}
