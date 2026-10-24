// Metro bundler config for the pnpm monorepo. Without this, Metro can't
// find packages hoisted to the workspace root (@fivo/api, @fivo/store,
// @fivo/ui), and pnpm's symlinks would confuse the resolver.
//
// Per Expo's monorepo guide: https://docs.expo.dev/guides/monorepos/

const { getDefaultConfig } = require("expo/metro-config");
const path = require("path");

const projectRoot = __dirname;
const workspaceRoot = path.resolve(projectRoot, "../..");

// Note: @sentry/react-native/metro source map auto-upload is intentionally
// NOT wrapped here. EAS's pnpm install doesn't run @sentry/cli's
// post-install consistently, so the Gradle SentryUpload task ends up
// calling a non-existent binary and the build fails. Sentry's JS SDK
// still works (init in _layout.tsx fires events on real errors), they
// just come through with minified stack traces. Plan to wire manual
// source map upload via a CI step after EAS produces the bundle.
const config = getDefaultConfig(projectRoot);

// 1) Watch every file in the workspace, not just this app's tree, so edits
//    to @fivo/api etc. trigger Metro reloads.
config.watchFolders = [workspaceRoot];

// 2) Resolve modules from both this app's node_modules AND the workspace
//    root's hoisted node_modules.
config.resolver.nodeModulesPaths = [
  path.resolve(projectRoot, "node_modules"),
  path.resolve(workspaceRoot, "node_modules"),
];

// Expo SDK 56 already enables symlinks + package exports by default — no
// need to override (and expo-doctor flags those as risky overrides).

// 3) Web preview only (`expo start --web`): swap native-only modules for
//    stubs so the screens render in a browser. Native builds never see this.
const WEB_STUBS = {
  "expo-secure-store": path.resolve(projectRoot, "web-preview/secure-store.js"),
  "@react-native-google-signin/google-signin": path.resolve(projectRoot, "web-preview/native-stub.js"),
  "react-native-blob-util": path.resolve(projectRoot, "web-preview/native-stub.js"),
  "react-native-share": path.resolve(projectRoot, "web-preview/native-stub.js"),
  "@react-native-documents/picker": path.resolve(projectRoot, "web-preview/native-stub.js"),
};
config.resolver.resolveRequest = (context, moduleName, platform) => {
  if (platform === "web" && WEB_STUBS[moduleName]) {
    return { type: "sourceFile", filePath: WEB_STUBS[moduleName] };
  }
  return context.resolveRequest(context, moduleName, platform);
};

module.exports = config;
