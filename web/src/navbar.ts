export function initResponsiveNavbar(): void {
  const header = document.querySelector<HTMLElement>('.site-header');
  const inner = header?.querySelector<HTMLElement>('.header-inner');
  const menu = header?.querySelector<HTMLElement>('#site-menu');
  if (!header || !inner || !menu) return;

  let lastCollapsedWidth = 0;

  const syncLayout = (): void => {
    const wasOpen = (() => {
      try {
        return menu.matches(':popover-open');
      } catch {
        return false;
      }
    })();

    const currentlyWide = header.classList.contains('is-wide');
    const currentWidth = header.getBoundingClientRect().width;
    if (!currentlyWide && lastCollapsedWidth > 0 && currentWidth <= lastCollapsedWidth) {
      return;
    }

    header.classList.add('is-measuring');
    header.classList.add('is-wide');
    menu.removeAttribute('popover');

    const fitsInline = inner.scrollWidth <= inner.clientWidth + 1;

    if (fitsInline) {
      header.classList.add('is-wide');
      menu.removeAttribute('popover');
      lastCollapsedWidth = 0;
    } else {
      header.classList.remove('is-wide');
      menu.setAttribute('popover', 'auto');
      lastCollapsedWidth = currentWidth;
      if (wasOpen && typeof menu.showPopover === 'function') {
        try {
          menu.showPopover();
        } catch {
          // Ignore if already open or unsupported.
        }
      }
    }

    requestAnimationFrame(() => {
      header.classList.remove('is-measuring');
    });
  };

  const ro = new ResizeObserver(() => syncLayout());
  ro.observe(header);
  ro.observe(menu);
  syncLayout();
}
