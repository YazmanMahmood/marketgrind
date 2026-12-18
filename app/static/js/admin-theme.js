// The admin portal's theme. Applied before first paint, so this file is
// loaded synchronously from <head>; it is small enough that the cost is
// nothing. In its own file rather than inline so the content-security
// policy can refuse inline scripts altogether (app/main.py).
(function () {
  try {
    var stored = localStorage.getItem('mg-theme');
    var dark = stored ? stored === 'dark'
      : window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (dark) document.documentElement.classList.add('dark');
  } catch (e) { /* private window, blocked storage: light is fine */ }

  document.addEventListener('DOMContentLoaded', function () {
    var button = document.getElementById('theme-toggle');
    if (!button) return;
    button.addEventListener('click', function () {
      var dark = document.documentElement.classList.toggle('dark');
      try { localStorage.setItem('mg-theme', dark ? 'dark' : 'light'); } catch (e) {}
    });
  });
})();
