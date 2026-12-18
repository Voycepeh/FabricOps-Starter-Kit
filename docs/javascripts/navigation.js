// Material uses checkbox labels for the drawer and its sliding panels.
// Keep native pointer behaviour and give keyboard users the same controls.
(() => {
  const menu = document.querySelector(".md-nav--primary");
  const trigger = document.querySelector('.md-header__button[for="__drawer"]');
  const drawer = trigger?.control;
  if (!menu || !drawer) return;

  const mobile = matchMedia("(max-width: 76.234375em)");
  const controls = [trigger, ...menu.querySelectorAll("label[for]")].filter(label => label.control);
  const original = controls.map(label => label.getAttribute("tabindex"));

  function currentPanel() {
    const titles = menu.querySelectorAll(".md-nav__title");
    return Array.from(titles).reverse().find(title => title.control?.checked);
  }

  function update() {
    menu.inert = mobile.matches && !drawer.checked;
    controls.forEach((label, i) => {
      if (!mobile.matches) {
        for (const attr of ["aria-label", "aria-expanded", "role"]) label.removeAttribute(attr);
        if (original[i] === null) label.removeAttribute("tabindex");
        else label.setAttribute("tabindex", original[i]);
        return;
      }

      label.tabIndex = 0;
      label.setAttribute("role", "button");
      if (label === trigger) label.setAttribute("aria-label", "Open navigation");
      if (label.matches(".md-nav__title")) {
        label.setAttribute("aria-label", label.control === drawer
          ? "Close navigation" : "Back from " + label.textContent.trim());
      } else {
        label.setAttribute("aria-expanded", String(label.control.checked));
      }
    });
  }

  update();
  mobile.addEventListener("change", update);
  document.addEventListener("change", event => {
    if (!mobile.matches || !controls.some(label => label.control === event.target)) return;
    update();
    const toggle = event.target;
    const destination = toggle.checked
      ? currentPanel()
      : controls.find(label => label.control === toggle);
    destination?.focus({ preventScroll: true });
  });

  document.addEventListener("keydown", event => {
    if (!mobile.matches || event.defaultPrevented) return;
    // The other sliding panels remain in the DOM, outside the viewport.
    if (event.key === "Tab" && drawer.checked) {
      const panel = currentPanel()?.closest("nav");
      if (!panel) return;
      const items = Array.from(panel.querySelectorAll("a[href], label[tabindex]"))
        .filter(item => item.closest("nav") === panel && item.getClientRects().length);
      const index = items.indexOf(event.target);
      if (index >= 0) {
        event.preventDefault();
        const step = event.shiftKey ? -1 : 1;
        items[(index + step + items.length) % items.length].focus();
      }
    } else if (event.key === "Escape" && drawer.checked) {
      event.preventDefault();
      drawer.click();
    } else if (controls.includes(event.target) && event.key === " ") {
      event.preventDefault();
      event.target.click();
    }
  });
})();
