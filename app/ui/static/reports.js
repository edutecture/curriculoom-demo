function syncKind() {
  var kind = document.getElementById('report-kind');
  var bWrap = document.getElementById('report-b');
  if (!kind || !bWrap) return;
  var b = bWrap.querySelector('select');
  var isDiff = kind.value === 'diff';
  bWrap.style.display = isDiff ? '' : 'none';
  if (b) {
    b.disabled = !isDiff;
    if (isDiff) b.setAttribute('required', 'required');
    else b.removeAttribute('required');
  }
}
document.addEventListener('DOMContentLoaded', function () {
  var kind = document.getElementById('report-kind');
  if (kind) kind.addEventListener('change', syncKind);
  document.body.addEventListener('htmx:afterSwap', syncKind);
  syncKind();
});
