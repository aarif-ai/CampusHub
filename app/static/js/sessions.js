/* Session schedule editor: add and remove rows. The server validates
   everything (times, overlaps, event window); this only edits the form. */
(function () {
  'use strict';
  document.querySelectorAll('[data-session-editor]').forEach(function (editor) {
    var rows = editor.querySelector('[data-session-rows]');
    var template = editor.querySelector('[data-session-template]');
    var add = editor.querySelector('[data-session-add]');
    if (!rows || !template || !add) return;

    add.addEventListener('click', function () {
      var row = template.content.firstElementChild.cloneNode(true);
      var last = rows.querySelector('[data-session-row]:last-child input[name="session_end"]');
      if (last && last.value) {
        /* Start the new session where the previous one ended. */
        row.querySelector('input[name="session_start"]').value = last.value;
      }
      rows.appendChild(row);
      row.querySelector('input[name="session_title"]').focus();
    });

    rows.addEventListener('click', function (event) {
      var button = event.target.closest('[data-session-remove]');
      if (button) button.closest('[data-session-row]').remove();
    });
  });
})();
