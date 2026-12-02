(function () {
  var search = document.getElementById('field-search');
  var notes = document.getElementById('notes-toggle');
  var count = document.getElementById('field-count');
  if (!search) return;

  function apply() {
    var q = search.value.trim().toLowerCase();
    var shown = 0;
    document.querySelectorAll('.field-group').forEach(function (group) {
      var visible = 0;
      group.querySelectorAll('.field-row').forEach(function (row) {
        var hit = !q || row.textContent.toLowerCase().indexOf(q) !== -1;
        row.style.display = hit ? '' : 'none';
        if (hit) visible++;
      });
      group.style.display = visible ? '' : 'none';
      shown += visible;
    });
    count.textContent = q ? shown + ' matching detail' + (shown === 1 ? '' : 's') : '';
  }
  search.addEventListener('input', apply);
  if (notes) {
    notes.addEventListener('change', function () {
      document.body.classList.toggle('show-notes', notes.checked);
    });
  }
})();
