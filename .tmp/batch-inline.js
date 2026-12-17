(function () {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const S = {
    services: [],
    serviceId: '',
    book: null,
    identity: null,
    chapters: [],
    corporaChapters: [],
    voices: [],
    profiles: [],
    profileId: '',
    voiceId: '',
    totalChars: 0,
    selectedChapters: new Set(),
    chunkSentences: 0,
    jobId: '',
    job: null,
    poll: null,
    running: false,
    uploading: false,
    books: [],
    bookSource: 'upload',
    log: [],
    statsFetchedAt: 0
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[ch]));
  }
  function fmtInt(n) {
    return Number(n || 0).toLocaleString('zh-CN');
  }
  function fmtTime(sec) {
    if (sec == null || !Number.isFinite(Number(sec))) return '—';
    let n = Math.max(0, Math.round(Number(sec)));
    if (n < 60) return n + ' 秒';
    const h = Math.floor(n / 3600);
    const m = Math.floor((n % 3600) / 60);
    const s = n % 60;
    if (h > 0) return h + ' 小时 ' + m + ' 分';
    return m + ' 分 ' + s + ' 秒';
  }
  function selectedIndices() {
    return Array.from(S.selectedChapters).sort((a, b) => a - b);
  }
  function selectedChars() {
    return S.chapters.reduce((sum, row) => {
      return S.selectedChapters.has(Number(row.index)) ? sum + Number(row.chars || 0) : sum;
    }, 0);
  }
  async function api(path, options) {
    const res = await fetch(path, Object.assign({ cache: 'no-store' }, options || {}));
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch (e) { data = {}; }
    if (!res.ok) throw new Error(data.error || data.message || (res.status + ' ' + res.statusText));
    return data;
  }
  function addLog(text) {
    if (!text) return;
    const stamp = new Date().toLocaleTimeString('zh-CN', {hour12: false});
    S.log.push(stamp + '  ' + text);
    if (S.log.length > 80) S.log.shift();
    const box = $('#log');
    box.textContent = S.log.join('\n');
    box.scrollTop = box.scrollHeight;
  }

  function renderSynthStats(data) {
    const valueEl = $('#rtfValue');
    const detailEl = $('#rtfDetail');
    if (!valueEl || !detailEl) return;
    const samples = Number((data && data.samples) || 0);
    const rtf = data && data.rtf;
    if (!samples || rtf == null) {
      valueEl.textContent = '—';
      valueEl.className = '';
      const error = data && data.error ? String(data.error) : '';
      detailEl.textContent = error
        ? '读取实时率失败：' + error
        : '最近 5 条真实合成记录：暂无（缓存命中不计入）';
      return;
    }
    const ratio = Number(rtf);
    valueEl.textContent = ratio.toFixed(2) + '×';
    valueEl.className = ratio < 1 ? 'good' : 'warn';
    const synthSec = Number(data.synth_ms || 0) / 1000;
    const audioSec = Number(data.audio_ms || 0) / 1000;
    detailEl.textContent = '最近 ' + samples + ' 条（不足 5 条时取全部）：' +
      '总耗时 ' + synthSec.toFixed(1) + ' 秒 / 总播放时长 ' + audioSec.toFixed(1) + ' 秒';
  }

  async function loadSynthStats(force) {
    if (!S.serviceId) return;
    if (!force && Date.now() - S.statsFetchedAt < 4000) return;
    S.statsFetchedAt = Date.now();
    const serviceId = S.serviceId;
    try {
      const data = await api('/api/library/synth-stats?service_id=' +
        encodeURIComponent(serviceId) + '&limit=5');
      if (S.serviceId !== serviceId) return;
      renderSynthStats(data);
    } catch (err) {
      if (S.serviceId !== serviceId) return;
      renderSynthStats({samples: 0, rtf: null, error: err.message});
    }
  }

  function setBookStatus(text, cls) {
    ['uploadState', 'localState'].forEach(id => {
      const el = document.getElementById(id);
      if (!el) return;
      el.textContent = text || '';
      el.className = cls || 'muted';
    });
  }

  function resetBookContext() {
    S.selectedChapters = new Set();
    S.chapters = [];
    S.corporaChapters = [];
    S.identity = null;
    S.totalChars = 0;
    S.jobId = '';
    S.job = null;
    S.running = false;
    $('#bookInfo').hidden = true;
    $('#bookInfo').innerHTML = '';
    renderChapterList();
    renderJob({status: 'idle', voices: [], percent: 0}, true);
  }

  function renderLocalBooks() {
    const sel = $('#localBook');
    if (!sel) return;
    if (!S.books.length) {
      sel.innerHTML = '<option value="">书库还没有收录电子书</option>';
    } else {
      sel.innerHTML = S.books.map(book => {
        const identity = book.identity || {};
        const md5 = identity.book_md5
          ? ' · md5 ' + String(identity.book_md5).slice(0, 10)
          : '';
        const missing = book.book_exists === false ? '（文件不存在）' : '';
        return '<option value="' + esc(book.id) + '">' +
          esc((book.name || book.id) + missing + md5) + '</option>';
      }).join('');
      if (S.book && S.books.some(book => String(book.id) === String(S.book.id))) {
        sel.value = S.book.id;
      }
    }
    updateBookControls();
  }

  async function loadLocalBooks() {
    const state = $('#localState');
    if (state) {
      state.className = 'muted';
      state.textContent = '正在读取书库…';
    }
    try {
      const data = await api('/api/library/books');
      S.books = Array.isArray(data.books) ? data.books : [];
      renderLocalBooks();
      if (state) {
        state.className = 'muted';
        if (!S.books.length) {
          state.textContent = '书库还没有收录电子书';
        } else if (S.book && S.books.some(book => String(book.id) === String(S.book.id))) {
          state.textContent = '上次选择：《' + (S.book.name || S.book.id) + '》';
        } else {
          state.textContent = '共 ' + S.books.length + ' 本';
        }
      }
    } catch (err) {
      S.books = [];
      renderLocalBooks();
      if (state) {
        state.className = 'danger';
        state.textContent = '读取书库失败：' + err.message;
      }
    }
  }

  function setBookSource(mode) {
    if (S.running || S.uploading) {
      $$('input[name="bookSource"]').forEach(radio => {
        radio.checked = radio.value === S.bookSource;
      });
      return;
    }
    S.bookSource = mode === 'local' ? 'local' : 'upload';
    $$('input[name="bookSource"]').forEach(radio => {
      radio.checked = radio.value === S.bookSource;
    });
    $('#uploadPane').hidden = S.bookSource !== 'upload';
    $('#localPane').hidden = S.bookSource !== 'local';
    if (S.bookSource === 'local') loadLocalBooks();
  }

  async function useLocalBook() {
    if (S.running || S.uploading) {
      addLog('当前有任务进行中，请等待结束或停止后再切换电子书');
      return;
    }
    const id = $('#localBook').value;
    if (!id) {
      addLog('请选择一个已收录的本地电子书');
      return;
    }
    const book = S.books.find(item => String(item.id) === String(id)) ||
      {id: id, name: id};
    S.book = book;
    resetBookContext();
    $('#localState').className = 'muted';
    $('#localState').textContent = '正在读取章节…';
    addLog('已选择本地电子书：《' + (book.name || id) + '》');
    const ok = await loadBookInfo();
    if (ok) {
      $('#localState').className = 'success';
      $('#localState').textContent = '已选择本地电子书';
    }
    renderLocalBooks();
  }

  function updateBookControls() {
    const busy = S.running || S.uploading;
    $$('input[name="bookSource"]').forEach(radio => {
      radio.disabled = busy;
    });
    const file = $('#file');
    if (file) file.disabled = busy;
    const uploadBtn = $('#uploadBtn');
    if (uploadBtn) uploadBtn.disabled = busy;
    const localSel = $('#localBook');
    if (localSel) localSel.disabled = busy || !S.books.length;
    const localBtn = $('#localBookBtn');
    if (localBtn) localBtn.disabled = busy || !S.books.length;
    const refreshBtn = $('#refreshLocalBooks');
    if (refreshBtn) refreshBtn.disabled = busy;
  }

  function setOptionsUI() {
    const serviceSel = $('#service');
    serviceSel.innerHTML = S.services.length
      ? S.services.map(s => '<option value="' + esc(s.id) + '">' +
          esc(s.name || s.url) + ' — ' + esc(s.url) + '</option>').join('')
      : '<option value="">还没有配置朗读服务</option>';
    if (S.serviceId) serviceSel.value = S.serviceId;
    $('#serviceHint').textContent = S.services.length
      ? '合成时会自动把上传的书登记到该朗读服务，并在完成后下载到书库。'
      : '请先到「书库管理 → 朗读服务」添加朗读服务。';
    serviceSel.disabled = S.running || !S.services.length;

    const voiceSel = $('#voice');
    voiceSel.innerHTML = S.voices.length
      ? S.voices.map(v => '<option value="' + esc(v.voice_id) + '">' +
          esc(v.name || v.voice_id) + ' · ' + esc(v.voice_id) + '</option>').join('')
      : '<option value="">暂无可用音色</option>';
    if (S.voiceId && S.voices.some(v => v.voice_id === S.voiceId)) voiceSel.value = S.voiceId;
    else if (S.voices.length) S.voiceId = S.voices[0].voice_id;
    voiceSel.disabled = S.running || !S.voices.length;

    const profileSel = $('#profile');
    profileSel.innerHTML = S.profiles.length
      ? S.profiles.map(p => '<option value="' + esc(p.id) + '">' + esc(p.label || p.id) + '</option>').join('')
      : '<option value="">默认语料类型</option>';
    if (S.profileId && S.profiles.some(p => p.id === S.profileId)) profileSel.value = S.profileId;
    else if (S.profiles.length) S.profileId = S.profiles[0].id;
    profileSel.disabled = S.running || !S.profiles.length;

    $('#optionsHint').textContent = S.profiles.length
      ? '语料类型决定落盘格式（Opus / M4A / MP3 / FLAC / WAV）；合成完成后会按该类型下载到书库。'
      : '朗读服务没有返回语料类型，将使用服务端默认设置。';
    updateStartButton();
  }

  function updateStartButton() {
    const ready = !S.running && S.services.length && S.book && S.chapters.length &&
      S.selectedChapters.size > 0 && S.voiceId && S.serviceId;
    $('#startBtn').disabled = !ready;
    $('#stopBtn').disabled = !S.running || !S.jobId;
    updateBookControls();
  }

  function updateChapterSummary() {
    const total = S.chapters.length;
    const picked = S.selectedChapters.size;
    $('#chapterHint').textContent = total
      ? '已选 ' + picked + '/' + total + ' 章 · ' + fmtInt(selectedChars()) + ' 字'
      : '上传电子书后可选择要合成的章节';
    const all = $('#allChapters');
    all.checked = total > 0 && picked === total;
    all.indeterminate = picked > 0 && picked < total;
    all.disabled = S.running || !total;
    $$('#chapterList input[data-chapter]').forEach(cb => {
      cb.disabled = S.running;
    });
    $$('#chapterList button[data-pick-from]').forEach(btn => {
      btn.disabled = S.running;
    });
    updateStartButton();
  }

  function $$(sel) {
    return Array.from(document.querySelectorAll(sel));
  }

  function renderChapterList() {
    const box = $('#chapterList');
    if (!S.chapters.length) {
      box.innerHTML = '<div class="hint" style="padding:10px">上传电子书后列出章节</div>';
      S.selectedChapters = new Set();
      updateChapterSummary();
      renderChapterWarn();
      return;
    }
    const serverRows = new Map(
      (S.corporaChapters || []).map(item => [Number(item.index), item])
    );
    box.innerHTML = S.chapters.map(row => {
      const index = Number(row.index);
      const title = (row.title || '').trim();
      const label = '第 ' + (index + 1) + ' 章' + (title ? ' · ' + title : '');
      const checked = S.selectedChapters.has(index) ? ' checked' : '';
      const serverRow = serverRows.get(index) || {};
      const pct = (window.ChapterUtils && window.ChapterUtils.serverChapterPercent)
        ? window.ChapterUtils.serverChapterPercent(
            S.voiceId, serverRow, S.voiceId ? S.voiceId + '-s0100' : ''
          )
        : 0;
      const pctText = Number(pct || 0).toFixed(1).replace(/\.0$/, '');
      const localPct = (window.ChapterUtils && window.ChapterUtils.localChapterPercent)
        ? window.ChapterUtils.localChapterPercent(S.voiceId, serverRow, S.chunkSentences)
        : 0;
      const localText = Number(localPct || 0).toFixed(1).replace(/\.0$/, '');
      const serverBadge = '<span class="chap-server ' +
        (pct >= 100 ? 'done' : (pct > 0 ? 'partial' : '')) +
        '" title="按章节 md5 匹配到的服务器合成数据进度">服务器合成数据 ' + pctText + '%' +
        (pct >= 100 ? ' · 跳过合成' : '') + '</span>';
      const localBadge = '<span class="chap-local ' +
        (localPct >= 100 ? 'done' : (localPct > 0 ? 'partial' : '')) +
        '" title="按章节 md5 匹配到的本地已有数据（已下载/已落盘）">本地已有数据 ' + localText + '%' +
        (pct >= 100 && localPct < 100 ? ' · 待下载' : '') + '</span>';
      const md5Value = row.md5 || serverRow.md5 || '';
      return '<div class="chap">' +
        '<label class="chap-label">' +
          '<input type="checkbox" data-chapter="' + index + '"' + checked + '>' +
          '<span class="chap-title" title="' + esc(label) +
            (md5Value ? ' · md5 ' + esc(md5Value) : '') + '">' + esc(label) + '</span>' +
          '<span class="chap-chars">' + fmtInt(row.chars || 0) + ' 字</span>' +
          serverBadge +
          localBadge +
        '</label>' +
        '<button type="button" class="pick-from" data-pick-from="' + index + '">选择此章节及以后</button>' +
      '</div>';
    }).join('');
    updateChapterSummary();
    renderChapterWarn();
  }

  function renderChapterWarn() {
    const box = $('#chapterWarn');
    if (!box) return;
    if (!window.ChapterUtils || !window.ChapterUtils.findChapterIssues) {
      box.hidden = true;
      return;
    }
    const issues = window.ChapterUtils.findChapterIssues(S.chapters);
    if (!issues.length) {
      box.hidden = true;
      box.innerHTML = '';
      return;
    }
    box.hidden = false;
    box.innerHTML = '<strong>章节编号校验：</strong><ul>' +
      issues.map(item => '<li>' + esc(item.message) + '</li>').join('') +
      '</ul>';
  }

  async function refreshCorporaOnly() {
    if (!S.book || !S.serviceId) return;
    try {
      const data = await api('/api/library/books/' + encodeURIComponent(S.book.id) +
        '/readaloud/corpora?service_id=' + encodeURIComponent(S.serviceId));
      S.corporaChapters = Array.isArray(data.chapters) ? data.chapters : [];
      renderChapterList();
    } catch (e) {
      // 进度页已结束，百分比刷新失败不打断任务结果展示
    }
  }

  function allSelectedServerComplete() {
    if (!window.ChapterUtils || !window.ChapterUtils.serverChapterPercent) return false;
    if (!S.selectedChapters.size) return false;
    const rows = new Map(
      (S.corporaChapters || []).map(item => [Number(item.index), item])
    );
    const variant = S.voiceId ? S.voiceId + '-s0100' : '';
    return selectedIndices().every(index => {
      const row = rows.get(index) || {};
      return window.ChapterUtils.serverChapterPercent(S.voiceId, row, variant) >= 100;
    });
  }

  function selectedDownloadOnlyCount() {
    if (!window.ChapterUtils || !window.ChapterUtils.serverChapterPercent ||
        !window.ChapterUtils.localChapterPercent) return 0;
    const rows = new Map(
      (S.corporaChapters || []).map(item => [Number(item.index), item])
    );
    const variant = S.voiceId ? S.voiceId + '-s0100' : '';
    let count = 0;
    selectedIndices().forEach(index => {
      const row = rows.get(index) || {};
      const server = window.ChapterUtils.serverChapterPercent(S.voiceId, row, variant);
      const local = window.ChapterUtils.localChapterPercent(
        S.voiceId, row, S.chunkSentences
      );
      if (server >= 100 && local < 100) count += 1;
    });
    return count;
  }

  async function loadServices() {
    try {
      const data = await api('/api/library/state');
      S.services = Array.isArray(data.services) ? data.services : [];
      const chosen = S.services.find(s => s.is_default) || S.services[0];
      S.serviceId = chosen ? chosen.id : '';
      setOptionsUI();
      if (S.serviceId) {
        loadSynthStats(true);
        await loadServiceOptions();
      }
    } catch (err) {
      $('#serviceHint').textContent = '读取朗读服务失败：' + err.message;
    }
  }

  async function loadServiceOptions() {
    if (!S.serviceId) {
      S.voices = []; S.profiles = []; S.chunkSentences = 0; setOptionsUI(); return;
    }
    try {
      const data = await api('/api/library/services/' + encodeURIComponent(S.serviceId) + '/reader/options');
      S.chunkSentences = Number(data.chunk_sentences || 0);
      S.profiles = Array.isArray(data.profiles) ? data.profiles : [];
      if (data.settings && data.settings.profile) S.profileId = data.settings.profile;
      if (!S.profileId || !S.profiles.some(p => p.id === S.profileId)) {
        S.profileId = S.profiles.length ? S.profiles[0].id : '';
      }
      S.voices = (Array.isArray(data.voices) ? data.voices : []).filter(v => v && v.voice_id);
      if (!S.voiceId || !S.voices.some(v => v.voice_id === S.voiceId)) {
        S.voiceId = S.voices.length ? S.voices[0].voice_id : '';
      }
      if (data.error) $('#optionsHint').textContent = '读取朗读服务失败：' + data.error;
      setOptionsUI();
      if (S.book) await loadBookInfo();
    } catch (err) {
      S.voices = [];
      S.profiles = [];
      S.profileId = '';
      S.voiceId = '';
      S.chunkSentences = 0;
      setOptionsUI();
      $('#optionsHint').textContent = '读取朗读服务选项失败：' + err.message;
    }
  }

  async function loadBookInfo() {
    if (!S.book || !S.serviceId) return false;
    setBookStatus('正在读取章节…', 'muted');
    try {
      const data = await api('/api/library/books/' + encodeURIComponent(S.book.id) +
        '/readaloud/corpora?service_id=' + encodeURIComponent(S.serviceId));
      S.identity = data.identity || {};
      S.chapters = Array.isArray(S.identity.chapters) ? S.identity.chapters : [];
      S.corporaChapters = Array.isArray(data.chapters) ? data.chapters : [];
      S.totalChars = S.chapters.reduce((sum, row) => sum + Number(row.chars || 0), 0);
      if (!S.chapters.length) throw new Error((data.error || '这本书没有可识别的章节'));
      const indices = S.chapters.map(row => Number(row.index)).filter(Number.isFinite);
      if (S.selectedChapters.size) {
        S.selectedChapters = new Set(
          indices.filter(index => S.selectedChapters.has(index))
        );
      }
      if (!S.selectedChapters.size) {
        // 默认全选
        S.selectedChapters = new Set(indices);
      }
      // 语料库的音色列表是权威列表；优先补上它（通常 reader/options 已有）。
      if (Array.isArray(data.available_voices) && data.available_voices.length) {
        S.voices = data.available_voices.filter(v => v && v.voice_id && v.status !== 'draft');
        if (!S.voiceId || !S.voices.some(v => v.voice_id === S.voiceId)) {
          S.voiceId = S.voices[0].voice_id;
        }
      }
      $('#bookInfo').hidden = false;
      $('#bookInfo').innerHTML =
        '<strong>《' + esc(S.book.name || '') + '》</strong>' +
        '<span class="muted"> · ' + S.chapters.length + ' 章 · ' +
        fmtInt(S.totalChars) + ' 字</span>' +
        '<div class="hint">书库 ID：' + esc(S.book.id) + '；' +
          (S.identity.book_md5 ? '内容 MD5：' + esc(S.identity.book_md5) : '') + '</div>';
      setBookStatus('已登记', 'muted');
      setOptionsUI();
      renderChapterList();
      renderJob({status: 'idle', voices: [], percent: 0}, true);
      return true;
    } catch (err) {
      setBookStatus('读取章节失败', 'danger');
      addLog('读取章节失败：' + err.message);
      return false;
    }
  }

  async function resumeActiveJob() {
    if (S.running) return;
    let job = null;
    try {
      const data = await api('/api/library/sync/active');
      job = data.job;
    } catch (e) {
      return;
    }
    if (!job || job.status !== 'running' || !job.book_id) return;
    S.book = {id: job.book_id, name: job.book_name || job.book_id};
    if (job.service_id) S.serviceId = job.service_id;
    if (job.voice_id) S.voiceId = job.voice_id;
    if (job.profile) S.profileId = job.profile;
    S.jobId = job.id;
    S.running = true;
    updateChapterSummary();
    try {
      await loadServiceOptions();
    } catch (e) {
      // 选项加载失败不影响接上任务进度
    }
    S.jobId = job.id;
    S.running = true;
    renderJob(job);
    updateChapterSummary();
    addLog('已接上正在进行的合成任务：' + (job.message || job.id));
    loadSynthStats(true);
    schedulePoll();
  }

  async function uploadFile() {
    if (S.running || S.uploading) {
      if (S.running) addLog('合成进行中，请等待结束或停止后再上传');
      return;
    }
    const file = $('#file').files && $('#file').files[0];
    if (!file) { addLog('请选择一个 TXT 文件'); return; }
    if (!/\.(txt|text|md)$/i.test(file.name)) {
      addLog('只支持 .txt / .text / .md 文件');
      return;
    }
    S.uploading = true;
    updateBookControls();
    setBookStatus('上传中…', 'muted');
    try {
      const res = await fetch('/api/library/upload?filename=' + encodeURIComponent(file.name), {
        method: 'POST',
        headers: {'content-type': 'application/octet-stream'},
        body: file
      });
      const text = await res.text();
      let data = {};
      try { data = text ? JSON.parse(text) : {}; } catch (e) {}
      if (!res.ok) throw new Error(data.error || ('上传失败 ' + res.status));
      const matched = !!(data.reused || data.matched);
      S.book = data.book || (data.book_id ? {id: data.book_id, name: data.name} : null);
      if (!S.book || !S.book.id) throw new Error('上传响应没有返回书籍 ID');
      resetBookContext();
      if (matched) {
        addLog(data.message || ('上传的电子书与本地电子书《' + (S.book.name || '') +
          '》签名一致，按本地电子书处理'));
      } else {
        addLog('已上传并登记：《' + (S.book.name || file.name) + '》');
      }
      const ok = await loadBookInfo();
      if (matched && ok) {
        await loadLocalBooks();
        setBookStatus('已匹配本地电子书', 'success');
      } else if (ok) {
        await loadLocalBooks();
      }
    } catch (err) {
      setBookStatus('上传失败', 'danger');
      addLog('上传失败：' + err.message);
    } finally {
      S.uploading = false;
      renderLocalBooks();
      updateBookControls();
      updateStartButton();
    }
  }

  function displayChars(job) {
    const voice = (job && job.voices && job.voices[0]) || {};
    const synth = voice.synth || {};
    let done = Number(synth.done_chars || job.chars_done || 0);
    let total = Number(synth.total_chars || job.chars_total || 0);
    if (!total) total = selectedChars();
    if (!done && job.status === 'done' && total) done = total;
    const pct = total > 0 ? Math.max(0, Math.min(100, done / total * 100)) : Number(job.percent || 0);
    $('#percent').textContent = pct.toFixed(1) + '%';
    $('#bar').style.width = pct.toFixed(2) + '%';
    $('#charLine').textContent = '已合成 ' + fmtInt(done) + ' 字 / 共 ' + fmtInt(total) + ' 字';
    const chapterDone = Number(synth.done_chapters || 0);
    const chapterTotal = Number(synth.total_chapters || voice.total || 0);
    $('#chapterStat').textContent = chapterDone + '/' + chapterTotal;
    $('#chunkStat').textContent = Number(synth.done || 0) + '/' + Number(synth.total || 0);
    $('#downloadStat').textContent = fmtInt(job.downloaded_chunks || 0);
    return {done, total, pct};
  }

  function renderJob(job, idle) {
    S.job = job;
    if (idle) {
      $('#percent').textContent = '0%';
      $('#bar').style.width = '0%';
      $('#charLine').textContent = '已合成 0 字 / 共 ' + fmtInt(selectedChars()) + ' 字';
      $('#phaseLine').textContent = '等待开始';
      $('#chapterStat').textContent = '0/' + S.chapters.length;
      $('#chunkStat').textContent = '0/0';
      $('#downloadStat').textContent = '0';
      $('#estTotalTime').textContent = '—';
      $('#estRemainTime').textContent = '—';
      $('#elapsedTime').textContent = '—';
      $('#rateLine').textContent = '每千字耗时：开始后按任务估算';
      return;
    }
    const stats = displayChars(job);
    const voice = (job.voices && job.voices[0]) || {};
    const synth = voice.synth || {};
    const current = job.current || {};
    let phase = '';
    if (job.status === 'running') {
      if (current.phase === 'synth' || (voice.phase === 'synth' && !current.title)) {
        phase = '正在合成' + (synth.current_chapter ? ' · ' + synth.current_chapter : '') +
          (voice.voice_name ? ' · ' + voice.voice_name : '');
      } else if (current.phase === 'download' || voice.phase === 'download') {
        phase = '正在下载到书库' + (current.voice_name ? ' · ' + current.voice_name : '');
      } else {
        phase = job.message || '处理中…';
      }
    } else if (job.status === 'done') {
      phase = '已完成' + (job.message ? ' · ' + job.message : '');
    } else if (job.status === 'error') {
      phase = '失败：' + (job.message || '未知错误');
    } else if (job.status === 'cancelled') {
      phase = '已停止';
    } else if (job.status === 'interrupted') {
      phase = '任务被中断';
    } else {
      phase = job.message || '等待开始';
    }
    $('#phaseLine').textContent = phase;
    $('#phaseLine').className = 'status ' + (job.status === 'error' ? 'danger' :
      job.status === 'done' ? 'success' : 'muted');
    $('#startState').textContent = S.running ? '合成进行中…' : '';
    if (stats.total > 0 || job.total) {
      $('#chapterStat').textContent = Number(synth.done_chapters || 0) + '/' +
        Number(synth.total_chapters || voice.total || 0);
    }
    // 预估总时间 / 剩余时间 / 实际已执行时间
    const elapsed = Number(job.elapsed_sec || 0);
    const eta = job.eta_sec == null ? null : Number(job.eta_sec);
    const perChapter = Number(voice.synth_estimate_per_chapter_sec || 0);
    const selectedCount = S.selectedChapters.size || S.chapters.length;
    let totalEst = null;
    if (job.status === 'done') {
      totalEst = elapsed;
    } else if (eta != null && job.elapsed_sec != null) {
      totalEst = elapsed + eta;
    } else if (perChapter > 0) {
      totalEst = perChapter * Math.max(1, selectedCount);
    }
    let remain = eta;
    if (remain == null && totalEst != null) remain = Math.max(0, totalEst - elapsed);
    if (job.status === 'done') remain = 0;
    $('#estTotalTime').textContent = fmtTime(totalEst);
    $('#estRemainTime').textContent = fmtTime(remain);
    $('#elapsedTime').textContent = job.elapsed_sec == null ? '—' : fmtTime(elapsed);
    // 每千字耗时：预计（每章预计耗时 × 章数 / 字数）与实际（任务墙钟 / 已合成字数）
    const selectedCharCount = selectedChars();
    const doneChars = Number(synth.done_chars || 0);
    const rateFn = (window.ChapterUtils && window.ChapterUtils.perThousandSeconds)
      ? window.ChapterUtils.perThousandSeconds
      : null;
    const estTotalSec = perChapter > 0 ? perChapter * Math.max(1, selectedCount) : null;
    const estRate = rateFn && estTotalSec != null
      ? rateFn(estTotalSec, selectedCharCount)
      : null;
    const actualRate = rateFn && elapsed > 0 && doneChars > 0
      ? rateFn(elapsed, doneChars)
      : null;
    let rateText = '每千字耗时：';
    const parts = [];
    if (estRate != null) parts.push('预计约 ' + fmtTime(estRate));
    if (actualRate != null) parts.push('实际约 ' + fmtTime(actualRate) + '（含启动/下载）');
    rateText += parts.length ? parts.join(' · ') : '计算中…';
    $('#rateLine').textContent = rateText;
  }

  function schedulePoll() {
    if (S.poll) clearTimeout(S.poll);
    S.poll = setTimeout(pollJob, 1200);
  }

  async function pollJob() {
    S.poll = null;
    if (!S.jobId || !S.book) return;
    try {
      const data = await api('/api/library/books/' + encodeURIComponent(S.book.id) +
        '/readaloud/sync/status?job_id=' + encodeURIComponent(S.jobId));
      const job = data.job;
      if (!job) throw new Error('任务已不存在（服务可能重启过）');
      S.running = job.status === 'running';
      updateChapterSummary();
      renderJob(job);
      loadSynthStats();
      if (S.running) {
        schedulePoll();
      } else {
        updateChapterSummary();
        refreshCorporaOnly();
        $('#startState').textContent = job.status === 'done' ? '已完成' :
          (job.status === 'error' ? '失败' : '已结束');
        if (job.status === 'done') {
          addLog('完成：' + (job.message || '合成并下载完成'));
        } else if (job.status === 'error') {
          addLog('失败：' + (job.message || '未知错误'));
        }
      }
    } catch (err) {
      S.running = false;
      updateChapterSummary();
      $('#startState').textContent = '查询进度失败';
      addLog('查询进度失败：' + err.message);
    }
  }

  async function startJob() {
    if (!S.book || !S.voiceId || !S.serviceId) {
      addLog('请先上传电子书并选择音色 / 朗读服务');
      return;
    }
    if (!S.chapters.length) { addLog('这本书没有可合成的章节'); return; }
    const chapters = selectedIndices();
    if (!chapters.length) { addLog('请至少选择一章'); return; }
    S.running = true;
    S.jobId = '';
    S.log = [];
    $('#log').textContent = '';
    updateChapterSummary();
    if (allSelectedServerComplete()) {
      addLog('所选章节在服务器已有 100% 合成数据，将跳过 TTS 合成，只下载到书库');
    }
    const downloadOnly = selectedDownloadOnlyCount();
    if (downloadOnly) {
      addLog('其中 ' + downloadOnly + ' 章服务器已合成、本地未下载，将直接下载，不重新合成');
    }
    $('#startState').textContent = '正在创建任务…';
    $('#phaseLine').textContent = '正在登记并准备合成…';
    const payload = {
      service_id: S.serviceId,
      mode: 'missing',
      confirm_synth: true,
      speed: 1.0,
      profile: S.profileId || '',
      voices: [{voice_id: S.voiceId, chapters: chapters}]
    };
    try {
      let res = await fetch('/api/library/books/' + encodeURIComponent(S.book.id) +
        '/readaloud/voices/sync', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify(payload)
      });
      let text = await res.text();
      let data = {};
      try { data = text ? JSON.parse(text) : {}; } catch (e) {}
      if (!res.ok && res.status === 409 && data.confirm_required) {
        res = await fetch('/api/library/books/' + encodeURIComponent(S.book.id) +
          '/readaloud/voices/sync', {
          method: 'POST',
          headers: {'content-type': 'application/json'},
          body: JSON.stringify(payload)
        });
        text = await res.text();
        try { data = text ? JSON.parse(text) : {}; } catch (e) {}
      }
      if (!res.ok) throw new Error(data.error || data.message || ('创建任务失败 ' + res.status));
      const job = data.job;
      if (!job || !job.id) throw new Error('服务端没有返回任务 ID');
      S.jobId = job.id;
      S.running = job.status === 'running';
      updateChapterSummary();
      addLog('开始合成：' + chapters.length + ' 章 · 共 ' + fmtInt(selectedChars()) + ' 字');
      if (job.message) addLog(job.message);
      renderJob(job);
      if (S.running) schedulePoll(); else updateChapterSummary();
    } catch (err) {
      S.running = false;
      S.jobId = '';
      updateChapterSummary();
      $('#startState').textContent = '任务创建失败';
      $('#phaseLine').textContent = '失败：' + err.message;
      addLog('创建任务失败：' + err.message);
    }
  }

  async function stopJob() {
    if (!S.jobId || !S.book) return;
    $('#stopBtn').disabled = true;
    try {
      const data = await api('/api/library/books/' + encodeURIComponent(S.book.id) +
        '/readaloud/sync/cancel', {
        method: 'POST',
        headers: {'content-type': 'application/json'},
        body: JSON.stringify({job_id: S.jobId})
      });
      if (data.job) renderJob(data.job);
      addLog('已请求停止；当前块完成后停止');
    } catch (err) {
      addLog('停止失败：' + err.message);
    } finally {
      updateStartButton();
      if (S.running) schedulePoll();
    }
  }

  $('#service').addEventListener('change', async (e) => {
    if (S.running) return;
    S.serviceId = e.target.value;
    await loadServiceOptions();
    loadSynthStats(true);
  });
  $('#voice').addEventListener('change', (e) => {
    S.voiceId = e.target.value;
    // 章节的“服务器合成百分比”随音色变化
    if (S.book) renderChapterList();
    if (!S.running) renderJob({status: 'idle', voices: [], percent: 0}, true);
  });
  $('#profile').addEventListener('change', (e) => { S.profileId = e.target.value; });
  $('#allChapters').addEventListener('change', (e) => {
    const checked = !!e.target.checked;
    S.selectedChapters = new Set();
    $$('#chapterList input[data-chapter]').forEach(cb => {
      if (cb.disabled) return;
      cb.checked = checked;
      if (checked) S.selectedChapters.add(Number(cb.dataset.chapter));
    });
    updateChapterSummary();
    if (!S.running) renderJob({status: 'idle', voices: [], percent: 0}, true);
  });
  $('#chapterList').addEventListener('change', (e) => {
    const cb = e.target.closest('input[data-chapter]');
    if (!cb) return;
    const index = Number(cb.dataset.chapter);
    if (cb.checked) S.selectedChapters.add(index);
    else S.selectedChapters.delete(index);
    updateChapterSummary();
    if (!S.running) renderJob({status: 'idle', voices: [], percent: 0}, true);
  });
  $('#chapterList').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-pick-from]');
    if (!btn || S.running) return;
    const from = Number(btn.dataset.pickFrom);
    S.selectedChapters = new Set(
      S.chapters.map(row => Number(row.index)).filter(index => index >= from)
    );
    $$('#chapterList input[data-chapter]').forEach(cb => {
      cb.checked = S.selectedChapters.has(Number(cb.dataset.chapter));
    });
    updateChapterSummary();
    renderJob({status: 'idle', voices: [], percent: 0}, true);
  });
  $('#uploadBtn').addEventListener('click', uploadFile);
  $('#file').addEventListener('change', () => {
    $('#uploadState').className = 'muted';
    $('#uploadState').textContent = '';
  });
  $$('input[name="bookSource"]').forEach(radio => {
    radio.addEventListener('change', (e) => {
      if (e.target.checked) setBookSource(e.target.value);
    });
  });
  $('#localBookBtn').addEventListener('click', useLocalBook);
  $('#refreshLocalBooks').addEventListener('click', () => loadLocalBooks());
  $('#startBtn').addEventListener('click', startJob);
  $('#stopBtn').addEventListener('click', stopJob);

  async function bootstrap() {
    await loadServices();
    await resumeActiveJob();
  }
  bootstrap();
})();

