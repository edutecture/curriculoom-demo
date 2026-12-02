function pinLog() {
  var t = document.getElementById('job-log');
  if (t) t.scrollTop = t.scrollHeight;
}
document.addEventListener('htmx:afterSwap', pinLog);
document.addEventListener('DOMContentLoaded', pinLog);
