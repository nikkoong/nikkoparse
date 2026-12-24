// Runs before the first paint, so a saved light or dark choice never flashes.
(() => {
  const KEY = 'nikkoparse-theme';
  const read = () => {
    try {
      return localStorage.getItem(KEY) || 'auto';
    } catch {
      return 'auto';
    }
  };
  const apply = (theme) => {
    if (theme === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
  };
  apply(read());
  window.nikkoTheme = {
    get: read,
    set(theme) {
      apply(theme);
      try {
        localStorage.setItem(KEY, theme);
      } catch {
        // storage is blocked: the choice lasts until the page closes
      }
    },
  };
})();
