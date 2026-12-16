// Applies the saved theme before first paint to avoid a light flash; mirrors src/theme/theme.ts.
// A file, not an inline script, so the CSP can forbid inline scripts.
;(function () {
  var theme = localStorage.getItem('paperwise-theme')
  var dark =
    theme === 'dark' ||
    (theme !== 'light' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
})()
