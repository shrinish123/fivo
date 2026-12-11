import { DEFAULT_LOOK, LOOK_IDS, LOOK_STORAGE_KEY } from "@/lib/looks";

/* Inlined as a blocking <script> in app/layout.tsx. It picks the light or
 * dark class on <html> BEFORE React mounts, to avoid a dark→light flash on
 * first paint (and vice versa), and the saved theme (data-look) the same
 * way. A saved value that is no longer a theme falls back to the default.
 * Kept tiny on purpose.
 *
 * It also drops the comment (and the line breaks around it) that Netlify's
 * edge injects into <head> on the production domain: React can't hydrate
 * past that stray node, throws #418 and re-renders every page on the
 * client. Deploy permalinks don't get the comment, so only prod showed it. */
export const themeBootstrap = `
(function(){try{
  var n=document.head.firstChild,next;
  while(n){next=n.nextSibling;
    if(n.nodeType===8||(n.nodeType===3&&!n.nodeValue.trim()))n.parentNode.removeChild(n);
    n=next;}
}catch(e){}})();
(function(){try{
  var k="fivo:theme";
  var pick=localStorage.getItem(k)||"dark";
  var resolved=pick;
  if(pick==="system"){
    resolved=window.matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
  }
  var r=document.documentElement;
  r.classList.remove("dark","light");
  r.classList.add(resolved);
  var looks=${JSON.stringify(LOOK_IDS)};
  var look=localStorage.getItem(${JSON.stringify(LOOK_STORAGE_KEY)});
  if(looks.indexOf(look)<0)look=${JSON.stringify(DEFAULT_LOOK)};
  if(look==="classic")r.removeAttribute("data-look");else r.setAttribute("data-look",look);
}catch(e){}})();
`;
