// Hands a page to the SmartUI CLI that is running this script.
//
// This is what smartuiSnapshot() from @lambdatest/playwright-driver does, with
// one difference: that function logs a failure and carries on, so a snapshot
// SmartUI never received looks captured. These calls throw instead, and the
// run counts the state as failed.
import { createRequire } from "node:module";

const utils = createRequire(import.meta.url)("@lambdatest/sdk-utils");
let serializer = null;

/** Throws unless a SmartUI CLI server is listening (`smartui exec -- ...`). */
export async function requireSmartUI() {
  if (!(await utils.isSmartUIRunning())) {
    throw new Error("No SmartUI server found. Run through the CLI: npx smartui --config .smartui.json exec -- node capture.mjs (or use --dry)");
  }
}

export async function snapshot(page, name, options = {}) {
  // The script that turns the live page into HTML; the CLI serves it.
  serializer ??= utils.fetchDOMSerializer().then((res) => res.body.data.dom);
  await page.evaluate(await serializer);
  const { dom } = await page.evaluate(() => ({ dom: SmartUIDOM.serialize({}) }));
  const { body } = await utils.postSnapshot({ dom, url: page.url(), name, options }, "js-playwright-driver");
  for (const warning of body?.data?.warnings ?? []) console.warn(`${name}: ${warning}`);
}
