// Web-preview stand-in for native-only modules (Google sign-in, blob
// download, share sheet, document picker). They call
// TurboModuleRegistry.getEnforcing on import, which crashes Expo web.
// The preview only needs the screens to render; these features stay
// phone-only. Every export is a no-op that rejects when called.
const unsupported = () => Promise.reject(new Error("Not available in the web preview"));
const handler = {
  get: (_target, key) => {
    if (key === "__esModule") return true;
    if (key === "default") return stub;
    if (key === "then") return undefined;
    return stub;
  },
  apply: () => unsupported(),
};
const stub = new Proxy(function () {}, handler);
module.exports = stub;
