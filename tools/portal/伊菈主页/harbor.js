// 切换时保留读者当前选页，离开分站再回来可以接着读。
(() => {
  const hours = document.querySelector('.hours');
  const pages = Array.from(document.querySelectorAll('.moment'));
  const buttons = Array.from(hours.children);
  function openMoment(index) {
    for (let i=0; i<pages.length; i++) {
      pages[i].hidden = i !== index;
      buttons[i].setAttribute('aria-pressed',String(i===index));
    }
  }
  buttons.forEach((button,index) => {
    button.addEventListener('click',()=>openMoment(index));
    button.addEventListener('keydown', event => {
      const n = buttons.length;
      const next = { ArrowRight:(index+1)%n, ArrowLeft:(index-1+n)%n, Home:0, End:n-1 }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      buttons[next].focus();
      openMoment(next);
    });
  });
  openMoment(0);
  hours.hidden = false;
})();
