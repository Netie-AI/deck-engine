(function () {
  if (window.__deckStudioPane) return;
  window.__deckStudioPane = true;
  var STUDIO = "http://127.0.0.1:8795/?in=claw";

  var opener = document.createElement("button");
  opener.type = "button";
  opener.textContent = "Deck";
  opener.title = "Open Deck Studio in this window";
  opener.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:2147483646;font:600 14px/1 sans-serif;padding:10px 14px;border-radius:999px;border:0;background:#C15F3C;color:#fff;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.25)";

  var wrap = document.createElement("div");
  wrap.style.cssText = "display:none;position:fixed;inset:0;z-index:2147483647;background:#1F1C18";
  var bar = document.createElement("div");
  bar.style.cssText = "height:44px;display:flex;align-items:center;gap:8px;padding:0 12px;color:#fff;font:600 14px/1 sans-serif";
  var back = document.createElement("button");
  back.type = "button";
  back.textContent = "Claw";
  back.style.cssText = "font:inherit;padding:6px 10px;border-radius:8px;border:0;background:#fff;color:#1F1C18;cursor:pointer";
  var label = document.createElement("span");
  label.textContent = "Deck Studio";
  var retry = document.createElement("button");
  retry.type = "button";
  retry.textContent = "Retry";
  retry.style.cssText = back.style.cssText;
  bar.append(back, label, retry);

  var frame = document.createElement("iframe");
  frame.title = "Deck Studio";
  frame.style.cssText = "position:absolute;left:0;right:0;top:44px;bottom:0;width:100%;height:calc(100% - 44px);border:0;background:#fff";
  wrap.append(bar, frame);

  function show() {
    wrap.style.display = "block";
    opener.style.display = "none";
    if (!frame.src) {
      fetch("/api/deck-studio/ensure", { method: "POST" }).catch(function () {});
      frame.src = STUDIO;
    }
  }
  function hide() {
    wrap.style.display = "none";
    opener.style.display = "block";
  }
  opener.onclick = show;
  back.onclick = hide;
  retry.onclick = function () {
    fetch("/api/deck-studio/ensure", { method: "POST" }).catch(function () {});
    frame.src = STUDIO;
  };

  document.body.append(opener, wrap);
})();
