(() => {
  const editor = document.getElementById('document-editor');
  const form = document.getElementById('document-form');
  let changed = false;
  let savedSelection = null;
  document.addEventListener('selectionchange', () => {
    const selection = window.getSelection();
    if (selection.rangeCount && editor.contains(selection.anchorNode) && editor.contains(selection.focusNode)) {
      savedSelection = selection.getRangeAt(0).cloneRange();
    }
  });
  document.querySelectorAll('[data-placeholder]').forEach(button => {
    button.addEventListener('mousedown', event => event.preventDefault());
    button.addEventListener('click', () => {
      editor.focus();
      const selection = window.getSelection();
      const range = savedSelection && editor.contains(savedSelection.commonAncestorContainer)
        ? savedSelection.cloneRange() : document.createRange();
      if (!savedSelection || !editor.contains(savedSelection.commonAncestorContainer)) {
        range.selectNodeContents(editor);
        range.collapse(false);
      }
      selection.removeAllRanges();
      selection.addRange(range);
      document.execCommand('insertText', false, button.dataset.placeholder);
      savedSelection = selection.rangeCount ? selection.getRangeAt(0).cloneRange() : null;
      changed = true;
    });
  });
  form.addEventListener('input', () => { changed = true; });
  editor.addEventListener('input', () => { changed = true; });
  document.querySelectorAll('[data-command]').forEach(button => {
    button.addEventListener('mousedown', event => event.preventDefault());
    button.addEventListener('click', () => {
      editor.focus();
      document.execCommand(button.dataset.command, false, button.dataset.value || null);
      changed = true;
    });
  });
  editor.addEventListener('paste', event => {
    event.preventDefault();
    document.execCommand('insertText', false, event.clipboardData.getData('text/plain'));
  });
  editor.addEventListener('drop', event => event.preventDefault());
  form.addEventListener('submit', () => {
    document.getElementById('document-content').value = editor.innerHTML;
    changed = false;
  });
  window.addEventListener('beforeunload', event => {
    if (changed) { event.preventDefault(); event.returnValue = ''; }
  });
})();
