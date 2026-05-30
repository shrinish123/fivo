// Tiny module-scope cache so the tabs layout only probes /users/me once
// per session for the onboarding check. Lifting it out of the tabs layout
// avoids the circular import that would happen if onboarding.tsx tried to
// import a reset helper directly from (tabs)/_layout.tsx.

interface OnboardingCheck {
  checked: boolean;
  needsOnboarding: boolean;
}

export const onboardingCheckCache: OnboardingCheck = {
  checked: false,
  needsOnboarding: false,
};

export function resetOnboardingCheck(): void {
  onboardingCheckCache.checked = false;
  onboardingCheckCache.needsOnboarding = false;
}

export function markOnboarded(): void {
  onboardingCheckCache.checked = true;
  onboardingCheckCache.needsOnboarding = false;
}
