// frame3.js: the header's drop-down menus close on a click elsewhere, or Escape. Without it they still open and close.
(function () {
  var dd = document.querySelectorAll('.f3-dd');
  document.addEventListener('click', function (e) { dd.forEach(function (d) { if (!d.contains(e.target)) d.open = false; }); });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') dd.forEach(function (d) { if (d.open) { d.open = false; d.querySelector('summary').focus(); } });
  });
  dd.forEach(function (d) { d.addEventListener('toggle', function () { if (d.open) dd.forEach(function (o) { if (o !== d) o.open = false; }); }); });
})();
