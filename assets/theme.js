// The theme switch: System, Light, Dark. Kept in this browser only. Without scripts the page follows the system.
(function () {
  var root = document.documentElement, names = { '': 'System', light: 'Light', dark: 'Dark' }, order = ['', 'light', 'dark'];
  function kept() { try { var v = localStorage.getItem('theme'); return v === 'light' || v === 'dark' ? v : ''; } catch (e) { return ''; } }
  function set(v) { if (v) root.setAttribute('data-theme', v); else root.removeAttribute('data-theme'); }
  if (root.hasAttribute('data-fixed')) return;
  set(kept());
  document.addEventListener('DOMContentLoaded', function () {
    var b = document.querySelector('.sh-theme'), now = kept();
    if (b) {
      var say = function () { b.textContent = names[now]; b.setAttribute('aria-label', 'Colours: ' + names[now] + '. Change'); };
      b.hidden = false; say();
      b.addEventListener('click', function () {
        now = order[(order.indexOf(now) + 1) % 3]; set(now); say();
        try { if (now) localStorage.setItem('theme', now); else localStorage.removeItem('theme'); } catch (e) { }
      });
    }
    var menus = document.querySelectorAll('.sh details');
    document.addEventListener('click', function (e) { menus.forEach(function (d) { if (!d.contains(e.target)) d.open = false; }); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') menus.forEach(function (d) { if (d.open) { d.open = false; d.querySelector('summary').focus(); } }); });
  });
})();
