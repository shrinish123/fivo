// Metro bundler config for the pnpm monorepo. Without this, Metro can't
// find packages hoisted to the workspace root (@fivo/api, @fivo/store,
// @fivo/ui), and pnpm's symlinks would confuse the resolver.
//
// Per Expo's monorepo guide: https://docs.expo.dev/guides/monorepos/

const { getDefaultConfig } = require("expo/metro-config");
const path = require("path");

const projectRoot = __dirname;
const workspaceRoot = path.resolve(projectRoot, "../..");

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

module.exports = config;
