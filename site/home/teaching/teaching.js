(() => {
  let language;
  try {
    language = localStorage.getItem("gaworld-language");
  } catch {
    // The Chinese lesson remains available when storage is disabled.
  }
  if (language === "en") {
    document.documentElement.lang = "en";
    for (const element of document.querySelectorAll("[data-en]")) {
      element.textContent = element.dataset.en;
    }
    for (const element of document.querySelectorAll("[data-en-label]")) {
      element.setAttribute("aria-label", element.dataset.enLabel);
    }
  }
  const printButton = document.getElementById("print");
  printButton.hidden = false;
  printButton.addEventListener("click", () => window.print());
})();
