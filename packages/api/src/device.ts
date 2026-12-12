/** The device's timezone (e.g. "Asia/Kolkata"). An account counts its days
 * and months in it until the user picks another in Settings. */
export function deviceTimezone(): string | undefined {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    return undefined;
  }
}
