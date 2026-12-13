import { LogOut, Monitor, Moon, Rows3, Sun, UserRound } from "lucide-react";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup,
  DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/menu";
import { setToken } from "@/lib/api";
import { formatIst } from "@/lib/format";
import { useShallow } from "zustand/react/shallow";
import { useAuthStore } from "@/store/auth";
import { type Density, type MotionPref, type Theme, useUiStore } from "@/store/ui";

export function ProfileMenu() {
  const session = useAuthStore((s) => s.session);
  const { theme, density, motion, set } = useUiStore(useShallow((s) => ({ theme: s.theme, density: s.density, motion: s.motion, set: s.set })));
  if (!session) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button aria-label={`Account: ${session.username} (${session.role})`}
          className="flex items-center gap-2 rounded-md px-2 py-1.5 text-sm hover:bg-muted">
          <span className="grid h-7 w-7 place-items-center rounded-full bg-primary/15 text-xs font-semibold uppercase text-primary">
            {session.username.slice(0, 2)}
          </span>
          <span className="hidden text-left leading-tight sm:block">
            <span className="block font-medium">{session.username}</span>
            <span className="block text-2xs capitalize text-muted-foreground">{session.role}</span>
          </span>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-60">
        <DropdownMenuLabel>
          <span className="flex items-center gap-2 text-foreground"><UserRound className="h-4 w-4" aria-hidden />{session.username}</span>
          <span className="mt-0.5 block font-normal capitalize">Role: {session.role}</span>
          {session.expiresAt && <span className="block font-normal">Session until {formatIst(session.expiresAt, false)}</span>}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>Theme</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={theme} onValueChange={(v) => set({ theme: v as Theme })}>
          <DropdownMenuRadioItem value="dark"><span className="flex items-center gap-2"><Moon className="h-4 w-4" aria-hidden />Dark</span></DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="light"><span className="flex items-center gap-2"><Sun className="h-4 w-4" aria-hidden />Light</span></DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <DropdownMenuLabel>Density</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={density} onValueChange={(v) => set({ density: v as Density })}>
          <DropdownMenuRadioItem value="comfortable"><span className="flex items-center gap-2"><Rows3 className="h-4 w-4" aria-hidden />Comfortable</span></DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="compact"><span className="flex items-center gap-2"><Rows3 className="h-4 w-4" aria-hidden />Compact</span></DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <DropdownMenuLabel>Motion</DropdownMenuLabel>
        <DropdownMenuRadioGroup value={motion} onValueChange={(v) => set({ motion: v as MotionPref })}>
          <DropdownMenuRadioItem value="system"><span className="flex items-center gap-2"><Monitor className="h-4 w-4" aria-hidden />Follow system</span></DropdownMenuRadioItem>
          <DropdownMenuRadioItem value="reduced"><span className="flex items-center gap-2"><Monitor className="h-4 w-4" aria-hidden />Reduced</span></DropdownMenuRadioItem>
        </DropdownMenuRadioGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => setToken(null)}><LogOut className="h-4 w-4" aria-hidden />Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
