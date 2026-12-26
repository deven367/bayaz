const statusLine = document.querySelector('.status');

for (const group of document.querySelectorAll('.switch')) {
  const buttons = group.querySelectorAll('button');
  function select(active) {
    for (const button of buttons) {
      button.setAttribute('aria-pressed', String(button === active));
      document.getElementById(button.getAttribute('aria-controls')).hidden = button !== active;
    }
    statusLine.textContent = '';
  }
  for (const button of buttons) button.addEventListener('click', () => select(button));
  select(buttons[0]);
  group.hidden = false;
}

for (const button of document.querySelectorAll('.copy')) {
  const code = button.previousElementSibling;
  const label = button.textContent;
  let timer;
  button.hidden = false;
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      statusLine.textContent = 'Copied to clipboard.';
      button.textContent = 'Copied ✓';
      clearTimeout(timer);
      timer = setTimeout(() => {
        button.textContent = label;
        statusLine.textContent = '';
      }, 2500);
    } catch {
      window.getSelection().selectAllChildren(code);
      statusLine.textContent = 'Text selected. Use your device’s Copy command.';
    }
  });
}
