import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MapView, visibleTxns } from "@/components/MapView";
import { TXNS, type TxnRow } from "@/lib/placeholder";

describe("MapView", () => {
  it("falls back to a list of flagged transactions without a token", () => {
    render(<MapView txns={TXNS} token="" />);
    expect(screen.getByText(/VITE_MAPBOX_TOKEN/)).toBeInTheDocument();
    const items = screen.getByRole("list", { name: /flagged/i }).querySelectorAll("li");
    expect(items).toHaveLength(TXNS.filter((t) => t.decision !== "APPROVE").length);
  });

  it("drops rows without coordinates and caps the marker count", () => {
    const bad = { ...TXNS[0], txn_id: "X", lat: Number.NaN } as TxnRow;
    const many = Array.from({ length: 700 }, (_, i) => ({ ...TXNS[1], txn_id: `T${i}` }));
    expect(visibleTxns([bad, ...TXNS]).map((t) => t.txn_id)).not.toContain("X");
    expect(visibleTxns(many)).toHaveLength(500);
  });
});
