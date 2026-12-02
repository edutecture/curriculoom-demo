(function () {
  var FLASH_MS = 2500;

  function flash(btn) {
    var status = btn.parentElement.querySelector('.copy-status');
    if (!status) return;
    status.textContent = 'Copied to clipboard.';
    setTimeout(function () { status.textContent = ''; }, FLASH_MS);
  }

  function fallbackCopy(src, btn) {
    src.style.display = 'block';
    src.select();
    try { document.execCommand('copy'); flash(btn); } catch (e) {}
    src.style.display = '';
  }

  document.addEventListener('click', function (ev) {
    var target = ev.target;
    var btn = target && target.closest ? target.closest('[data-copy]') : null;
    if (!btn) return;
    var src = document.getElementById(btn.getAttribute('data-copy'));
    if (!src) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(src.value).then(
        function () { flash(btn); },
        function () { fallbackCopy(src, btn); });
    } else {
      fallbackCopy(src, btn);
    }
  });
})();
