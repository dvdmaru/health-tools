for (const form of document.querySelectorAll('form[data-original-form]')) {
  const original = form.querySelector('input');
  const question = form.querySelector('textarea');
  const feedback = form.querySelector('[role=status]');
  form.hidden = false;
  form.addEventListener('submit', event => {
    event.preventDefault();
    for (const field of [original, question]) {
      if (!field.value.trim()) {
        field.focus();
        feedback.textContent = '請填寫項目原文與想問的問題。';
        return;
      }
    }
    try {
      const key = 'unlisted-item/' + crypto.randomUUID();
      sessionStorage.setItem(key, JSON.stringify({name: original.value, question: question.value}));
      location.assign('/worksheet/#' + key);
    } catch {
      feedback.textContent = '瀏覽器無法暫存這兩欄。原文與問題仍在這裡，可先複製留存。';
    }
  });
}
