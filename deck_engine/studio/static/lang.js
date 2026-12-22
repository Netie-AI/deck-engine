/* The language of the studio, one rule for every page: the choice somebody made, else English in an English browser,
   else Chinese. Loaded before the page's own script. */
window.dsLang = () => {
  let v = null;
  try { v = localStorage.getItem("ds-lang"); } catch (e) { /* private window */ }
  return v === "zh" || v === "en" ? v : (navigator.language || "").toLowerCase().startsWith("en") ? "en" : "zh";
};
