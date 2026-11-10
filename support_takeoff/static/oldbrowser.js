/* Old-browser notice. Loaded first in every page's <head>. In a browser older than about
   Chrome 111 / Safari 16.4 / Firefox 113, it hides the app and shows how to update instead,
   because the app's scripts and styles would half-work there. color-mix() arrived in all three
   at about that point, so it stands in for the whole set.
   Plain ES5 and old CSS on purpose: it has to run in the browsers it is for. */
(function () {
  if (window.CSS && CSS.supports && CSS.supports("color", "color-mix(in srgb, red, red)")) return;

  var APP = "Support Take-off";
  var ua = navigator.userAgent;
  var ver = function (re) { var r = ua.match(re); return r ? r[1].replace("_", ".") : ""; };
  var tv = /Web0S|webOS|SmartTV|SMART-TV|Tizen|NetCast|BRAVIA|HbbTV|CrKey|GoogleTV|Android TV|AFT[A-Z]/i.test(ua);
  var ios = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  var android = /Android/.test(ua);

  // Edge and Chrome both say "Chrome/", so Edge is tested first.
  var name = "", have = "", need = "";
  if (ios) { name = "iOS"; have = ver(/OS (\d+_\d+)/); need = "16.4"; }
  else if (/Edg\//.test(ua)) { name = "Edge"; have = ver(/Edg\/(\d+)/); need = "111"; }
  else if (/Firefox\//.test(ua)) { name = "Firefox"; have = ver(/Firefox\/(\d+)/); need = "113"; }
  else if (/Chrome\//.test(ua)) { name = "Chrome"; have = ver(/Chrome\/(\d+)/); need = "111"; }
  else if (/Safari\//.test(ua)) { name = "Safari"; have = ver(/Version\/(\d+(?:\.\d+)?)/); need = "16.4"; }

  var heading = "How to update " + (name === "iOS" ? "your iPhone or iPad" : name || "your browser");
  var work = true;  // desktops: a managed work computer may block updates
  var lead = "Update it, then reload this page.";
  var steps;
  if (tv) {
    heading = "On a TV";
    work = false;
    lead = "A TV's browser updates only with the TV's own software, and older TVs stop getting new versions.";
    steps = [
      "Open " + APP + " on a computer or phone instead.",
      "To check for a TV update, open the TV's settings and look for Software update, usually under General or Support."
    ];
  } else if (ios) {
    work = false;
    steps = ["Open Settings.", "Go to General, then Software Update.", "Install the update. Safari updates with it."];
  } else if (android) {
    work = false;
    steps = ["Open the Play Store.", "Search for " + (name || "your browser") + ".", "Tap Update."];
  } else if (name === "Edge") {
    steps = ["Open the ⋯ menu at the top right.", "Go to Settings, then About Microsoft Edge.", "Edge updates itself. Select Restart."];
  } else if (name === "Firefox") {
    steps = ["Open the ☰ menu at the top right.", "Go to Help, then About Firefox.", "Firefox updates itself. Select Restart to update Firefox."];
  } else if (name === "Chrome") {
    steps = ["Open the ⋮ menu at the top right.", "Go to Help, then About Google Chrome.", "Chrome updates itself. Select Relaunch."];
  } else if (name === "Safari") {
    steps = ["Open the Apple menu, then System Settings.", "Go to General, then Software Update.", "Install the update. Safari updates with macOS."];
  } else {
    steps = ["Install the latest Chrome, Edge, Firefox or Safari.", "Open this page in it."];
  }

  var css =
    "body > :not(#ob) { display: none !important; }" +
    "html, body { margin: 0 !important; padding: 0 !important; background: #edf1f3 !important; }" +
    "#ob { display: block; box-sizing: border-box; min-height: 100vh; padding: 48px 20px; color: #16242d; font: 18px/1.5 \"Archivo\", \"Segoe UI\", system-ui, -apple-system, sans-serif; text-align: left; }" +
    "#ob * { box-sizing: border-box; }" +
    "#ob .ob-sheet { max-width: 640px; margin: 0 auto; padding: 40px 40px 36px; border: 1px solid #cfd8dd; border-top: 6px solid #00566f; border-radius: 6px; background: #fff; box-shadow: 0 18px 60px rgba(15, 25, 32, 0.12); }" +
    "#ob h1 { margin: 0 0 28px; font-size: 1.75em; line-height: 1.2; font-weight: 800; }" +
    "#ob h2 { margin: 28px 0 10px; font-size: 1.1em; font-weight: 700; }" +
    "#ob p, #ob ol { margin: 0 0 12px; }" +
    "#ob ol { padding-left: 1.4em; }" +
    "#ob li { margin: 0 0 6px; padding-left: 0.2em; }" +
    /* The dimension line, as on the client's drawings: what you have, an arrowed line, what is needed. */
    "#ob .ob-gap { display: table; width: 100%; margin: 0 0 24px; color: #cf141c; font-weight: 700; font-size: 0.95em; }" +
    "#ob .ob-gap > span { display: table-cell; vertical-align: middle; white-space: nowrap; }" +
    "#ob .ob-gap > .ob-line { width: 100%; padding: 0 12px; }" +
    "#ob .ob-line i { position: relative; display: block; height: 2px; background: #cf141c; }" +
    "#ob .ob-line i:before, #ob .ob-line i:after { content: \"\"; position: absolute; top: -5px; border: 6px solid transparent; border-width: 6px 10px; }" +
    "#ob .ob-line i:before { left: -2px; border-left-width: 0; border-right-color: #cf141c; }" +
    "#ob .ob-line i:after { right: -2px; border-right-width: 0; border-left-color: #cf141c; }" +
    "#ob .ob-note { color: #4b5c67; font-size: 0.9em; }" +
    "#ob button { margin-top: 20px; padding: 12px 22px; border: 0; border-radius: 6px; color: #fff; background: #00566f; font: inherit; font-weight: 700; cursor: pointer; }" +
    "#ob button:hover { background: #00445a; }" +
    "#ob button:focus { outline: 3px solid #0a84b8; outline-offset: 3px; }" +
    "@media (max-width: 560px) { #ob { padding: 16px 12px; font-size: 16px; } #ob .ob-sheet { padding: 28px 20px 24px; } #ob .ob-gap, #ob .ob-gap > span { display: block; } #ob .ob-gap > .ob-line { padding: 8px 0; } #ob .ob-gap > span:last-child { text-align: right; } }" +
    /* TVs and big screens are read from across the room. */
    "@media (min-width: 1600px) { #ob { padding-top: 10vh; font-size: 24px; } #ob .ob-sheet { max-width: 860px; } }";

  var style = document.createElement("style");
  style.appendChild(document.createTextNode(css));
  document.getElementsByTagName("head")[0].appendChild(style);

  var html = "<div class=\"ob-sheet\"><h1>" + APP + " needs a newer browser</h1>";
  if (have) html += "<div class=\"ob-gap\" aria-label=\"You have " + name + " " + have + ". It needs " + name + " " + need + " or newer.\"><span aria-hidden=\"true\">You have " + name + " " + have + "</span><span class=\"ob-line\" aria-hidden=\"true\"><i></i></span><span aria-hidden=\"true\">Needs " + name + " " + need + " or newer</span></div>";
  html += "<p>" + lead + "</p><h2>" + heading + "</h2>";
  html += tv ? "<p>" + steps.join("</p><p>") + "</p>" : "<ol><li>" + steps.join("</li><li>") + "</li></ol>";
  if (work) html += "<p class=\"ob-note\">On a work computer, your IT team may need to do this.</p>";
  html += "<button type=\"button\" onclick=\"location.reload()\">Reload this page</button></div>";

  var show = function () {
    if (document.getElementById("ob")) return;
    var main = document.createElement("main");
    main.id = "ob";
    main.innerHTML = html;
    document.body.insertBefore(main, document.body.firstChild);
  };
  if (document.body) show();
  else document.addEventListener("DOMContentLoaded", show);
})();
