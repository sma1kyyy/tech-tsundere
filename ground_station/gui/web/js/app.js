import { Scene } from './scene.js';

/* ============================================================
   Цундере · слой интерфейса «Пионер Мини 2».
   Один экран: квадрокоптер садится, после посадки доступен
   единственный переключатель двигателей. Телеметрия, карта и
   реальный борт — будущие модули, они подключаются через Device.
   ============================================================ */

const $ = (s) => document.querySelector(s);
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/* ------------------------------------------------------------
   Device — единственная точка управления устройством.
   mode: 'sim' — визуальная симуляция (текущий этап).

   ТОЧКА ПОДКЛЮЧЕНИЯ реального адаптера: заменить тело setPower()
   на запрос к боту (например, POST /api/drone/led) и получать
   фактическое состояние из телеметрии. Сигнатуры setPower(on)
   и onChange(fn) при этом не меняются — слой интерфейса
   переписывать не придётся.
   ------------------------------------------------------------ */
const Device = {
  mode: 'sim',
  power: false,          // целевое состояние (desired), а не «текущее»
  listeners: [],
  setPower(on) {
    const next = !!on;
    // Повторный вызов с тем же значением ничего не делает:
    // сцена сама сглаживает обороты, гонок и таймеров здесь нет.
    if (next === this.power) return this.power;
    this.power = next;
    Scene.setPower(next);
    for (const fn of this.listeners) fn(next);
    return next;
  },
  onChange(fn) { this.listeners.push(fn); }
};

const powerBtn = $('#power');
const powerText = $('#powerText');
const tip = $('#tip');
const hint = $('#hint');
const live = $('#live');
const canvas = $('#scene');

let landed = false; // управление доступно только после посадки

/* ------------------------------------------------------------
   Подсказка. Показывается при наведении, при фокусе с клавиатуры
   и по тапу; на тач-устройствах сама исчезает через несколько
   секунд. Причины показа храним по отдельности, чтобы наведение
   и фокус не гасили друг друга.
   ------------------------------------------------------------ */
const coarse = window.matchMedia('(hover: none), (pointer: coarse)');
const TIP_LIFE = 3200;    // авто-скрытие после тапа, мс
const FOCUS_LIFE = 6000;  // страховка от «залипания» при фокусе, мс
const reasons = new Set();
let tipTimer = 0;
let focusTimer = 0;
let lastTap = 0;

function tipCopy() {
  return Device.power
    ? 'Выключить двигатели — винты плавно замедлятся.'
    : 'Включить двигатели — винты раскрутятся, дрон останется на площадке.';
}

function applyTip() {
  tip.classList.toggle('on', reasons.size > 0);
  tip.textContent = tipCopy();
}

function showTip(reason) {
  reasons.add(reason);
  applyTip();
}

function hideTip(reason) {
  reasons.delete(reason);
  applyTip();
}

function autoHideTip() {
  clearTimeout(tipTimer);
  tipTimer = setTimeout(() => {
    reasons.delete('tap');
    reasons.delete('focus');
    applyTip();
  }, TIP_LIFE);
}

// Страховка от «залипания» при клавиатурном фокусе.
function autoHideFocus() {
  clearTimeout(focusTimer);
  focusTimer = setTimeout(() => {
    reasons.delete('focus');
    applyTip();
  }, FOCUS_LIFE);
}

powerBtn.addEventListener('mouseenter', () => {
  // после тапа браузер эмулирует мышь — не даём подсказке «залипнуть»
  if (Date.now() - lastTap < 1500) return;
  showTip('hover');
});

powerBtn.addEventListener('mouseleave', () => hideTip('hover'));

powerBtn.addEventListener('focus', (e) => {
  // Подсказка по фокусу — только для клавиатуры: фокус от мыши или тапа
  // не должен оставлять подсказку висеть на экране.
  if (e.target.matches && !e.target.matches(':focus-visible')) return;
  showTip('focus');
  autoHideFocus();
});

