(() => {
  const picker = document.querySelector('.ws-picker');
  const sampling = document.getElementById('glucose-sampling');
  const samplingChoice = picker.querySelector('input[value="glucose-sampling"]');
  const choices = [...picker.querySelectorAll('input[type=checkbox]:enabled')];
  const printButton = picker.querySelector('.ws-print');
  const selectAll = picker.querySelector('.ws-select-all');
  const clear = picker.querySelector('.ws-clear');
  const status = picker.querySelector('[role=status]');
  const blocks = document.querySelectorAll('.ws-block');

  const pair = document.getElementById('first-report-glucose-pair');
  const pairIds = pair.dataset.items.split(' ');
  let pairHandoff = false;

  // 只記動作本身，不送問題、原文、項目或勾選內容。每次開頁最多各一次。
  let questionRecorded = false;
  function recordQuestion() {
    if (questionRecorded) return;
    questionRecorded = true;
    window.gtag?.('event', 'question_to_worksheet');
  }
  window.addEventListener('beforeprint', () => {
    window.gtag?.('event', 'worksheet_print');
  }, {once: true});

  function update() {
    const selected = new Set(choices.filter(choice => choice.checked).map(choice => choice.value));
    const showPair = pairHandoff && pairIds.every(id => selected.has(id));
    pair.hidden = !showPair;
    for (const id of pairIds) {
      const question = document.getElementById(id)?.querySelector('.ws-question');
      if (question) question.hidden = showPair;
    }
    sampling.classList.toggle('ws-print-omit', !samplingChoice.checked);
    for (const block of blocks) {
      let count = 0;
      const references = new Set();
      for (const item of block.querySelectorAll('.ws-indicator')) {
        const include = selected.has(item.id);
        item.classList.toggle('ws-print-omit', !include);
        if (!include) continue;
        count++;
        for (const link of item.querySelectorAll('.ws-pop a, .ws-src a')) {
          references.add(link.hash.slice(1));
        }
      }
      block.classList.toggle('ws-print-omit', count === 0);
      for (const list of block.querySelectorAll('.ws-sources, .ws-population-refs')) {
        let used = false;
        for (const entry of list.querySelectorAll('li')) {
          const include = references.has(entry.id);
          entry.classList.toggle('ws-print-omit', !include);
          if (include) used = true;
        }
        list.classList.toggle('ws-print-omit', !used);
      }
    }
    status.textContent = selected.size ? '已勾選 ' + selected.size + ' 項' : '尚未勾選項目';
    printButton.disabled = clear.disabled = selected.size === 0;
    selectAll.disabled = selected.size === choices.length;
    document.querySelector('.ws-print-empty').hidden = selected.size !== 0;
  }

  function includeReportQuestion() {
    const match = /^#(first-report-[a-z0-9-]+)(?:\/([a-f0-9-]{36}))?$/.exec(location.hash);
    if (!match) return;
    const [, anchorId, token] = match;
    const anchor = document.getElementById(anchorId);
    if (!anchor?.matches('.guide-anchor')) return;
    pairHandoff = anchor === pair;
    const item = pairHandoff ? pair : anchor.closest('.ws-indicator');
    const itemIds = pairHandoff ? pairIds : [item.id];
    const choice = choices.find(input => input.value === itemIds[0]);
    if (!choice) return;
    for (const input of choices) input.checked = itemIds.includes(input.value);
    const box = item.querySelector('.ws-question');
    let editor = box.querySelector('textarea');
    if (editor && editor.dataset.handoff === location.hash) {
      update();
      return;
    }
    if (!editor) {
      editor = document.createElement('textarea');
      editor.className = 'ws-noprint';
      editor.setAttribute('aria-label', item.querySelector('h3').textContent + '回診問題');
      editor.rows = 3;
      editor.maxLength = 500;
      const paper = document.createElement('div');
      paper.className = 'ws-carried-question';
      editor.addEventListener('input', () => { paper.textContent = editor.value; });
      const pickerLink = document.createElement('a');
      pickerLink.href = '#worksheet-choices';
      pickerLink.className = 'ws-noprint';
      pickerLink.textContent = '查看勾選項目與列印';
      pickerLink.addEventListener('click', event => {
        event.preventDefault();
        picker.scrollIntoView();
        choice.focus({preventScroll:true});
      });
      box.append(editor, paper, pickerLink);
    }
    let text = anchor.dataset.question;
    if (token) {
      text = '';
      try {
        text = sessionStorage.getItem(anchorId + '/' + token) || '';
      } catch { /* 工作表仍可直接填寫。 */ }
    }
    editor.dataset.handoff = location.hash;
    editor.value = text;
    editor.placeholder = '在這裡填寫回診問題';
    box.querySelector('.ws-carried-question').textContent = text;
    if (text.trim()) recordQuestion();
    update();
    item.scrollIntoView();
    const heading = item.querySelector('h3');
    heading.tabIndex = -1;
    heading.focus({preventScroll:true});
  }

  function includeLinkedQuestion() {
    if (location.hash !== '#' + sampling.id || !samplingChoice.disabled) return;
    pairHandoff = false;
    samplingChoice.disabled = false;
    samplingChoice.checked = true;
    samplingChoice.parentElement.hidden = false;
    sampling.classList.add('ws-added');
    choices.push(samplingChoice);
    update();
  }

  const originalSheet = document.querySelector('.ws-original');
  function showOriginalSheet() {
    const hash = location.hash.slice(1);
    const advice = hash.startsWith('followup-advice/');
    const active = advice || hash.startsWith('unlisted-item/');
    document.querySelector('main').classList.toggle('ws-original-only', active);
    originalSheet.hidden = !active;
    if (!active) return;
    pairHandoff = false;
    originalSheet.classList.toggle('ws-advice', advice);
    originalSheet.querySelector('.original-content h2').textContent = advice ? '院所建議原文' : '報告上的項目原文';
    // 原文直接印在獨立提問格，不送入已收錄指標的搜尋或配對。
    for (const choice of choices) choice.checked = false;
    update();
    let draft;
    try {
      draft = JSON.parse(sessionStorage.getItem(hash));
    } catch { /* 分頁可能無法使用暫存。 */ }
    const ready = typeof draft?.name === 'string' && draft.name.trim() &&
                  typeof draft.question === 'string' && draft.question.trim();
    originalSheet.querySelector('.original-content').hidden = !ready;
    originalSheet.querySelector('.original-missing').hidden = !!ready;
    originalSheet.querySelector('.original-name').textContent = ready ? draft.name : '';
    originalSheet.querySelector('.original-question').textContent = ready ? draft.question : '';
    if (ready) recordQuestion();
    originalSheet.querySelector('h1').focus();
  }
  originalSheet.querySelector('button').addEventListener('click', () => window.print());
  window.addEventListener('hashchange', showOriginalSheet);
  window.addEventListener('hashchange', includeReportQuestion);
  includeLinkedQuestion();
  window.addEventListener('hashchange', includeLinkedQuestion);
  picker.addEventListener('change', update);
  for (const button of [selectAll, clear]) {
    button.addEventListener('click', () => {
      for (const choice of choices) choice.checked = button === selectAll;
      update();
    });
  }
  printButton.addEventListener('click', () => window.print());
  window.addEventListener('beforeprint', update);
  window.addEventListener('pageshow', update);
  update();
  document.querySelector('main').classList.add('ws-selective');
  picker.hidden = false;
  includeReportQuestion();
  showOriginalSheet();
})();
