'use strict';
const guide = document.querySelector('dialog');
for (const button of document.querySelectorAll('[data-guide]')) {
  button.addEventListener('click', () => { guide.showModal(); guide.scrollTop = 0; });
}
document.querySelector('#close').addEventListener('click', () => guide.close());
guide.addEventListener('click', event => {
  const r = guide.getBoundingClientRect();
  if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) guide.close();
});
