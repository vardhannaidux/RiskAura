import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent } from "@/components/ui/dialog";
import { Select } from "@/components/ui/misc";
import { KNOWN_SCENARIOS, label } from "@/lib/attacks";

const schema = z.object({
  fraudType: z.string().max(64).optional(),
  notes: z.string().trim().max(500, "Keep notes under 500 characters").optional(),
});
export type LabelForm = z.infer<typeof schema>;

/** Confirm a label before it is written: labels feed retraining, so a mis-click is costly. */
export function LabelDialog({ open, isFraud, caseId, busy, onCancel, onConfirm }: {
  open: boolean; isFraud: boolean; caseId: string; busy: boolean; onCancel: () => void; onConfirm: (f: LabelForm) => void;
}) {
  const { register, handleSubmit, formState: { errors } } = useForm<LabelForm>({ resolver: zodResolver(schema) });
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onCancel()}>
      <DialogContent title={isFraud ? "Confirm fraud" : "Mark as not fraud"}
        description={`${caseId}: this label is recorded in the audit log and used in the next training run.`}>
        <form onSubmit={handleSubmit(onConfirm)} className="space-y-4">
          {isFraud && (
            <div className="space-y-1.5">
              <label htmlFor="fraud-type" className="text-sm font-medium">Fraud type</label>
              <Select id="fraud-type" className="w-full" {...register("fraudType")}>
                <option value="">Not sure</option>
                {KNOWN_SCENARIOS.map((s) => <option key={s} value={s}>{label(s)}</option>)}
              </Select>
            </div>
          )}
          <div className="space-y-1.5">
            <label htmlFor="notes" className="text-sm font-medium">Notes <span className="font-normal text-muted-foreground">(optional)</span></label>
            <textarea id="notes" rows={3} {...register("notes")} aria-invalid={!!errors.notes}
              className="w-full rounded-md border border-border bg-surface p-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" />
            {errors.notes && <p className="text-xs text-danger">{errors.notes.message}</p>}
          </div>
          <div className="flex justify-end gap-2">
            <DialogClose asChild><Button type="button" variant="ghost">Cancel</Button></DialogClose>
            <Button type="submit" variant={isFraud ? "destructive" : "default"} disabled={busy}>
              {busy ? "Saving…" : isFraud ? "Confirm fraud" : "Not fraud"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
