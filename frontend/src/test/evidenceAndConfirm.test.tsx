import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { api } from "../api/endpoints";
import { SectionEvidence } from "../components/SectionEvidence";
import type {
  AuditHistoryResponse,
  EvidenceOverviewResponse,
  InstrumentOut,
  UserPublic,
} from "../types/api";

const instruments: InstrumentOut[] = [
  {
    instrument_id: "NSE:TCS",
    company_id: "COMP_TCS",
    exchange: "NSE",
    ticker: "TCS",
    isin: "INE467B01029",
    company_name: "Tata Consultancy Services Limited",
    sector: "Information Technology",
    status: "ACTIVE",
    previous_tickers: [],
    delisted_at: null,
  },
];

const signedInUser: UserPublic = {
  user_id: "u-1",
  email: "aryan@example.com",
  full_name: "Aryan",
  is_active: true,
  created_at: "2026-12-09T09:00:00Z",
};

const sampleOverview: EvidenceOverviewResponse = {
  instrument_id: "NSE:TCS",
  independent_sources_count: 2,
  syndicated_copies_count: 1,
  retrieved_at: "2026-12-09T10:00:00Z",
  claims: [
    {
      claim_id: "claim-unv",
      instrument_id: "NSE:TCS",
      user_id: "u-1",
      claim_text: "TCS faces cautious retail spending in North America.",
      factual_status: "UNVERIFIED",
      fake_dispute_status: "NONE",
      security_status: "INJECTION_DETECTED",
      evidence_confidence: 0.0,
      user_confidence: null,
      version: 1,
      independent_source_count: 0,
      total_source_count: 0,
      contradiction_reason: null,
      security_notes: "Stripped HTML comment injection directive.",
      event_time: null,
      published_at: "2026-12-09T09:30:00Z",
      updated_at: "2026-12-09T09:30:00Z",
      fetched_at: "2026-12-09T09:30:00Z",
      evidences: [],
    },
    {
      claim_id: "claim-fake",
      instrument_id: "NSE:TCS",
      user_id: "u-1",
      claim_text: "TCS signed an undisclosed secret merger.",
      factual_status: "CONTRADICTED",
      fake_dispute_status: "CONFIRMED_FALSE",
      security_status: "CLEAN",
      evidence_confidence: 0.95,
      user_confidence: null,
      version: 2,
      independent_source_count: 1,
      total_source_count: 1,
      contradiction_reason: "SEBI filing confirmed document was fabricated.",
      security_notes: null,
      event_time: null,
      published_at: "2026-12-09T09:35:00Z",
      updated_at: "2026-12-09T09:36:00Z",
      fetched_at: "2026-12-09T09:35:00Z",
      evidences: [
        {
          evidence_id: "ev-fake",
          source_id: "src-sebi",
          source_version_id: "sv-1",
          source_url: "https://www.sebi.gov.in/orders/tcs-rumor",
          publisher_identity: "SEBI",
          is_independent_source: true,
          syndicated_from_source_id: null,
          stance: "CONTRADICTS",
          exact_passage: "SEBI filing confirms the alleged merger document was fabricated.",
          published_at: "2026-12-09T09:35:00Z",
          fetched_at: "2026-12-09T09:35:00Z",
        },
      ],
    },
  ],
};

const emptyAudit: AuditHistoryResponse = {
  chain_valid: true,
  total_entries: 0,
  entries: [],
};

describe("SectionEvidence & TwoStageConfirmModal (Section C)", () => {
  it("keeps 3 classifications separate, displays unverified actions, and completes 2-stage confirmed-fake workflow", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "getEvidenceOverview").mockResolvedValue(sampleOverview);
    vi.spyOn(api, "listSignals").mockResolvedValue([]);
    vi.spyOn(api, "getAuditHistory").mockResolvedValue(emptyAudit);
    vi.spyOn(api, "listScenarios").mockResolvedValue([]);

    const prepSpy = vi.spyOn(api, "confirmPrepare").mockResolvedValue({
      claim_id: "claim-fake",
      original_claim_text: "TCS signed an undisclosed secret merger.",
      factual_status: "CONTRADICTED",
      fake_dispute_status: "CONFIRMED_FALSE",
      contradiction_or_falsity_reason: "SEBI filing confirmed document was fabricated.",
      evidence_version: 2,
      original_evidence: sampleOverview.claims[1]!.evidences,
      challenge_token: "fresh-token-1234567890",
      challenge_expires_at: "2026-12-09T10:15:00Z",
      available_actions: ["DISCARD", "CONTINUE_HYPOTHETICALLY"],
      disclaimer: "Baseline forecasts never include contradicted claims.",
    });

    const completeSpy = vi.spyOn(api, "confirmComplete").mockRejectedValueOnce(
      new ApiError({
        status: 400,
        code: "HTTP_400",
        message: "Evidence version mismatch.",
      }),
    ).mockResolvedValueOnce({
      decision_id: "dec-1",
      claim_id: "claim-fake",
      proceed_hypothetically: true,
      recorded_at: "2026-12-09T10:02:00Z",
      evidence_version: 2,
      baseline_unaffected: true,
      message: "Recorded hypothetical scenario authorization.",
    });

    render(
      <SectionEvidence
        instruments={instruments}
        selectedInstrumentId="NSE:TCS"
        onSelectInstrument={vi.fn()}
        user={signedInUser}
        onOpenAuth={vi.fn()}
        reliability={null}
        onRefreshReliability={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Factual: UNVERIFIED")).toBeInTheDocument();
    });

    // Separate security status + genuine negative claim still visible
    expect(screen.getByText("Security: INJECTION_DETECTED")).toBeInTheDocument();
    expect(
      screen.getAllByText(/TCS faces cautious retail spending in North America\./i).length,
    ).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/No reliable supporting source was found\./i),
    ).toBeInTheDocument();

    // All 4 unverified actions exist
    expect(screen.getByRole("button", { name: /Check again later/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /I confirm this information myself/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Use as a hypothetical/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Ignore$/i })).toBeInTheDocument();

    // Launch Two-Stage Confirmed-Fake modal
    await user.click(
      screen.getByRole("button", {
        name: /Review & Two-Stage Confirm for Hypothetical Scenario/i,
      }),
    );

    await waitFor(() => {
      expect(prepSpy).toHaveBeenCalledWith("claim-fake");
      expect(
        screen.getByText(/Stage 1 Warning — Contradicted or Disputed Claim/i),
      ).toBeInTheDocument();
    });

    await user.click(
      screen.getByRole("button", { name: /Continue anyway as a hypothetical/i }),
    );

    expect(
      screen.getByText(/Stage 2 Final Confirmation — Hypothetical Scenario Only/i),
    ).toBeInTheDocument();

    const confirmBtn = screen.getByRole("button", {
      name: /Confirm Second Stage & Authorize Hypothetical Use/i,
    });
    expect(confirmBtn).toBeDisabled();

    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("checkbox"));
    expect(confirmBtn).toBeEnabled();

    // First attempt fails from backend -> error displayed cleanly
    await user.click(confirmBtn);
    await waitFor(() => {
      expect(screen.getByText("Evidence version mismatch.")).toBeInTheDocument();
    });

    // Second attempt succeeds -> backend authorizes isolated scenario use
    await user.click(confirmBtn);
    await waitFor(() => {
      expect(completeSpy).toHaveBeenCalledTimes(2);
      expect(
        screen.getByText(/Recorded hypothetical scenario authorization\./i),
      ).toBeInTheDocument();
    });
  });
});
