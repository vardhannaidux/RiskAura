import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { setToken } from "@/lib/api";
import { fetchModelHealth, loadModelHealth, SAMPLE_MODEL_HEALTH } from "@/lib/modelHealth";
import Models from "@/pages/Models";

vi.mock("echarts-for-react", () => ({
  default: (props: { option: { series: { type: string }[] } }) => (
    <div data-testid="psi-heatmap">{props.option.series[0].type}</div>
  ),
}));

const live = (over: Record<string, unknown> = {}) => ({
  ...SAMPLE_MODEL_HEALTH, sample: undefined, note: undefined, ...over,
}) as typeof SAMPLE_MODEL_HEALTH;

describe("model health data", () => {
  it("sends the bearer token and reads /v1/models/health", async () => {
    setToken("tok");
    const spy = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(live()), { status: 200 }));
    const body = await fetchModelHealth();
    expect(String(spy.mock.calls[0][0])).toBe("http://localhost:8002/v1/models/health");
    expect((spy.mock.calls[0][1]?.headers as Headers).get("Authorization")).toBe("Bearer tok");
    expect(body.available).toBe(true);
  });

  it("reports live data when the API answers", async () => {
    const state = await loadModelHealth(async () => live());
    expect(state.source).toBe("live");
    expect(state.error).toBeNull();
  });

  it("falls back to the bundled sample and keeps the reason when the API fails", async () => {
    const state = await loadModelHealth(() => Promise.reject(new Error("Failed to fetch")));
    expect(state.source).toBe("sample");
    expect(state.error).toBe("Failed to fetch");
    expect(state.data.pr_curve?.recall.length).toBeGreaterThan(0);
  });
});

describe("Models page", () => {
  it("shows the charts from the sample when the API is unreachable", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    render(<Models />);
    expect(await screen.findByRole("status")).toHaveTextContent("Model API unavailable");
    expect(screen.getByText("Sample data")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Confusion matrix" })).toBeInTheDocument();
    expect(screen.getByTestId("psi-heatmap")).toHaveTextContent("heatmap");
    expect(screen.getByText("Precision-recall curve")).toBeInTheDocument();
    expect(screen.getByText("Calibration")).toBeInTheDocument();
    expect(screen.getByText("Champion vs challenger")).toBeInTheDocument();
  });

  it("renders live numbers and names the drifted features", async () => {
    const payload = live({
      psi: { features: [{ name: "payee_age_days", psi: 0.4, ks: 0.2, breach: true }], max_feature_psi: 0.4,
        drifted: true, breaches: ["payee_age_days"], generated_at: null },
      confusion_matrix: { threshold: 0.3, tp: 1234, fp: 56, fn: 7, tn: 98765, precision: 0.956, recall: 0.994 },
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(payload), { status: 200 }));
    render(<Models />);
    expect(await screen.findByText("Live")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getByText("Drift: payee_age_days")).toBeInTheDocument();
    expect(screen.getByText("1,234")).toBeInTheDocument();
  });

  it("marks sections as not available when the API has no data yet", async () => {
    const payload = live({ pr_curve: null, confusion_matrix: null, calibration_curve: null, psi: null, champion_challenger: null });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify(payload), { status: 200 }));
    render(<Models />);
    await waitFor(() => expect(screen.getAllByText(/Not available yet/).length).toBeGreaterThanOrEqual(4));
  });
});
