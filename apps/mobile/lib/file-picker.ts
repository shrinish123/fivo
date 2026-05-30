import {
  errorCodes,
  isErrorWithCode,
  keepLocalCopy,
  pick,
  types,
  type DocumentPickerResponse,
} from "@react-native-documents/picker";
import { Platform } from "react-native";

// Thin wrapper around the native document picker. Filters to the
// content types our backend's /voice/command/file endpoint accepts —
// images and PDFs only. CSV / multi-page statements are deferred to
// the future bulk-import surface.
//
// On `react-native-document-picker` (the older lib) we used `copyTo`
// for sandbox stability. This package replaces that with a separate
// `keepLocalCopy` call; we call it for iOS only because Android's
// `content://` URIs work directly with most uploaders (including the
// expo-file-system uploadAsync path we use).
//
// Returns null when the user cancels so the caller can distinguish a
// graceful dismissal from a real error.
export interface PickedFile {
  uri: string;
  name: string;
  // Backend uses this to route to image vs PDF pipeline. Groq vision
  // accepts iOS HEIC and newer formats directly.
  mimeType: string;
  size: number | null;
}

export async function pickReceiptFile(): Promise<PickedFile | null> {
  try {
    // pick() returns a NonEmptyArray; allowMultiSelection=false (the
    // default) means we'll always get exactly one entry.
    const [picked] = await pick({
      type: [types.images, types.pdf],
      allowMultiSelection: false,
    });

    if (Platform.OS === "ios") {
      // iOS gives back a temporary file:// URI that the system may
      // invalidate after the picker callback. Copy into our cache so
      // the upload step (which happens after a state hop) can read it.
      const result = await keepLocalCopy({
        files: [
          {
            uri: picked.uri,
            fileName: picked.name ?? "upload",
          },
        ],
        destination: "cachesDirectory",
      });
      const copy = result[0];
      if (copy.status === "success") {
        return normalize(picked, copy.localUri);
      }
      // Fall through to the original URI; many iOS flows still work
      // for the immediate-upload case even without the copy.
    }
    return normalize(picked, picked.uri);
  } catch (err) {
    if (isErrorWithCode(err) && err.code === errorCodes.OPERATION_CANCELED) {
      return null;
    }
    throw err;
  }
}

function normalize(res: DocumentPickerResponse, uri: string): PickedFile {
  return {
    uri,
    name: res.name ?? "upload",
    mimeType: res.type ?? guessMimeFromName(res.name ?? ""),
    size: res.size ?? null,
  };
}

function guessMimeFromName(name: string): string {
  const lower = name.toLowerCase();
  if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
  if (lower.endsWith(".png")) return "image/png";
  if (lower.endsWith(".heic")) return "image/heic";
  if (lower.endsWith(".heif")) return "image/heif";
  if (lower.endsWith(".webp")) return "image/webp";
  if (lower.endsWith(".pdf")) return "application/pdf";
  return "application/octet-stream";
}
