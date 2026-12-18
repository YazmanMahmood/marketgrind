// Light, dark, or follow the device, for the server-rendered public pages
// (unsubscribe, the style guide). Loaded synchronously from <head> so the
// theme is settled before first paint; in its own file so the
// content-security policy can refuse inline scripts (app/main.py).
//
// Three states rather than two, because "follow the system" is the right
// default and a two-way toggle quietly takes it away: once you have pressed
// it, the page stops following your phone's night mode forever.
(function () {
  function read() {
    try {
      var stored = localStorage.getItem('mg-theme');
      return stored === 'light' || stored === 'dark' ? stored : 'system';
    } catch (e) {
      return 'system';
    }
  }

  function paint(choice) {
    if (choice === 'system') {
      document.documentElement.removeAttribute('data-theme');
    } else {
      document.documentElement.setAttribute('data-theme', choice);
    }
  }

  paint(read());

  document.addEventListener('DOMContentLoaded', function () {
    var button = document.getElementById('theme-toggle');
    if (!button) return;

    var icon = document.getElementById('theme-toggle-icon');
    var state = document.getElementById('theme-toggle-state');
    var order = ['system', 'light', 'dark'];
    var icons = { system: '◐', light: '☀', dark: '☾' };
    var labels = {
      system: 'Theme: follow device',
      light: 'Theme: light',
      dark: 'Theme: dark'
    };

    function apply(choice) {
      paint(choice);
      icon.textContent = icons[choice];
      state.textContent = labels[choice];
      button.title = labels[choice] + ' — press to change';
      try {
        if (choice === 'system') localStorage.removeItem('mg-theme');
        else localStorage.setItem('mg-theme', choice);
      } catch (e) {
        /* Private window or blocked storage: the choice applies to this page
           and is forgotten, which is better than failing. */
      }
    }

    apply(read());
    button.addEventListener('click', function () {
      apply(order[(order.indexOf(read()) + 1) % order.length]);
    });
  });
})();
