// Mobile-only export download + share. Mirrors what the web's
// downloadAuthed() does (auth header + Content-Disposition filename),
// but uses RN's native plumbing instead of DOM:
//
//   1. react-native-blob-util pulls the file with the Authorization
//      header set, streams the response body straight to disk in the
//      app's cache dir, and returns the local path.
//   2. react-native-share opens the system share sheet with that local
//      path. iOS shows the share-to-Files/AirDrop/Mail dialog; Android
//      shows the system chooser via FileProvider (the lib registers
//      one for us automatically).
//
// We deliberately avoid expo-sharing / expo-file-system here — the
// MEMORY note about Expo wrappers applies (see feedback_mobile_native
// _over_expo_wrappers.md). Native libs cost one EAS rebuild and then
// stay out of the way.

import { BASE_URL, getAccessToken } from "@fivo/api";
import ReactNativeBlobUtil from "react-native-blob-util";
import Share from "react-native-share";

interface DownloadOptions {
  /** Path under /api/v1, e.g. "/exports/transactions.csv". */
  path: string;
  /** Filename used both for the cached file and the share sheet hint. */
  filename: string;
  /** MIME type for the share intent. */
  mimeType: string;
  /** Optional extra query params; keys with undefined values are dropped. */
  query?: Record<string, string | undefined>;
}

export async function downloadAndShare({
  path,
  filename,
  mimeType,
  query,
}: DownloadOptions): Promise<void> {
  const token = getAccessToken();
  if (!token) {
    throw new Error("Not authenticated — sign in again to export.");
  }

  // Build the final URL, honoring any callsite-supplied query params.
  const qs = query
    ? Object.entries(query)
        .filter(([, v]) => v !== undefined && v !== "")
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v!)}`)
        .join("&")
    : "";
  const url = `${BASE_URL}${path}${qs ? `?${qs}` : ""}`;

  // Stage the file in the platform's cache dir under the requested
  // filename so the share sheet shows a sensible name.
  const cacheDir = ReactNativeBlobUtil.fs.dirs.CacheDir;
  const destPath = `${cacheDir}/${filename}`;

  const res = await ReactNativeBlobUtil.config({
    // path: write directly to disk instead of base64-ing into memory.
    path: destPath,
    fileCache: true,
  }).fetch("GET", url, {
    Authorization: `Bearer ${token}`,
  });

  const status = res.info().status;
  if (status < 200 || status >= 300) {
    // Pull a short body excerpt to help diagnose 4xx/5xx without
    // dumping the entire error page to the user.
    let detail = "";
    try {
      detail = (await res.text()).slice(0, 200);
    } catch {
      // ignore — text() can fail when body was streamed straight to disk
    }
    throw new Error(`Export failed (HTTP ${status}). ${detail}`.trim());
  }

  const localPath = res.path();
  // Android needs `file://` prefix for FileProvider lookups; iOS is
  // happy either way. react-native-share handles both shapes but
  // prefixing keeps Android's content resolver from getting confused.
  const fileUri = localPath.startsWith("file://")
    ? localPath
    : `file://${localPath}`;

  try {
    await Share.open({
      url: fileUri,
      type: mimeType,
      filename, // hint for the share target's "Save as" dialog
      failOnCancel: false,
    });
  } finally {
    // Best-effort cleanup. Some share targets (Drive, Mail) hold the
    // file by URI for a few seconds after the sheet closes, so don't
    // delete eagerly — let the OS GC the cache dir on its own schedule.
    void localPath;
  }
}

export function transactionsCsvFilename(): string {
  // ISO date so the file sorts naturally in Downloads.
  const today = new Date().toISOString().slice(0, 10);
  return `fivo-transactions-${today}.csv`;
}

export function monthlySummaryPdfFilename(month: string | undefined): string {
  const label = month ?? new Date().toISOString().slice(0, 7);
  return `fivo-summary-${label}.pdf`;
}