powerBtn.addEventListener('blur', () => {
  clearTimeout(focusTimer);
  hideTip('focus');
});

powerBtn.addEventListener('pointerdown', (e) => {
  if (e.pointerType === 'touch' || coarse.matches) {
    lastTap = Date.now();
    showTip('tap');
    hideTip('focus');
    autoHideTip();
  }
});

/* ------------------------------------------------------------
   Переключатель. Состояние целевое: каждый клик меняет цель
   ровно один раз, поэтому серия быстрых нажатий не ломает
   анимацию и не оставляет элемент в промежуточном состоянии.
   ------------------------------------------------------------ */

function renderPower(on) {
  powerBtn.classList.toggle('on', on);
  powerBtn.setAttribute('aria-checked', on ? 'true' : 'false');
  powerText.textContent = on ? 'ON' : 'OFF';
  powerText.classList.toggle('on', on);
  applyTip(); // текст подсказки всегда описывает следующее действие
}

function announce(on) {
  live.textContent = on
    ? 'Двигатели включены, винты раскручиваются.'
    : 'Двигатели выключены, винты останавливаются.';
}

function togglePower() {
  if (!landed) return;
  Device.setPower(!Device.power);
}

powerBtn.addEventListener('click', togglePower);

window.addEventListener('keydown', (e) => {
  if (e.key !== ' ' && e.key !== 'Enter' && e.code !== 'Space') return;
  const target = e.target;
  // фокус на самой кнопке: сработает нативный click, перехватывать не нужно
  const isNode = typeof Node !== 'undefined' && target instanceof Node;
  if (target === powerBtn || (isNode && powerBtn.contains(target))) return;
  // не перехватываем клавиши у других интерактивных элементов
  if (isNode && target.closest && target.closest('a, button, input, select, textarea, [contenteditable]')) return;
  e.preventDefault(); // пробел не должен прокручивать страницу
  togglePower();
});

/* ---- подпись «Потяните, чтобы рассмотреть» ---- */

let hintDone = false;

function dropHint() {
  if (hintDone) return;
  hintDone = true;
  hint.classList.add('gone');
}

canvas.addEventListener('pointerdown', dropHint, { once: true });
canvas.addEventListener('pointermove', (e) => { if (e.buttons) dropHint(); });
setTimeout(dropHint, 10000);

/* ---- запуск ---- */

function fail(msg) {
  const loader = $('#loader');
  if (!loader) return;
  loader.innerHTML = '<span class="loader-note"></span>';
  loader.firstElementChild.textContent = msg;
}

function init() {
  let firstFrame = false;

  try {
    Scene.init(canvas);
    if (/(^|[?&])skip=1/.test(location.search)) Scene.skipLanding();
    else Scene.playLanding();
  } catch (err) {
    fail('Сцена не загрузилась');
    console.error(err);
    return;
  }

  // Отладочный доступ к сцене: открывается только по ?debug=1
  if (/(^|[?&])debug=1/.test(location.search)) window.__scene = Scene;

  Device.onChange((on) => { renderPower(on); announce(on); });
  renderPower(false);

  const loop = () => {
    const dt = Math.min(0.05, Scene.clock.getDelta());
    Scene.render(dt);
    if (!firstFrame) {
      firstFrame = true;
      maybeReady();
    }
    if (!landed && Scene.landingDone) {
      landed = true;
      document.body.classList.add('landed');
    }
    requestAnimationFrame(loop);
  };
  loop();

  // Загрузчик прячем, когда сцена уже отрисована и шрифты готовы:
  // так подписи не «мигают» после исчезновения полосы.
  const fontsReady = document.fonts && document.fonts.ready
    ? document.fonts.ready
    : Promise.resolve();

  Promise.race([fontsReady, delay(1500)]).then(() => {
    if (firstFrame) document.body.classList.add('ready');
    else maybeReady();
  });
}

function maybeReady() {
  if (document.body.classList.contains('ready')) return;
  document.body.classList.add('ready');
}

init();
