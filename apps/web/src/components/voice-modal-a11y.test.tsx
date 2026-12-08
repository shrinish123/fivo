import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { violations } from "@/test/a11y";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@fivo/api", () => ({
  ApiError: class ApiError extends Error {},
  commitVoiceCommand: vi.fn(),
  parseVoiceCommand: vi.fn(),
  transcribeAudio: vi.fn(),
  streamAgentTurn: vi.fn(),
  listAgentSessions: vi.fn(async () => []),
  listAgentMessages: vi.fn(),
  commitAgentProposal: vi.fn(),
  cancelAgentProposal: vi.fn(),
}));

import { VoiceModal } from "./voice-modal";

describe("VoiceModal accessibility", () => {
  it("names its round button by the label shown under it", async () => {
    // No microphone in the test browser, so the modal settles on its
    // "try again" state; the button is the same one in every state.
    const { baseElement } = render(<VoiceModal open={true} onClose={() => {}} />);

    const button = await screen.findByTestId("voice-primary");
    await waitFor(() => expect(button.getAttribute("aria-label")).toBeTruthy());
    // The icon inside is decoration; the name is the words beside it.
    expect(baseElement.textContent).toContain(button.getAttribute("aria-label")!);
    expect(await violations(baseElement)).toEqual([]);
  });
});
