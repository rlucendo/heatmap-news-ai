// Light or dark. The page follows the system until the reader chooses, and remembers it in
// this browser. It isn't a module: it runs before the page is drawn, so it never flashes.

(() => {
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => {
    try {
      return localStorage.getItem("theme");
    } catch {
      return null; // Storage can be blocked: the button still works until the page closes.
    }
  };
  if (["light", "dark"].includes(saved())) root.dataset.theme = saved();
  const isDark = () => (root.dataset.theme ? root.dataset.theme === "dark" : system.matches);

  document.addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("theme");
    if (!button) return; // The pages to read have no button, but keep the choice.
    const show = () => {
      button.setAttribute("aria-label", `Switch to the ${isDark() ? "light" : "dark"} theme`);
      button.querySelector(".sun").toggleAttribute("hidden", !isDark());
      button.querySelector(".moon").toggleAttribute("hidden", isDark());
    };
    button.addEventListener("click", () => {
      root.dataset.theme = isDark() ? "light" : "dark";
      try {
        localStorage.setItem("theme", root.dataset.theme);
      } catch {
        // See above.
      }
      show();
    });
    system.addEventListener("change", show);
    show();
  });
})();
