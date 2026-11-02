/* Certificate design form: show the fields that fit each signature type and
   the custom-title box. The server validates everything again. */
(function () {
  'use strict';
  var title = document.querySelector('[data-toggle-custom]');
  var custom = document.querySelector('[data-custom-title]');
  if (title && custom) {
    var syncTitle = function () { custom.hidden = title.value !== 'custom'; };
    title.addEventListener('change', syncTitle);
    syncTitle();
  }

  document.querySelectorAll('[data-sig-slot]').forEach(function (slot) {
    var kind = slot.querySelector('[data-sig-kind]');
    function sync() {
      slot.querySelectorAll('[data-show]').forEach(function (field) {
        var want = field.getAttribute('data-show');
        field.hidden = !kind.value || (want !== 'any' && want !== kind.value);
      });
    }
    kind.addEventListener('change', sync);
    sync();
  });

  /* Confirm destructive submit buttons (e.g. "Use default design"). */
  document.querySelectorAll('[data-confirm-click]').forEach(function (button) {
    button.addEventListener('click', function (event) {
      if (!window.confirm(button.getAttribute('data-confirm-click'))) event.preventDefault();
    });
  });
})();
