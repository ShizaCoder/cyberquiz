(function () {
  'use strict';

  var EXAM_SIZE = 30;
  var LS_BEST = 'cyberquiz:best:v1';
  var LS_THEME = 'cyberquiz:theme';
  var LETTERS = ['A', 'B', 'C', 'D', 'E', 'F'];

  var app = document.getElementById('app');
  var manifest = null;
  var available = {}; // number -> {module, title, questions}
  var session = null;

  /* ---------- утилиты ---------- */

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === 'class') node.className = attrs[k];
        else if (k === 'text') node.textContent = attrs[k];
        else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), attrs[k]);
        else node.setAttribute(k, attrs[k]);
      });
    }
    (children || []).forEach(function (c) {
      if (c == null) return;
      node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
    });
    return node;
  }

  function clear() {
    while (app.firstChild) app.removeChild(app.firstChild);
    window.scrollTo(0, 0);
  }

  // Fisher–Yates
  function shuffle(arr) {
    var a = arr.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1));
      var t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  }

  function plural(n, one, few, many) {
    var m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
    return many;
  }

  function questionWord(n) { return n + ' ' + plural(n, 'вопрос', 'вопроса', 'вопросов'); }

  /* ---------- localStorage ---------- */

  function loadBest() {
    try { return JSON.parse(localStorage.getItem(LS_BEST)) || {}; } catch (e) { return {}; }
  }

  function saveBest(key, correct, total) {
    var all = loadBest();
    var pct = Math.round((correct / total) * 100);
    var prev = all[key];
    var isRecord = !prev || pct > prev.pct;
    if (isRecord) {
      all[key] = { correct: correct, total: total, pct: pct, date: new Date().toISOString() };
      try { localStorage.setItem(LS_BEST, JSON.stringify(all)); } catch (e) { /* приватный режим */ }
    }
    return isRecord;
  }

  /* ---------- тема ---------- */

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    var btn = document.getElementById('theme-toggle');
    if (btn) btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  }

  function initTheme() {
    var saved = null;
    try { saved = localStorage.getItem(LS_THEME); } catch (e) { /* ignore */ }
    applyTheme(saved === 'light' ? 'light' : 'dark'); // тёмная по умолчанию
    document.getElementById('theme-toggle').addEventListener('click', function () {
      var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      try { localStorage.setItem(LS_THEME, next); } catch (e) { /* ignore */ }
    });
  }

  /* ---------- загрузка данных ---------- */

  function fetchJson(path) {
    return fetch(path, { cache: 'no-cache' }).then(function (r) {
      if (!r.ok) throw new Error(path + ': ' + r.status);
      return r.json();
    });
  }

  function isValidModule(data) {
    return data && Array.isArray(data.questions) && data.questions.length > 0 &&
      data.questions.every(function (q) {
        return q && typeof q.question === 'string' && Array.isArray(q.options) &&
          q.options.length >= 2 && Number.isInteger(q.correct) &&
          q.correct >= 0 && q.correct < q.options.length;
      });
  }

  function loadAll() {
    return fetchJson('data/manifest.json').then(function (m) {
      manifest = m;
      return Promise.all(m.modules.map(function (mod) {
        return fetchJson(mod.file).then(function (data) {
          if (isValidModule(data)) available[mod.number] = data;
        }).catch(function () { /* файла ещё нет — «В разработке» */ });
      }));
    });
  }

  /* ---------- главный экран ---------- */

  function renderHome() {
    session = null;
    clear();
    var best = loadBest();

    var pool = totalAvailableQuestions();
    var examBest = best.exam;

    var examBtn = el('button', {
      class: 'btn', type: 'button', text: 'Начать экзамен',
      onclick: function () { startExam(); }
    });
    if (pool === 0) examBtn.disabled = true;

    var examInfo = el('div', null, [
      el('h2', { text: '🎓 Режим «Экзамен»' }),
      el('div', { class: 'muted', text: 'Случайные ' + Math.min(EXAM_SIZE, pool) + ' вопросов из всех доступных модулей (в базе: ' + pool + ')' }),
      examBest ? el('div', { class: 'muted', text: 'Лучший результат: ' + examBest.correct + '/' + examBest.total + ' (' + examBest.pct + '%)' }) : null
    ]);

    app.appendChild(el('h1', { text: 'Подготовка к экзамену' }));
    app.appendChild(el('p', { class: 'muted', text: 'Выберите модуль или пройдите смешанный экзамен.' }));
    app.appendChild(el('div', { class: 'card exam-card' }, [examInfo, examBtn]));

    app.appendChild(el('h2', { text: 'Модули' }));
    var list = el('ul', { class: 'module-list' });

    manifest.modules.forEach(function (mod) {
      var data = available[mod.number];
      var b = best[mod.id];

      var meta = data ? questionWord(data.questions.length) : 'Вопросы ещё не добавлены';
      var badge;
      if (!data) badge = el('span', { class: 'badge', text: 'В разработке' });
      else if (b) badge = el('span', { class: 'badge best', text: '★ ' + b.pct + '%' });
      else badge = el('span', { class: 'badge', text: 'Не пройден' });

      var btn = el('button', {
        class: 'module-item', type: 'button',
        onclick: function () { startModule(mod.number); }
      }, [
        el('span', { class: 'module-num', text: String(mod.number) }),
        el('span', { class: 'module-info' }, [
          el('span', { class: 'module-title', text: mod.title }),
          el('span', { class: 'module-meta', text: meta })
        ]),
        badge
      ]);
      if (!data) btn.disabled = true;
      list.appendChild(el('li', null, [btn]));
    });
    app.appendChild(list);
  }

  function totalAvailableQuestions() {
    return Object.keys(available).reduce(function (s, k) { return s + available[k].questions.length; }, 0);
  }

  /* ---------- подготовка сессии ---------- */

  function prepare(q) {
    var opts = q.options.map(function (text, i) { return { text: text, correct: i === q.correct }; });
    return {
      id: q.id,
      question: q.question,
      options: shuffle(opts),
      explanation: q.explanation || '',
      src: q
    };
  }

  function startSession(opts) {
    session = {
      key: opts.key,        // ключ для лучшего результата (null — не сохраняем)
      title: opts.title,
      questions: shuffle(opts.source).map(prepare),
      index: 0,
      correct: 0,
      answers: [],          // {q, chosen}
      locked: false,
      onRetry: opts.onRetry || null
    };
    renderQuestion();
  }

  function startModule(num) {
    var data = available[num];
    if (!data) return;
    var meta = manifest.modules.filter(function (m) { return m.number === num; })[0];
    startSession({
      key: meta.id,
      title: 'Модуль ' + num + ': ' + meta.title,
      source: data.questions
    });
  }

  function startExam() {
    var all = [];
    Object.keys(available).forEach(function (k) { all = all.concat(available[k].questions); });
    if (!all.length) return;
    startSession({
      key: 'exam',
      title: 'Экзамен',
      source: shuffle(all).slice(0, EXAM_SIZE)
    });
  }

  /* ---------- экран вопроса ---------- */

  function renderQuestion() {
    clear();
    var s = session;
    var q = s.questions[s.index];
    s.locked = false;

    var total = s.questions.length;
    var bar = el('div');
    bar.style.width = (s.index / total * 100) + '%';

    app.appendChild(el('div', { class: 'quiz-head' }, [
      el('span', { text: 'Вопрос ' + (s.index + 1) + ' из ' + total }),
      el('span', { text: '✔ ' + s.correct })
    ]));
    app.appendChild(el('div', { class: 'progress', role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': String(total), 'aria-valuenow': String(s.index) }, [bar]));
    app.appendChild(el('p', { class: 'muted', text: s.title }));
    app.appendChild(el('h1', { class: 'question', text: q.question }));

    var optsBox = el('div', { class: 'options' });
    var buttons = q.options.map(function (o, i) {
      var b = el('button', {
        class: 'option', type: 'button',
        onclick: function () { choose(i, buttons, optsBox); }
      }, [
        el('span', { class: 'letter', text: LETTERS[i] || String(i + 1) }),
        el('span', { class: 'text', text: o.text })
      ]);
      return b;
    });
    buttons.forEach(function (b) { optsBox.appendChild(b); });
    app.appendChild(optsBox);
  }

  function choose(i, buttons, optsBox) {
    var s = session;
    if (s.locked) return;
    s.locked = true;

    var q = s.questions[s.index];
    var ok = q.options[i].correct;
    if (ok) s.correct++;
    s.answers.push({ q: q, chosen: i, ok: ok });

    buttons.forEach(function (b, idx) {
      b.disabled = true;
      if (q.options[idx].correct) b.classList.add('correct');
      else if (idx === i) b.classList.add('wrong');
    });

    var box = el('div', { class: 'explanation ' + (ok ? 'ok' : 'bad') }, [
      el('strong', { text: ok ? '✅ Верно!' : '❌ Неверно' }),
      el('span', { text: q.explanation || '' })
    ]);
    app.appendChild(box);

    var last = s.index === s.questions.length - 1;
    var next = el('button', {
      class: 'btn', type: 'button', text: last ? 'Показать результаты' : 'Далее →',
      onclick: function () {
        s.index++;
        if (s.index >= s.questions.length) renderResults();
        else renderQuestion();
      }
    });
    app.appendChild(el('div', { class: 'actions' }, [next]));
    next.focus({ preventScroll: true });
    box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  /* ---------- итоги ---------- */

  function renderResults() {
    clear();
    var s = session;
    var total = s.questions.length;
    var pct = Math.round(s.correct / total * 100);
    var record = false;
    if (s.key) record = saveBest(s.key, s.correct, total);

    app.appendChild(el('h1', { text: 'Результаты' }));
    app.appendChild(el('p', { class: 'muted', text: s.title }));
    app.appendChild(el('div', { class: 'card' }, [
      el('div', { class: 'score-big ' + (pct >= 70 ? 'good' : 'bad'), text: s.correct + ' / ' + total + ' (' + pct + '%)' }),
      el('div', { class: 'muted', text: pct >= 70 ? 'Хороший результат!' : 'Стоит повторить материал.' }),
      record ? el('div', { text: '🏆 Новый лучший результат!' }) : null
    ]));

    var wrong = s.answers.filter(function (a) { return !a.ok; });

    var actions = el('div', { class: 'actions' });
    if (wrong.length) {
      actions.appendChild(el('button', {
        class: 'btn', type: 'button', text: 'Повторить только ошибки (' + wrong.length + ')',
        onclick: function () {
          startSession({
            key: null, // повтор ошибок не перезаписывает рекорд
            title: s.title + ' · работа над ошибками',
            source: wrong.map(function (a) { return a.q.src; })
          });
        }
      }));
    }
    actions.appendChild(el('button', {
      class: 'btn secondary', type: 'button', text: 'Пройти заново',
      onclick: function () {
        if (s.key === 'exam') startExam();
        else if (s.key) startModule(parseInt(s.key.slice(1), 10));
        else renderHome();
      }
    }));
    actions.appendChild(el('button', { class: 'btn secondary', type: 'button', text: 'На главный экран', onclick: renderHome }));
    app.appendChild(actions);

    if (wrong.length) {
      app.appendChild(el('h2', { text: 'Разбор ошибок' }));
      wrong.forEach(function (a) {
        var q = a.q;
        var right = q.options.filter(function (o) { return o.correct; })[0];
        app.appendChild(el('div', { class: 'card review-item' }, [
          el('p', { class: 'q', text: q.question }),
          el('p', { class: 'ans you', text: '✖ Ваш ответ: ' + q.options[a.chosen].text }),
          el('p', { class: 'ans right', text: '✔ Правильный ответ: ' + right.text }),
          q.explanation ? el('p', { class: 'why', text: q.explanation }) : null
        ]));
      });
    } else {
      app.appendChild(el('p', { text: '🎉 Все ответы верные — ошибок для разбора нет.' }));
    }
  }

  /* ---------- старт ---------- */

  function showError(err) {
    clear();
    var onFile = location.protocol === 'file:';
    app.appendChild(el('h1', { text: 'Не удалось загрузить данные' }));
    app.appendChild(el('p', {
      class: 'muted',
      text: onFile
        ? 'Страница открыта через file://, браузер блокирует загрузку JSON. Запустите локальный сервер: python3 -m http.server — в папке quiz/ и откройте http://localhost:8000.'
        : String(err && err.message || err)
    }));
  }

  document.getElementById('brand-link').addEventListener('click', function (e) {
    e.preventDefault();
    if (manifest) renderHome();
  });

  initTheme();
  loadAll().then(renderHome).catch(showError);
})();
