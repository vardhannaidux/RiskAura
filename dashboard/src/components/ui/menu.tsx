import * as M from "@radix-ui/react-dropdown-menu";
import * as P from "@radix-ui/react-popover";
import * as T from "@radix-ui/react-tooltip";
import * as React from "react";
import { cn } from "@/lib/utils";

const panel = "z-50 min-w-[12rem] rounded-lg border border-border bg-elevated p-1 text-sm shadow-xl data-[state=open]:animate-slide-in";

export const DropdownMenu = M.Root;
export const DropdownMenuTrigger = M.Trigger;
export const DropdownMenuContent = ({ className, sideOffset = 6, ...p }: React.ComponentProps<typeof M.Content>) => (
  <M.Portal><M.Content sideOffset={sideOffset} className={cn(panel, className)} {...p} /></M.Portal>
);
export const DropdownMenuItem = ({ className, ...p }: React.ComponentProps<typeof M.Item>) => (
  <M.Item className={cn("flex cursor-pointer select-none items-center gap-2 rounded-md px-2 py-1.5 outline-none data-[highlighted]:bg-muted data-[disabled]:opacity-50", className)} {...p} />
);
export const DropdownMenuLabel = ({ className, ...p }: React.ComponentProps<typeof M.Label>) => (
  <M.Label className={cn("px-2 py-1.5 text-xs font-medium text-muted-foreground", className)} {...p} />
);
export const DropdownMenuSeparator = () => <M.Separator className="my-1 h-px bg-border" />;
export const DropdownMenuRadioGroup = M.RadioGroup;
export const DropdownMenuRadioItem = ({ className, children, ...p }: React.ComponentProps<typeof M.RadioItem>) => (
  <M.RadioItem className={cn("flex cursor-pointer select-none items-center justify-between gap-2 rounded-md px-2 py-1.5 outline-none data-[highlighted]:bg-muted", className)} {...p}>
    {children}
    <M.ItemIndicator><span className="h-1.5 w-1.5 rounded-full bg-primary" aria-hidden /></M.ItemIndicator>
  </M.RadioItem>
);

export const Popover = P.Root;
export const PopoverTrigger = P.Trigger;
export const PopoverContent = ({ className, sideOffset = 6, align = "end", ...p }: React.ComponentProps<typeof P.Content>) => (
  <P.Portal><P.Content sideOffset={sideOffset} align={align} className={cn(panel, "p-0", className)} {...p} /></P.Portal>
);

export const TooltipProvider = T.Provider;
/** Short hint on hover/focus; never the only place critical information appears. */
export function Tip({ label, children, side = "top" }: { label: React.ReactNode; children: React.ReactElement; side?: "top" | "right" | "bottom" | "left" }) {
  return (
    <T.Root delayDuration={250}>
      <T.Trigger asChild>{children}</T.Trigger>
      <T.Portal>
        <T.Content side={side} sideOffset={6} className="z-50 max-w-xs rounded-md border border-border bg-elevated px-2 py-1 text-xs shadow-lg">
          {label}
        </T.Content>
      </T.Portal>
    </T.Root>
  );
}
