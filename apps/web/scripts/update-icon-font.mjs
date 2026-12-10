// Re-downloads src/app/fonts/material-symbols-outlined.woff2: Material
// Symbols Outlined cut down to the icons named in material-symbols.txt, at
// the one style the app uses (weight 200, grade 0, optical size 24, fill
// 0 to 1). The full font is 1.1 MB; this is about 16 KB.
//
// After adding an icon to the app: add its name to material-symbols.txt,
// then run `node scripts/update-icon-font.mjs` from apps/web.
import { readFileSync, writeFileSync } from "node:fs";

const dir = new URL("../src/app/fonts/", import.meta.url);
const names = [...new Set(readFileSync(new URL("material-symbols.txt", dir), "utf8").split(/\s+/).filter(Boolean))].sort();
// Google serves woff2 only to a browser it recognises.
const headers = { "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36" };
async function get(url) {
  const res = await fetch(url, { headers });
  if (!res.ok) throw new Error(`${res.status} from ${url.slice(0, 80)}`);
  return res;
}
const css = await (await get(
  "https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@24,200,0..1,0" +
    `&icon_names=${names.join(",")}&display=block`,
)).text();
const url = css.match(/url\((https:\/\/fonts\.gstatic\.com[^)]+)\)/)?.[1];
if (!url) throw new Error(`No font URL in Google's answer:\n${css.slice(0, 500)}`);
const font = Buffer.from(await (await get(url)).arrayBuffer());
if (font.subarray(0, 4).toString("latin1") !== "wOF2") throw new Error("Google's answer isn't a woff2 font");
writeFileSync(new URL("material-symbols-outlined.woff2", dir), font);
writeFileSync(new URL("material-symbols.txt", dir), names.join("\n") + "\n");
console.log(`${names.length} icons, ${(font.length / 1024).toFixed(1)} KB`);
