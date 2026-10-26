(() => {
  const offer = document.getElementById('offer');
  if (!offer) return;
  const forms = [...offer.querySelectorAll('form.offer-editor, .offer-email form.email-form')];
  if (!forms.length) return;
  const signature = form => new URLSearchParams(new FormData(form)).toString();
  const initial = new Map(forms.map(form => [form, signature(form)]));
  const dirty = form => signature(form) !== initial.get(form);
  let submitting = false;

  for (const form of forms) {
    const notice = document.createElement('p');
    notice.className = 'offer-unsaved';
    notice.setAttribute('role', 'status');
    notice.textContent = 'Ungespeicherte Änderungen';
    notice.hidden = true;
    form.append(notice);
    const update = () => { notice.hidden = !dirty(form); };
    form.addEventListener('input', update);
    form.addEventListener('change', update);
  }

  // An edited email must be saved before the existing draft can be sent.
  const email = forms.find(form => form.classList.contains('email-form'));
  const sendForm = offer.querySelector('.send-form');
  if (email && sendForm) {
    const sendButton = sendForm.querySelector('button');
    const unavailable = sendButton.disabled;
    const notice = document.createElement('p');
    notice.className = 'offer-unsaved';
    notice.setAttribute('role', 'status');
    notice.textContent = 'Änderungen zuerst als E-Mail-Entwurf speichern.';
    notice.hidden = true;
    sendForm.append(notice);
    const update = () => {
      const changed = dirty(email);
      sendButton.disabled = unavailable || changed;
      notice.hidden = !changed;
    };
    email.addEventListener('input', update);
    email.addEventListener('change', update);
    sendForm.addEventListener('submit', event => {
      if (dirty(email)) event.preventDefault();
    });
  }

  offer.addEventListener('submit', event => {
    if (!event.defaultPrevented) submitting = true;
  });
  window.addEventListener('beforeunload', event => {
    if (!submitting && forms.some(dirty)) {
      event.preventDefault();
      event.returnValue = '';
    }
  });
})();
