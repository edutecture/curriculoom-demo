(function () {
  function bind(el) {
    if (!el || el.dataset.autosubmitWired) return;
    el.dataset.autosubmitWired = '1';
    el.addEventListener('change', function () {
      if (el.form) el.form.submit();
    });
  }

  function hold(el) {
    if (!el || el.dataset.noEnterWired) return;
    el.dataset.noEnterWired = '1';
    el.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') e.preventDefault();
    });
  }

  function each(scope, selector, fn) {
    if (scope.matches && scope.matches(selector)) fn(scope);
    if (!scope.querySelectorAll) return;
    Array.prototype.forEach.call(scope.querySelectorAll(selector), fn);
  }

  function wire(root) {
    var scope = root || document;
    each(scope, '[data-autosubmit]', bind);
    each(scope, '[data-no-enter-submit]', hold);
  }

  document.addEventListener('DOMContentLoaded', function () { wire(document); });
  document.addEventListener('htmx:afterSwap', function (e) {
    wire(e.target || document);
  });
})();
