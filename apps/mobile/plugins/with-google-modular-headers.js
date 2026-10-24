// Google Sign-In pulls in AppCheckCore, a Swift pod that imports
// GoogleUtilities and RecaptchaInterop. As static libraries those two have
// no module maps, so `pod install` fails on iOS. Turning on modular headers
// for just these two (CocoaPods' own suggested fix) is narrower than
// switching the whole app to `use_frameworks!`.
const { withDangerousMod } = require("expo/config-plugins");
const fs = require("fs");
const path = require("path");

const PODS = ["GoogleUtilities", "RecaptchaInterop"];
const MARKER = "# with-google-modular-headers";

module.exports = function withGoogleModularHeaders(config) {
  return withDangerousMod(config, [
    "ios",
    (cfg) => {
      const podfile = path.join(cfg.modRequest.platformProjectRoot, "Podfile");
      let contents = fs.readFileSync(podfile, "utf8");
      if (!contents.includes(MARKER)) {
        const lines = PODS.map((p) => `  pod '${p}', :modular_headers => true`).join("\n");
        // Inside the app target, right after Expo's autolinking call.
        contents = contents.replace(
          /(\n\s*use_expo_modules!\s*\n)/,
          `$1  ${MARKER}\n${lines}\n`,
        );
        if (!contents.includes(MARKER)) {
          throw new Error("with-google-modular-headers: use_expo_modules! not found in Podfile");
        }
        fs.writeFileSync(podfile, contents);
      }
      return cfg;
    },
  ]);
};
