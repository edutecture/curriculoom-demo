(function () {
  var btn = document.getElementById('copy-md');
  if (!btn) return;
  btn.addEventListener('click', function () {
    var src = document.getElementById('md-source');
    var status = document.getElementById('copy-status');
    if (!src) return;
    var text = src.value;
    function done() { if (status) { status.textContent = 'Copied to clipboard.'; setTimeout(function(){ status.textContent=''; }, 2500); } }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () { fallback(); });
    } else { fallback(); }
    function fallback() {
      src.style.display = 'block'; src.select();
      try { document.execCommand('copy'); done(); } catch (e) {}
      src.style.display = 'none';
    }
  });
})();
