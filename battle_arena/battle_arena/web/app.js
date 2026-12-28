'use strict';

const TROOP_LABELS = {
  CAVALRY: '骑兵',
  SHIELD: '盾兵',
  SPEAR: '枪兵',
  BOW: '弓兵',
  SIEGE: '器械',
};

const ROLE_LABELS = ['主将', '副将1', '副将2'];
const TYPE_ORDER = ['ACTIVE', 'ASSAULT', 'PASSIVE', 'COMMAND', 'TROOP', 'FORMATION'];
const MAX_LEVEL = 50;
// v5.32：对战次数下拉菜单的固定快捷项。
const BATTLE_COUNT_PRESETS = [10, 20, 50, 100];
const STAT_KEYS = ['attack', 'defense', 'speed', 'intelligence', 'charisma', 'politics'];
const STAT_LABELS = {
  attack: '武力',
  defense: '统率',
  speed: '速度',
  intelligence: '智力',
  charisma: '魅力',
  politics: '政治',
};

// 分组折叠状态（v4.64）：localStorage 持久化，刷新后保留；不可用时
// 静默降级为内存态（每次刷新回到全展开）。
const GROUP_COLLAPSE_STORAGE_KEY = 'arena_group_collapsed';
const UPDATE_CHANNEL_STORAGE_KEY = 'arena_update_channel';

function loadUpdateChannelPreference() {
  try {
    const value = window.localStorage.getItem(UPDATE_CHANNEL_STORAGE_KEY);
    return value === 'gitee' ? 'gitee' : 'github';
  } catch (_error) {
    return 'github';
  }
}

function loadCollapsedGroups() {
  try {
    const parsed = JSON.parse(
      window.localStorage.getItem(GROUP_COLLAPSE_STORAGE_KEY) || '{}'
    );
    return {
      generals: (parsed && parsed.generals) || {},
      skills: (parsed && parsed.skills) || {},
    };
  } catch (error) {
    return { generals: {}, skills: {} };
  }
}

function groupCollapsed(scope, groupId) {
  const store = state.library.collapsedGroups[scope];
  return Boolean(store && store[groupId]);
}

function toggleGroupCollapsed(scope, groupId) {
  const store = state.library.collapsedGroups[scope]
    || (state.library.collapsedGroups[scope] = {});
  if (store[groupId]) delete store[groupId];
  else store[groupId] = true;
  try {
    window.localStorage.setItem(
      GROUP_COLLAPSE_STORAGE_KEY,
      JSON.stringify(state.library.collapsedGroups)
    );
  } catch (error) {
    // 忽略写入失败（隐私模式等）。
  }
}

const state = {
  catalog: null,
  route: 'builder',
  teams: { A: [null, null, null], B: [null, null, null] },
  teamTroopType: { A: null, B: null },
  editingTroopNumber: null,
  openTroopMenu: null,
  // v4.94：顶部兵力条下拉（战前调整全队各武将兵力）与携带战法小弹窗。
  openForceMenu: null,
  openTeamActions: null,
  openSkillMenu: null,
  teamCatalog: [],
  teamCatalogLoading: false,
  teamSaving: false,
  musicMenu: false,
  modal: null,
  result: null,
  resultSeed: null,
  // v4.94：战后布阵页保留结果（兵力条/剩余兵力/战法统计），阵容指纹变化即失效；
  // reportOpen 控制结果弹窗开合（关闭弹窗不清 result，战报按钮可重开）。
  resultFingerprint: null,
  reportOpen: false,
  resultTab: 'summary',
  reportLayout: 'continuous',
  reportDetail: 'full',
  reportPage: 0,
  reportBottomArmed: false,
  reportTopArmed: false,
  loading: false,
  battleSeed: '',
  // v5.32：对战次数（字符串，随输入框即时同步）与快捷菜单开关；
  // battleProgress 记录多次推演进度；resultBatch 存 N 场累计与胜负；
  // resultView 是结果弹窗当前视图（avg/last/report）。
  battleCount: '1',
  openCountMenu: false,
  battleProgress: null,
  resultBatch: null,
  resultView: 'report',
  library: {
    generalQuery: '',
    skillQuery: '',
    skillType: 'ALL',
    expandedSkill: null,
    showTest: false,
    collapsedGroups: loadCollapsedGroups(),
  },
  ai: {
    messages: [],
    draft: '',
    attachment: null,
    settings: null,
    settingsLoaded: false,
    settingsLoading: false,
    busy: false,
    proposal: null,
    proposalId: null,
    smokeBusy: false,
    testBusy: false,
    status: '',
    totalUsage: { input: 0, output: 0 },
  },
  // v5.00：设置页（版本号 / 在线更新 / 本地更新）；教程引擎运行态。
  settings: {
    version: null,
    versionLoaded: false,
    updating: false,
    // v5.05：在线更新状态机（idle/connecting/downloading/applying/success/failed）
    updateState: { phase: 'idle', percent: 0, done: 0, total: 0, message: '' },
    // v5.05：GitHub 连通性测试（idle/running/done）
    githubTest: { phase: 'idle', api: null, codeload: null, error: '' },
    giteeTest: { phase: 'idle', api: null, archive: null, error: '' },
    updateChannel: loadUpdateChannelPreference(),
    // v5.06：网页模式版本（/api/version）
    webVersion: { loaded: false, data: null },
    section: 'version',
    picking: false,
  },
  // v5.19：打开时的版本更新弹窗（null=不显示；
  // {phase: confirm|progress|done|failed, remote, message}）
  updatePrompt: null,
  // v5.19：当前服务进程的启动时刻（health.server_started_epoch，
  // 更新完成后的「等服务重启」用它对比；普通模式也有值）。
  serverStartedEpoch: null,
  music: {
    directory: '',
    files: [],
    index: 0,
    playing: false,
    loaded: false,
    loading: false,
    busy: false,
    playlists: [],
    playlistsLoaded: false,
    playlistsLoading: false,
    playlistBusy: false,
    activePlaylistId: null,
    mode: 'loop',
    queue: [],
    shuffleQueue: [],
    durations: {},
    menu: null,
  },
  tutorial: {
    active: false,
    stepIndex: 0,
    waiting: false,
    promptChecked: false,
  },
  // v5.33：库藏（装备库 / 装备铸造）。equipment 为 null 表示尚未加载；
  // arsenal.busy 用于 POST /api/equipment 的防重入。
  arsenal: {
    tab: 'library',
    sort: 'quality-desc',
    type: 'all',
    quality: 'all',
    query: '',
    openFilter: null,
    forgeType: 'weapon',
    busy: false,
    dismissedForgeResults: new Set(),
  },
  equipment: null,
};

const skillByUid = new Map();
const skillById = new Map();
const generalByUid = new Map();
const inherentSkillIds = new Set();
let musicAudio = null;

const view = document.getElementById('view');
const modalRoot = document.getElementById('modal-root');
// v5.19：版本更新弹窗（独立于 renderModal 状态机：打开页面自动检查触发，
// 与正在开着的普通弹窗互不干扰）。
const updatePromptRoot = document.getElementById('update-prompt-root');
const toastRoot = document.getElementById('toast');

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[character]));
}

function attr(value) {
  return esc(value);
}

function clamp(value, minimum, maximum) {
  return Math.min(maximum, Math.max(minimum, value));
}

function formatNumber(value) {
  const number = Number(value || 0);
  return number.toLocaleString('zh-CN');
}

function formatGrowth(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '0';
  return Number.isInteger(number) ? String(number) : number.toFixed(1);
}

function generalLevel(general) {
  return clamp(Number(general?.level) || 50, 1, MAX_LEVEL);
}

function attributesAt(general, level = generalLevel(general)) {
  const result = {};
  const base = general?.base_attributes || {};
  const growth = general?.growth || {};
  const allocated = general?.allocated_attributes || {};
  for (const key of STAT_KEYS) {
    const baseValue = Number(base[key]);
    const growthValue = Number(growth[key]);
    if (Number.isFinite(baseValue) && Number.isFinite(growthValue)) {
      result[key] = Math.round(
        (baseValue + growthValue * (level - 1) + Number(allocated[key] || 0)) * 10
      ) / 10;
    } else {
      result[key] = general?.[key] ?? null;
    }
  }
  return result;
}

function generalStar(general) {
  return clamp(Number(general?.star) || 5, 3, 5);
}

function generalAdvancement(general) {
  return clamp(
    Number(general?.advancement) || 0,
    0,
    generalStar(general)
  );
}

function freePointInfo(general) {
  const level = generalLevel(general);
  const advancement = generalAdvancement(general);
  const total = Math.floor(level / 10) * 10 + advancement * 10
    + (general?.collection_skin ? 10 : 0)
    + (general?.dynamic_skin ? 10 : 0);
  const allocated = STAT_KEYS.reduce(
    (sum, key) => sum + Math.max(0, Number(general?.allocated_attributes?.[key] || 0)),
    0
  );
  return {
    total,
    spent: allocated,
    available: Math.max(0, total - allocated),
  };
}

function attributeDisplay(general, key, level) {
  const value = attributesAt(general, level)[key];
  const growth = Number(general?.growth?.[key] || 0);
  const rendered = value == null ? '—' : formatNumber(value);
  return `${rendered} <small class="growth">(+${formatGrowth(growth)})</small>`;
}

function percent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return '—';
  }
  const number = Number(value) * 100;
  return `${Number.isInteger(number) ? number : number.toFixed(1)}%`;
}

function troopLabel(value) {
  return value ? (TROOP_LABELS[value] || value) : '未选择';
}

function roleLabel(index) {
  return ROLE_LABELS[index] || `槽位${index + 1}`;
}

function skillTypeLabel(skill) {
  return skill ? (skill.type_label || skill.type || '未知') : '未知';
}

const SKILL_TAG_GROUPS = [
  ['effect', '作用'],
  ['damage_type', '伤害类别'],
  ['damage_state', '状态伤害'],
  ['target', '目标'],
  ['scope', '数量'],
  ['control', '控制'],
  ['buff', '增益'],
  ['debuff', '减益'],
];

function skillTagValues(skill) {
  const tags = skill?.tags || {};
  return SKILL_TAG_GROUPS.flatMap(([key]) => (
    Array.isArray(tags[key]) ? tags[key] : []
  ));
}

function skillTagText(skill) {
  return skillTagValues(skill).join(' ');
}

function renderSkillTags(skill) {
  const tags = skill?.tags || {};
  const chips = SKILL_TAG_GROUPS.flatMap(([key, label]) => (
    (Array.isArray(tags[key]) ? tags[key] : []).map((value) => (
      `<span class="skill-tag skill-tag-${key.replace(/_/g, '-')}" title="${attr(label)}">${esc(value)}</span>`
    ))
  ));
  return chips.length
    ? `<span class="skill-tag-list">${chips.join('')}</span>`
    : '<span class="skill-tag-empty">—</span>';
}

function skillForId(skillId) {
  return skillId ? skillById.get(skillId) || null : null;
}

function skillForUid(uid) {
  return uid ? skillByUid.get(uid) || null : null;
}

function generalForUid(uid) {
  return uid ? generalByUid.get(uid) || null : null;
}

function allSkills() {
  if (!state.catalog) return [];
  return state.catalog.skills;
}

function indexCatalog() {
  skillByUid.clear();
  skillById.clear();
  generalByUid.clear();
  inherentSkillIds.clear();
  allSkills().forEach((skill) => {
    skillByUid.set(skill.uid, skill);
    skillById.set(skill.id, skill);
  });
  state.catalog.generals.forEach((general) => {
    generalByUid.set(general.uid, general);
    if (general.inherent_skill_id) {
      inherentSkillIds.add(general.inherent_skill_id);
    }
    // v4.90 补漏：多选一候选里未选中的自带战法也算自带（如张飞的
    // 万军取将——缺省自带是燕人咆哮，未选中的候选此前漏进携带选择页）。
    (general.inherent_skill_options || []).forEach((optionId) => {
      if (optionId) inherentSkillIds.add(optionId);
    });
  });
}

function showToast(message, kind = 'is-error') {
  toastRoot.textContent = message;
  toastRoot.className = `toast is-visible ${kind}`;
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => {
    toastRoot.className = 'toast';
  }, 3800);
}

function navigate(route) {
  if (state.route === route) {
    render();
    return;
  }
  window.location.hash = `#/${route}`;
}

const ROUTE_TITLES = {
  builder: '布阵',
  generals: '武将库',
  skills: '战法库',
  arsenal: '库藏',
  ai: 'AI导入',
  settings: '设置',
};

function routeFromHash() {
  const value = window.location.hash.replace(/^#\/?/, '');
  return Object.prototype.hasOwnProperty.call(ROUTE_TITLES, value) ? value : 'builder';
}

function syncRoute() {
  state.route = routeFromHash();
  document.querySelectorAll('[data-nav]').forEach((button) => {
    button.classList.toggle('is-active', button.dataset.nav === state.route);
  });
  // v5.00：竖屏顶栏只显示当前页标题；下拉入口 = 左上角「演」圆章
  const pageTitle = document.getElementById('page-title');
  if (pageTitle) {
    pageTitle.textContent = ROUTE_TITLES[state.route] || '';
  }
  closeNavDrawer();
  closeMusicMenu();
}

async function loadTeamCatalog() {
  if (state.teamCatalogLoading) return;
  state.teamCatalogLoading = true;
  try {
    const response = await fetch('/api/teams');
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.teamCatalog = Array.isArray(payload.teams) ? payload.teams : [];
  } finally {
    state.teamCatalogLoading = false;
  }
}

async function loadCatalog() {
  try {
    const response = await fetch('/api/library');
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.catalog = payload;
    indexCatalog();
    // v5.17：守护刷新留下的布阵快照在目录索引就绪后、首次渲染前恢复。
    restoreDaemonReloadSnapshot();
    await loadTeamCatalog();
    render();
    // v5.00：竖屏首次进入弹教程确认（仅点「否」且勾选不再显示才记忆）
    maybeStartTutorialPrompt();
  } catch (error) {
    view.innerHTML = `
      <section class="error-state">
        <p class="eyebrow">LOAD ERROR</p>
        <h1>军册读取失败</h1>
        <p>${esc(error.message || error)}</p>
        <button type="button" class="btn primary" data-action="reload">重新读取</button>
      </section>`;
  }
}

const libraryIme = { scope: '', pending: false, timer: null };

function scheduleLibrarySearchRender(scope) {
  if (libraryIme.timer) window.clearTimeout(libraryIme.timer);
  libraryIme.scope = scope;
  libraryIme.pending = true;
  libraryIme.timer = window.setTimeout(() => {
    libraryIme.pending = false;
    libraryIme.scope = '';
    libraryIme.timer = null;
    render();
    window.setTimeout(restoreLibrarySearchFocus, 0);
  }, 0);
}

function librarySearchScopeOf(target) {
  // 搜索输入的 IME 作用域：库内搜索框用 data-library-search，
  // 库藏装备搜索框（v5.33）固定为 arsenal。
  const scope = target?.dataset?.librarySearch;
  if (scope) return scope;
  if (target?.matches?.('[data-equip-search]')) return 'arsenal';
  return '';
}

function handleLibraryCompositionStart(event) {
  const scope = librarySearchScopeOf(event.target);
  if (!scope) return;
  if (libraryIme.timer) window.clearTimeout(libraryIme.timer);
  libraryIme.timer = null;
  libraryIme.scope = scope;
  libraryIme.pending = false;
}

function handleLibraryCompositionEnd(event) {
  const scope = librarySearchScopeOf(event.target);
  if (scope) scheduleLibrarySearchRender(scope);
}

function handleLibraryCompositionFocusOut(event) {
  const scope = librarySearchScopeOf(event.target);
  if (scope && (libraryIme.scope === scope || libraryIme.pending)) {
    scheduleLibrarySearchRender(scope);
  }
}

function restoreLibrarySearchFocus() {
  if (state.route === 'generals') {
    const input = document.querySelector('[data-library-search="generals"]');
    if (input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }
  if (state.route === 'skills') {
    const input = document.querySelector('[data-library-search="skills"]');
    if (input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }
  // v5.33：库藏页装备名搜索框同样恢复焦点与光标。
  if (state.route === 'arsenal') {
    const input = document.querySelector('[data-equip-search]');
    if (input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }
}
async function loadAiSettings() {
  if (state.ai.settingsLoading) return;
  state.ai.settingsLoading = true;
  try {
    const response = await fetch('/api/ai/settings');
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.ai.settings = {
      chat: payload.chat || {},
      ocr: payload.ocr || {},
    };
    state.ai.settingsLoaded = true;
  } catch (error) {
    state.ai.status = error.message || 'AI 设置读取失败';
    state.ai.settingsLoaded = true;
  } finally {
    state.ai.settingsLoading = false;
    if (state.route === 'ai') render();
  }
}

function aiSettingsDraft(settings) {
  const one = (value) => ({
    source: value?.source || 'openai-compatible',
    base_url: value?.base_url || '',
    model: value?.model || '',
    api_key: '',
    enabled: Boolean(value?.enabled),
  });
  return {
    chat: one(settings?.chat),
    ocr: one(settings?.ocr),
  };
}

function renderAiMessage(message) {
  const role = message.role || 'assistant';
  const label = role === 'user' ? '你' : role === 'system' ? '提示' : 'AI';
  const usage = message.usage
    ? `<div class="ai-message-usage">本次消耗：输入 ${formatNumber(message.usage.input || 0)} + 输出 ${formatNumber(message.usage.output || 0)} tokens</div>`
    : '';
  return `
    <div class="ai-message ai-message-${role}">
      <span class="ai-message-role">${esc(label)}</span>
      <div class="ai-message-body">${esc(message.content || '')}</div>
      ${usage}
    </div>`;
}

function renderAiBreakdownTable(breakdown) {
  if (!Array.isArray(breakdown) || !breakdown.length) return '';
  const rows = breakdown.map((row) => `
        <tr>
          <td>${esc(row.text || '')}</td>
          <td>${esc(row.timing || '')}</td>
          <td>${esc(row.target || '')}</td>
          <td>${esc(row.formula || '')}</td>
          <td>${esc(row.doubt || '')}</td>
        </tr>`).join('');
  return `
      <div class="ai-block ai-breakdown">
        <h4>拆解表（AI 对描述的逐句理解）</h4>
        <div class="ai-table-wrap">
          <table>
            <thead>
              <tr><th>原文</th><th>时机</th><th>目标</th><th>数值依据</th><th>存疑</th></tr>
            </thead>
            <tbody>${rows}
            </tbody>
          </table>
        </div>
      </div>`;
}

function renderAiValidation(proposal) {
  const validation = proposal ? proposal.validation : null;
  const ok = validation ? validation.ok !== false : true;
  const problems = (validation && validation.problems) || [];
  const items = problems.map((problem) => `<li>${esc(problem)}</li>`).join('');
  const autoFix = proposal ? proposal.auto_fix : null;
  const autoFixNote = autoFix && autoFix.attempted
    ? `<p class="ai-block-note">已自动修正一次（修正前的问题：${esc((autoFix.before || []).join('；')) || '无'}）</p>`
    : '';
  return `
      <div class="ai-block ai-validation ${ok ? 'is-ok' : 'is-bad'}">
        <h4>写入前校验${ok ? '：通过' : '：未通过'}</h4>
        ${ok ? '<p class="ai-block-note">顶层键、解析、介绍与标签、库分组检查均通过。</p>'
             : `<ul class="ai-problems">${items}</ul><p class="ai-block-note">可以把上面的问题贴到对话框里，让 AI 修正后重新生成提案。</p>`}
        ${autoFixNote}
      </div>`;
}

function renderAiSmoke(proposal, ai) {
  if (proposal.kind !== 'skill') return '';
  const smoke = proposal.smoke;
  let body;
  if (ai.smokeBusy) {
    body = '<p class="ai-block-note">正在冒烟……</p>';
  } else if (!smoke) {
    body = '<p class="ai-block-note">尚未运行：自动阵容（携带者与两名队友对三名木桩）多种子对战统计。</p>';
  } else if (!smoke.ok) {
    const errors = (smoke.errors || []).map((error) => `<li>${esc(error)}</li>`).join('');
    body = `<p class="ai-block-bad">冒烟未通过</p><ul class="ai-problems">${errors}</ul>`;
  } else {
    body = `
        <p class="ai-block-note">种子 ${formatNumber(smoke.seeds)} · 发动 ${formatNumber(smoke.casts)} · 触发 ${formatNumber(smoke.triggers)} · 伤害 ${formatNumber(smoke.damage_total)} · 治疗 ${formatNumber(smoke.healing_total)} · 施加状态 ${formatNumber(smoke.state_applied)} · 平均 ${esc(String(smoke.rounds_avg ?? 0))} 回合</p>`;
  }
  return `
      <div class="ai-block ai-smoke">
        <h4>冒烟统计</h4>
        ${body}
        <button type="button" class="btn ghost" data-action="ai-smoke" data-proposal-id="${attr(ai.proposalId)}" ${ai.smokeBusy || ai.busy ? 'disabled' : ''}>${smoke ? '重跑冒烟' : '运行冒烟'}</button>
      </div>`;
}

function renderAiTestRun(proposal, ai) {
  if (proposal.kind !== 'skill') return '';
  const testFile = proposal.test_file || null;
  const testRun = proposal.test_run;
  const filename = testFile ? testFile.filename : '（提案缺少测试文件）';
  let body;
  if (!testFile) {
    body = '<p class="ai-block-bad">提案缺少 test_file：请让 AI 按模板补上测试文件。</p>';
  } else if (ai.testBusy) {
    body = '<p class="ai-block-note">正在实跑测试文件……（在临时数据副本里运行，通过才允许写入）</p>';
  } else if (!testRun) {
    body = '<p class="ai-block-note">尚未运行：测试文件会在临时数据副本中实跑，通过才允许写入。</p>';
  } else if (testRun.ok) {
    body = `<p class="ai-block-ok">测试通过（${formatNumber(testRun.ran)} 个用例）</p>`;
  } else {
    const errors = (testRun.errors || []).map((error) => `<li>${esc(error)}</li>`).join('');
    const tail = testRun.output_tail
      ? `<details class="ai-test-output"><summary>查看运行输出末尾</summary><pre>${esc(testRun.output_tail)}</pre></details>`
      : '';
    body = `<p class="ai-block-bad">测试未通过（运行 ${formatNumber(testRun.ran)} 个用例，失败 ${formatNumber(testRun.failed)}）</p><ul class="ai-problems">${errors}</ul>${tail}`
      + '<p class="ai-block-note">可以把上方的失败输出贴到对话框里，让 AI 按报错修正测试文件后重新生成提案。</p>';
  }
  const button = testFile
    ? `
        <button type="button" class="btn ghost" data-action="ai-test-run" data-proposal-id="${attr(ai.proposalId)}" ${ai.testBusy || ai.busy ? 'disabled' : ''}>${testRun ? '重跑测试' : '运行测试'}</button>`
    : '';
  return `
      <div class="ai-block ai-testrun">
        <h4>测试文件</h4>
        <p class="ai-block-note">文件名：${esc(filename)}</p>
        ${body}
        ${button}
      </div>`;
}

function aiConfirmGate(proposal) {
  if (!proposal) return '';
  const validation = proposal.validation || { ok: true, problems: [] };
  if (validation.ok === false) return '校验未通过';
  if (proposal.kind !== 'skill') return '';
  if (proposal.skill_files_missing) return '';
  const smoke = proposal.smoke;
  if (!smoke) return '冒烟未运行';
  if (!smoke.ok) return '冒烟未通过';
  if (!proposal.test_file) return '缺少测试文件';
  const testRun = proposal.test_run;
  if (!testRun) return '测试未运行';
  if (!testRun.ok) return '测试未通过';
  return '';
}

function renderAiProposal(proposal, proposalId) {
  if (!proposal || !proposalId) return '';
  const ai = state.ai;
  const item = proposal.kind === 'general'
    ? proposal.general || {}
    : proposal.skill || {};
  const destination = proposal.destination === 'main' ? '三战' : '测试';
  const kind = proposal.kind === 'general' ? '武将' : '战法';
  const name = item.name || '未命名';
  const json = JSON.stringify(proposal, null, 2);
  const gateReason = aiConfirmGate(proposal);
  const confirmDisabled = Boolean(gateReason) || ai.busy || ai.smokeBusy || ai.testBusy;
  const degraded = proposal.skill_files_missing
    ? '<div class="ai-block ai-degraded">未找到战法制作 skill 文件，提示词已降级（缺少规则 / 速查表 / 指南章节），生成质量可能下降。</div>'
    : '';
  return `
    <section class="ai-proposal">
      <div class="ai-proposal-head">
        <strong>待确认导入：${esc(kind)}「${esc(name)}」</strong>
        <span>${esc(destination)}库</span>
      </div>
      ${degraded}
      ${renderAiBreakdownTable(proposal.breakdown)}
      ${renderAiValidation(proposal)}
      ${renderAiSmoke(proposal, ai)}
      ${renderAiTestRun(proposal, ai)}
      <p>请检查生成结果。确认后才会写入数据文件。</p>
      <details>
        <summary>查看生成的 JSON</summary>
        <pre>${esc(json)}</pre>
      </details>
      <div class="ai-proposal-actions">
        <button type="button" class="btn ghost" data-action="ai-import-cancel">取消</button>
        <span class="ai-gate-reason">${gateReason ? `不能写入：${esc(gateReason)}` : ''}</span>
        <button type="button" class="btn primary" data-action="ai-import-confirm" data-proposal-id="${attr(proposalId)}" ${confirmDisabled ? 'disabled' : ''}>确认写入</button>
      </div>
    </section>`;
}

const AI_GENERAL_TEMPLATE = '武将名： ，阵营： ，统御值： ，兵种适性：骑 盾 弓 枪 器械 ，初始属性：武力 智力 统率 速度 政治 魅力 ，属性成长：武力 智力 统率 速度 政治 魅力 ，自带战法：';
const AI_SKILL_TEMPLATE = '战法名： （ 战法类型： ，发动率： ）： ';

function applyAiTemplate(text) {
  if (state.ai.busy) return;
  state.ai.draft = text;
  const input = document.querySelector('[data-ai-input]');
  if (input) {
    input.value = text;
    input.focus();
    input.setSelectionRange(text.length, text.length);
  }
}

function renderAiPage() {
  const ai = state.ai;
  const settingsReady = Boolean(ai.settings?.chat?.api_key_set);
  const attachment = ai.attachment
    ? `<span class="ai-attachment">附件：${esc(ai.attachment.name)}</span>`
    : '';
  const conversation = ai.messages.length
    ? ai.messages.map(renderAiMessage).join('')
    : `
      <div class="ai-empty">
        <p class="eyebrow">AI IMPORT</p>
        <h2>描述一个武将或战法</h2>
        <p>只支持提交自然语言设计稿。AI 会按教程生成 JSON，经你确认后才写入对应分类。</p>
        <p class="ai-warning">不支持普通问答、代码生成、修改或删除现有数据。</p>
      </div>`;
  return `
    <section class="ai-page">
      <div class="ai-usage-box" role="status" aria-label="对话 token 消耗">
        <span class="ai-usage-label">对话消耗</span>
        <span class="ai-usage-value">输入 ${formatNumber(ai.totalUsage.input)} · 输出 ${formatNumber(ai.totalUsage.output)} tokens</span>
      </div>
      <header class="ai-page-head">
        <div>
          <p class="eyebrow">AI IMPORT</p>
          <h1>AI 导入</h1>
          <p>把一个武将或战法的文字描述交给 AI，解析成可校验的 JSON 定义。</p>
        </div>
        <button type="button" class="btn ghost ai-settings-button" data-action="open-ai-settings">设置</button>
      </header>
      ${!settingsReady ? `
        <div class="ai-notice">
          尚未配置 AI 模型。请先打开“设置”配置模型并检查连通性。
        </div>` : ''}
      <div class="ai-conversation">
        ${conversation}
        ${ai.proposal ? renderAiProposal(ai.proposal, ai.proposalId) : ''}
        ${ai.busy ? '<div class="ai-thinking"><span class="spinner"></span> AI 正在解析……</div>' : ''}
      </div>
      ${ai.status ? `<p class="ai-status">${esc(ai.status)}</p>` : ''}
      <div class="ai-composer">
        <div class="ai-composer-tools">
          <button type="button" class="btn ghost" data-action="ai-general-template">武将模板</button>
          <button type="button" class="btn ghost" data-action="ai-skill-template">战法模板</button>
          <button type="button" class="btn ghost" data-action="ai-file-pick">上传文件</button>
          ${attachment}
          <input type="file" class="ai-file-input" data-ai-file accept=".txt,.md,.json,.png,.jpg,.jpeg,.webp">
        </div>
        <textarea class="ai-input" data-ai-input rows="3"
          placeholder="例如：主动，40%：自身获得必中 2 回合……"
          ${ai.busy ? 'disabled' : ''}>${esc(ai.draft)}</textarea>
        <div class="ai-composer-foot">
          <small>Enter 发送，Shift+Enter 换行。只接受武将/战法文字描述。</small>
          <button type="button" class="btn primary" data-action="ai-send" ${ai.busy ? 'disabled' : ''}>发送</button>
        </div>
      </div>
    </section>`;
}

function renderAiSettingsModal() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'ai-settings') return '';
  const draft = modal.draft || aiSettingsDraft(state.ai.settings);
  const saved = state.ai.settings || {};
  const status = modal.status || {};
  const section = (key, label) => {
    const value = draft[key] || {};
    const savedValue = saved[key] || {};
    const keyPlaceholder = savedValue.api_key_set
      ? '已配置，留空表示不修改'
      : '输入 API Key';
    const statusText = status[key] || '';
    return `
      <section class="ai-settings-section">
        <h3>${esc(label)}</h3>
        <div class="ai-settings-grid">
          <label>来源
            <select data-ai-setting="${key}.source">
              <option value="openai-compatible" ${value.source === 'openai-compatible' ? 'selected' : ''}>OpenAI 兼容</option>
            </select>
          </label>
          <label>接口地址
            <input type="text" data-ai-setting="${key}.base_url" value="${attr(value.base_url || '')}" placeholder="https://api.openai.com/v1">
          </label>
          <label>模型名称
            <input type="text" data-ai-setting="${key}.model" value="${attr(value.model || '')}" placeholder="模型名称">
          </label>
          <label>API Key
            <input type="password" data-ai-setting="${key}.api_key" value="" placeholder="${attr(keyPlaceholder)}">
          </label>
        </div>
        <div class="ai-settings-actions">
          <button type="button" class="btn ghost" data-action="ai-test" data-target="${key}" ${modal.busy === key ? 'disabled' : ''}>
            ${modal.busy === key ? '检查中…' : '检查连通性'}
          </button>
          ${statusText ? `<span class="ai-test-status">${esc(statusText)}</span>` : ''}
        </div>
        ${key === 'ocr' ? `
          <label class="ai-checkbox">
            <input type="checkbox" data-ai-setting="ocr.enabled" ${value.enabled ? 'checked' : ''}>
            上传图片时使用 OCR 模型
          </label>` : ''}
      </section>`;
  };
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel ai-settings-panel" role="dialog" aria-modal="true" aria-label="AI 设置">
        <header class="modal-head">
          <div>
            <p class="eyebrow">AI SETTINGS</p>
            <h2>AI 设置</h2>
            <p>只支持 OpenAI 兼容接口。API Key 保存后不会回传到页面。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-ai-settings" aria-label="关闭设置">×</button>
        </header>
        <div class="ai-settings-body">
          ${section('chat', 'AI 模型')}
          ${section('ocr', 'OCR 模型')}
        </div>
        <footer class="result-foot">
          <button type="button" class="btn ghost danger" data-action="ai-clear-keys" ${modal.busy ? 'disabled' : ''} title="清空已保存的 API Key，保留来源、模型名称与地址">
            ${modal.busy === 'clear' ? '清除中…' : '清除配置'}
          </button>
          <button type="button" class="btn primary" data-action="save-ai-settings" ${modal.busy === 'save' ? 'disabled' : ''}>
            ${modal.busy === 'save' ? '保存中…' : '保存设置'}
          </button>
        </footer>
      </section>
    </div>`;
}

async function openAiSettings() {
  if (!state.ai.settingsLoaded) await loadAiSettings();
  state.modal = {
    kind: 'ai-settings',
    draft: aiSettingsDraft(state.ai.settings),
    status: {},
    busy: null,
  };
  renderModal();
}

async function saveAiSettings() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'ai-settings' || modal.busy) return;
  modal.busy = 'save';
  modal.status = {};
  renderModal();
  try {
    const response = await fetch('/api/ai/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(modal.draft),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.ai.settings = { chat: payload.chat || {}, ocr: payload.ocr || {} };
    modal.draft = aiSettingsDraft(state.ai.settings);
    modal.status = { chat: '设置已保存', ocr: '设置已保存' };
    showToast('AI 设置已保存。', 'success');
  } catch (error) {
    modal.status = { chat: error.message || '保存失败', ocr: error.message || '保存失败' };
  } finally {
    modal.busy = null;
    renderModal();
  }
}

async function clearAiKeys() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'ai-settings' || modal.busy) return;
  modal.busy = 'clear';
  renderModal();
  try {
    const response = await fetch('/api/ai/clear-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.ai.settings = { chat: payload.chat || {}, ocr: payload.ocr || {} };
    modal.draft = aiSettingsDraft(state.ai.settings);
    modal.status = {
      chat: payload.chat?.api_key_set ? 'API Key 仍在' : 'API Key 已清除',
      ocr: payload.ocr?.api_key_set ? 'API Key 仍在' : 'API Key 已清除',
    };
    showToast('已清除保存的 API Key，来源、模型名称与地址保留。', 'success');
  } catch (error) {
    showToast(error.message || '清除 API Key 失败。');
  } finally {
    modal.busy = null;
    renderModal();
  }
}

async function testAiConnection(target) {
  const modal = state.modal;
  if (!modal || modal.kind !== 'ai-settings' || modal.busy) return;
  modal.busy = target;
  modal.status = { ...(modal.status || {}), [target]: '检查中…' };
  renderModal();
  try {
    const response = await fetch('/api/ai/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target, settings: modal.draft }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    modal.status = {
      ...(modal.status || {}),
      [target]: `连接成功：${payload.message || 'OK'}`,
    };
  } catch (error) {
    modal.status = {
      ...(modal.status || {}),
      [target]: error.message || '连接失败',
    };
  } finally {
    modal.busy = null;
    renderModal();
  }
}

function fileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error || new Error('文件读取失败'));
    reader.readAsDataURL(file);
  });
}

function blobAsDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error || new Error('文件读取失败'));
    reader.readAsDataURL(blob);
  });
}

async function handleAiFile(event) {
  const input = event.target;
  const file = input.files && input.files[0];
  input.value = '';
  if (!file) return;
  if (file.size > 6 * 1024 * 1024) {
    state.ai.status = '文件不能超过 6MB。';
    render();
    return;
  }
  const extension = file.name.split('.').pop().toLowerCase();
  const isText = ['txt', 'md', 'json'].includes(extension);
  const isImage = ['png', 'jpg', 'jpeg', 'webp'].includes(extension);
  if (!isText && !isImage) {
    state.ai.status = '只支持 txt / md / json 文本或 png / jpg / webp 图片。';
    render();
    return;
  }
  if (isText) {
    try {
      const text = (await file.text()).slice(0, 30000);
      state.ai.attachment = { name: file.name, text };
      state.ai.status = `已读取文件：${file.name}`;
    } catch (error) {
      state.ai.status = error.message || '文件读取失败';
    }
    render();
    return;
  }
  if (!state.ai.settingsLoaded) await loadAiSettings();
  if (!state.ai.settings?.ocr?.api_key_set || !state.ai.settings?.ocr?.enabled) {
    state.ai.status = '上传图片前请先在设置中配置并启用 OCR 模型。';
    render();
    return;
  }
  state.ai.busy = true;
  state.ai.status = '正在识别图片文字……';
  render();
  try {
    const dataUrl = await fileAsDataUrl(file);
    const base64 = dataUrl.split(',')[1] || '';
    const response = await fetch('/api/ai/ocr', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        filename: file.name,
        mime_type: file.type || `image/${extension === 'jpg' ? 'jpeg' : extension}`,
        data_base64: base64,
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.ai.attachment = { name: file.name, text: payload.text || '' };
    state.ai.status = `图片文字识别完成：${file.name}`;
  } catch (error) {
    state.ai.status = error.message || '图片文字识别失败';
  } finally {
    state.ai.busy = false;
    render();
  }
}

async function sendAiMessage() {
  if (state.ai.busy) return;
  // v5.39d：提案卡被门禁卡住（校验 / 冒烟 / 测试未通过、「确认写入」禁用）
  // 时允许直接发新消息让 AI 修正——旧提案自动丢弃（服务端内存 15 分钟
  // 自然过期）；只有「确认写入」可用时才要求先确认或取消。
  if (state.ai.proposal && aiConfirmGate(state.ai.proposal)) {
    state.ai.messages.push({ role: 'system', content: '已丢弃未通过的提案，将按新要求重新生成。' });
    discardAiProposal('');
  }
  if (state.ai.proposal) {
    state.ai.status = '请先确认或取消当前导入提案。';
    render();
    return;
  }
  const typed = String(state.ai.draft || '').trim();
  const attachment = state.ai.attachment;
  if (!typed && !attachment) return;
  const userText = typed || '请解析上传文件中的武将或战法描述。';
  const display = attachment
    ? `${userText}\n（已上传文件：${attachment.name}）`
    : userText;
  const history = state.ai.messages
    .filter((item) => item.role === 'user' || item.role === 'assistant')
    .slice(-20)
    .map((item) => ({ role: item.role, content: item.content }));
  const apiMessages = [...history, { role: 'user', content: userText }];
  state.ai.messages.push({ role: 'user', content: display });
  state.ai.draft = '';
  state.ai.attachment = null;
  state.ai.status = '';
  state.ai.busy = true;
  render();
  try {
    const response = await fetch('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: apiMessages,
        attachment_text: attachment?.text || '',
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    const usage = payload.usage || null;
    state.ai.messages.push({
      role: 'assistant',
      content: payload.message || 'AI 已返回结果。',
      usage,
    });
    if (usage) {
      state.ai.totalUsage.input += usage.input || 0;
      state.ai.totalUsage.output += usage.output || 0;
    }
    if (payload.action === 'create' && payload.proposal) {
      state.ai.proposal = payload.proposal;
      state.ai.proposalId = payload.proposal_id;
      state.ai.smokeBusy = false;
      state.ai.testBusy = false;
      state.ai.status = '已生成导入提案，请检查后确认。';
      if (payload.proposal.kind === 'skill') {
        // v5.39：战法提案自动冒烟（用户仍可重跑 / 调种子）。
        runAiSmoke();
      }
    } else {
      state.ai.proposal = null;
      state.ai.proposalId = null;
    }
  } catch (error) {
    state.ai.messages.push({
      role: 'system',
      content: error.message || 'AI 请求失败。',
    });
  } finally {
    state.ai.busy = false;
    render();
  }
}

async function confirmAiImport() {
  if (!state.ai.proposalId || state.ai.busy) return;
  state.ai.busy = true;
  render();
  try {
    const response = await fetch('/api/ai/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ proposal_id: state.ai.proposalId }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.ai.messages.push({
      role: 'assistant',
      content: `已写入${payload.destination === 'main' ? '三战' : '测试'}库：${payload.item?.name || '新数据'}`,
    });
    state.ai.proposal = null;
    state.ai.proposalId = null;
    state.ai.status = '导入完成。';
    await loadCatalog();
    showToast('AI 导入已写入数据文件。', 'success');
  } catch (error) {
    state.ai.messages.push({
      role: 'system',
      content: error.message || '写入失败。',
    });
  } finally {
    state.ai.busy = false;
    render();
  }
}

function cancelAiProposal() {
  discardAiProposal('已取消当前导入。');
}

function discardAiProposal(status) {
  state.ai.proposal = null;
  state.ai.proposalId = null;
  state.ai.smokeBusy = false;
  state.ai.testBusy = false;
  state.ai.status = status || '';
  render();
}

async function runAiSmoke(seeds) {
  if (!state.ai.proposalId || state.ai.smokeBusy) return;
  state.ai.smokeBusy = true;
  state.ai.status = '正在冒烟……';
  render();
  try {
    const response = await fetch('/api/ai/smoke', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        proposal_id: state.ai.proposalId,
        ...(seeds ? { seeds } : {}),
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (state.ai.proposalId === payload.proposal_id && state.ai.proposal) {
      state.ai.proposal.smoke = payload.smoke;
      state.ai.status = payload.smoke && payload.smoke.ok
        ? '冒烟统计已更新。'
        : '冒烟未通过，请检查提案后重试。';
    }
  } catch (error) {
    state.ai.status = error.message || '冒烟失败。';
  } finally {
    state.ai.smokeBusy = false;
    render();
  }
}

async function runAiTestRun() {
  if (!state.ai.proposalId || state.ai.testBusy) return;
  state.ai.testBusy = true;
  state.ai.status = '正在实跑测试文件……';
  render();
  try {
    const response = await fetch('/api/ai/test-run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ proposal_id: state.ai.proposalId }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (state.ai.proposalId === payload.proposal_id && state.ai.proposal) {
      state.ai.proposal.test_run = payload.test_run;
      state.ai.status = payload.test_run && payload.test_run.ok
        ? '测试实跑通过。'
        : '测试实跑未通过。';
    }
  } catch (error) {
    state.ai.status = error.message || '测试实跑失败。';
  } finally {
    state.ai.testBusy = false;
    render();
  }
}

function render() {
  syncRoute();
  if (!state.catalog) return;
  invalidateResultIfStale();
  if (state.route === 'generals') {
    view.innerHTML = renderGeneralLibrary();
  } else if (state.route === 'skills') {
    view.innerHTML = renderSkillLibrary();
  } else if (state.route === 'ai') {
    view.innerHTML = renderAiPage();
    if (!state.ai.settingsLoaded && !state.ai.settingsLoading) {
      window.setTimeout(loadAiSettings, 0);
    }
  } else if (state.route === 'settings') {
    view.innerHTML = renderSettingsPage();
  } else if (state.route === 'arsenal') {
    // v5.33：库藏页；装备数据未就绪时先渲染占位，异步加载后重绘。
    view.innerHTML = renderArsenalPage();
    if (!state.equipment && !equipmentLoading && !equipmentLoadFailed) {
      window.setTimeout(loadEquipment, 0);
    }
  } else {
    view.innerHTML = renderBuilder();
  }
  renderModal();
  mountForgeStage();
}

function renderBuilder() {
  // v4.95（2026-12-10 用户需求）：顶部两队对峙兵力条通栏，其下 A 队块 ｜ 中间列
  // （对战/种子/战报）｜ B 队块——队内武将横向排布、随窗口宽度缩放；横屏 A/B
  // 左右分布、竖屏（手机）上下分布，均由 styles.css 按视口方向决定。
  return `
    <section class="battlefield">
      ${renderForceBar()}
      <div class="battle-main">
        ${renderTeamBlock('A')}
        ${renderCenter()}
        ${renderTeamBlock('B')}
      </div>
    </section>`;
}

function teamTroopCapacity(team) {
  // v4.95：一队「满编兵力」= 已上阵人数 × 单将兵力上限（与兵力编辑器同一上限）。
  return selectedSlots(team).length * Number(state.catalog.meta.max_troops || 10000);
}

function forceFillPercent(now, capacity) {
  // v4.95：顶部兵力条每侧按「该队兵力 ÷ 该队满编兵力」填充——满兵时整条亮到
  // 中间 VS；战后剩余兵力按同一分母回落（战前调过兵力则战后最多亮到同比例）。
  if (!(capacity > 0) || !(now > 0)) return 0;
  return clamp((now / capacity) * 100, 1.5, 100);
}

function renderForceBar() {
  const aTroops = teamTroops('A');
  const bTroops = teamTroops('B');
  const after = afterBattle();
  const aNow = after ? teamFinalTroops('A') : aTroops;
  const bNow = after ? teamFinalTroops('B') : bTroops;
  const aFill = forceFillPercent(aNow, teamTroopCapacity('A'));
  const bFill = forceFillPercent(bNow, teamTroopCapacity('B'));
  // 标签在 DOM 里一律先于数值：A 侧「A 队」贴最左、数值在其右；B 侧靠
  // row-reverse 排成「数值在左、B 队贴最右」。
  return `
    <div class="force-bar-wrap ${after ? 'is-after' : ''}">
      <div class="force-bar">
        <div class="force-side side-a ${after ? 'is-locked' : ''}">
          <span class="force-fill" style="width:${aFill}%"></span>
          <button type="button" class="force-tag" data-action="toggle-team-actions" data-team="A"
            aria-expanded="${state.openTeamActions === 'A'}" title="A 队队伍操作">A 队</button>
          <button type="button" class="force-troop-trigger" data-action="toggle-force-menu" data-team="A"
            ${after ? 'disabled' : ''} title="${after ? '' : '点击调整 A 队兵力'}">
            <span class="force-num">${formatNumber(aNow)}${after ? ` <small>/ ${formatNumber(aTroops)}</small>` : ''}</span>
          </button>
        </div>
        <span class="force-vs">VS</span>
        <div class="force-side side-b ${after ? 'is-locked' : ''}">
          <span class="force-fill" style="width:${bFill}%"></span>
          <button type="button" class="force-tag" data-action="toggle-team-actions" data-team="B"
            aria-expanded="${state.openTeamActions === 'B'}" title="B 队队伍操作">B 队</button>
          <button type="button" class="force-troop-trigger" data-action="toggle-force-menu" data-team="B"
            ${after ? 'disabled' : ''} title="${after ? '' : '点击调整 B 队兵力'}">
            <span class="force-num">${formatNumber(bNow)}${after ? ` <small>/ ${formatNumber(bTroops)}</small>` : ''}</span>
          </button>
        </div>
      </div>
      ${state.openForceMenu && !after ? renderForceMenu(state.openForceMenu) : ''}
      ${state.openTeamActions ? renderTeamActionsMenu(state.openTeamActions) : ''}
    </div>`;
}

function renderForceMenu(team) {
  // 顶部兵力条下拉：该队每个已上阵武将一行，数字输入实时刷新顶部兵力条
  //（与武将卡兵力条编辑同参数，v4.94 用户口径 2）。
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const rows = state.teams[team].map((slot, index) => {
    if (!slot) {
      return `<div class="force-menu-row is-empty"><span>${roleLabel(index)}</span><em>未上阵</em></div>`;
    }
    return `
      <div class="force-menu-row">
        <span class="force-menu-name">${esc(slot.general.name)}</span>
        <input type="number" min="1" max="${maxTroops}" step="1" value="${slot.troops}"
          data-troop-number data-team="${team}" data-slot="${index}"
          aria-label="${attr(slot.general.name)}兵力">
      </div>`;
  }).join('');
  return `
    <div class="force-menu force-menu-${team.toLowerCase()}">
      <header>${team} 队兵力 <small>上限 ${formatNumber(maxTroops)} / 人</small></header>
      ${rows}
    </div>`;
}

function renderTeamActionsMenu(team) {
  return `
    <div class="team-actions-menu team-actions-${team.toLowerCase()}">
      <button type="button" data-action="open-team-selector" data-team="${team}">一键上阵</button>
      <button type="button" class="is-danger" data-action="clear-team" data-team="${team}">一键下阵</button>
    </div>`;
}

function renderTeamBlock(team) {
  // v4.95：一队一块——阵营信息行在上，队内 3 卡横向排布（.team-cards 三列
  // 等分、随窗口宽度缩放）；B 队与 A 队同款不镜像（卡片内部左对齐）。
  const slots = state.teams[team];
  const key = team.toLowerCase();
  return `
    <section class="team-block team-${key}">
      <div class="team-info-row">
        <span class="team-faction faction-${key}">${esc(teamFactionText(team))}</span>
      </div>
      <div class="team-cards">
        ${slots.map((slot, index) => renderGeneralCard(team, index, slot)).join('')}
      </div>
    </section>`;
}

function selectedSlots(team) {
  return state.teams[team].filter(Boolean);
}

function teamCost(team) {
  return selectedSlots(team).reduce((total, slot) => {
    const cost = Number(slot.general.command_cost);
    return total + (Number.isFinite(cost) ? cost : 0);
  }, 0);
}

function teamTroops(team) {
  return selectedSlots(team).reduce(
    (total, slot) => total + Number(slot.troops || 0), 0
  );
}

// ---------- v4.94：战后结果保留与阵容指纹 ----------

function lineupSlotData(slot) {
  // 对一个槽位序列化影响战斗的配置；阵容指纹与守护刷新的布阵快照共用。
  // v5.33：equipment 为该武将穿戴装备的签名串——换装 / 重锻后指纹变化，
  // 旧战报随之失效（无穿戴为空串）。
  return slot && {
    uid: slot.general.uid,
    troops: Number(slot.troops),
    troopType: slot.troopType ?? null,
    carried: [...(slot.carried || [])],
    inherentSkillUid: slot.inherentSkillUid ?? null,
    level: Number(slot.level || generalLevel(slot.general)),
    equipment: generalEquipmentSignature(slot.general.uid),
  };
}

function lineupFingerprint() {
  // 任何阵容变化都使战后数据失效（2026-12-09 用户口径：战报按钮随阵容
  // 变化消失，不只盯换将）。
  return JSON.stringify({
    A: state.teams.A.map(lineupSlotData),
    B: state.teams.B.map(lineupSlotData),
  });
}

// ---------- v5.17：守护模式自动刷新（后端进程重启后原地刷新已打开页面） ----------

const DAEMON_RELOAD_SNAPSHOT_KEY = 'daemonReloadLineup';
const DAEMON_RELOAD_POLL_MS = 2000;

function saveDaemonReloadSnapshot() {
  // 守护进程重启前把布阵存进 sessionStorage，刷新后恢复（战报结果不保留：
  // 进程已重启，旧战报本就失效）。
  const seedInput = document.querySelector('[data-seed-input]');
  const payload = {
    slots: {
      A: state.teams.A.map(lineupSlotData),
      B: state.teams.B.map(lineupSlotData),
    },
    teamTroopType: {
      A: state.teamTroopType.A ?? null,
      B: state.teamTroopType.B ?? null,
    },
    seed: (seedInput && seedInput.value) || state.battleSeed || '',
    // v5.32：对战次数一并存快照，刷新后不丢。
    battleCount: state.battleCount || '1',
  };
  try {
    window.sessionStorage.setItem(
      DAEMON_RELOAD_SNAPSHOT_KEY, JSON.stringify(payload));
  } catch (error) {
    // 忽略写入失败（隐私模式等）。
  }
}

function restoreDaemonReloadSlot(row) {
  // 按上场时的字段结构逐槽重建；解析不到的槽（如重启期间武将被移除）留空。
  if (!row || !row.uid) return null;
  const general = generalForUid(row.uid);
  if (!general) return null;
  const carried = [...(row.carried || [])];
  while (carried.length < 2) carried.push(null);
  return {
    general,
    inherentSkillUid: row.inherentSkillUid ?? null,
    troops: Number(row.troops) || Number(general.troops || 1000),
    level: Number(row.level || generalLevel(general)),
    troopType: row.troopType ?? general.troop_type ?? null,
    carried,
  };
}

function restoreDaemonReloadSnapshot() {
  // 启动时若上一进程留下了快照则恢复布阵（含队伍兵种与种子），然后消费掉。
  let raw = null;
  try {
    raw = window.sessionStorage.getItem(DAEMON_RELOAD_SNAPSHOT_KEY);
  } catch (error) {
    return;
  }
  if (!raw) return;
  try {
    window.sessionStorage.removeItem(DAEMON_RELOAD_SNAPSHOT_KEY);
  } catch (error) {
    // 删除失败不影响恢复。
  }
  let payload;
  try {
    payload = JSON.parse(raw);
  } catch (error) {
    return;
  }
  if (!payload || !payload.slots) return;
  for (const team of ['A', 'B']) {
    const rows = Array.isArray(payload.slots[team]) ? payload.slots[team] : [];
    while (rows.length < 3) rows.push(null);
    state.teams[team] = rows.slice(0, 3).map(restoreDaemonReloadSlot);
    if (payload.teamTroopType && payload.teamTroopType[team]) {
      state.teamTroopType[team] = payload.teamTroopType[team];
    }
  }
  if (typeof payload.seed === 'string' && payload.seed) {
    state.battleSeed = payload.seed;
  }
  if (typeof payload.battleCount === 'string' && payload.battleCount) {
    state.battleCount = payload.battleCount;
  }
}

async function initDaemonReloadWatch() {
  // health.daemon 只在守护子进程里为 true（普通启动 / 手机端本地服务
  // 不轮询）。检测到 server_started_epoch 变化 = 后端进程已重启 →
  // 保存布阵快照后 location.reload()：刷新的是当前页签本身，不新开
  // 页面、不把浏览器调到前台（守护重启不再弹页，v5.17）。
  let first;
  try {
    const response = await fetch('/api/health');
    first = await response.json();
  } catch (error) {
    return;
  }
  if (!first) return;
  // v5.19：无论是否守护模式都记录进程启动时刻（更新完成后等重启用）。
  if (typeof first.server_started_epoch === 'number') {
    state.serverStartedEpoch = first.server_started_epoch;
  }
  if (!first.daemon) return;
  const startedEpoch = first.server_started_epoch;
  if (typeof startedEpoch !== 'number') return;
  window.setInterval(async () => {
    try {
      const response = await fetch('/api/health');
      const health = await response.json();
      if (health
          && typeof health.server_started_epoch === 'number'
          && health.server_started_epoch !== startedEpoch) {
        saveDaemonReloadSnapshot();
        window.location.reload();
      }
    } catch (error) {
      // 重启间隙请求失败：下个周期再试。
    }
  }, DAEMON_RELOAD_POLL_MS);
}

// ---------- v5.19：打开时自动检查更新 + 「版本更新」弹窗 + 更新完成自动重启 ----------

const UPDATE_CHECK_THROTTLE_KEY = 'arena_update_check_at';
const UPDATE_DISMISS_KEY = 'arena_update_dismissed';
const UPDATE_DONE_KEY = 'arena_update_done';

/** 首次目录就绪后：上次更新完成的重启落点 toast + 手机壳一次性提示 + 自动检查。 */
async function afterFirstCatalog() {
  try {
    if (window.localStorage.getItem(UPDATE_DONE_KEY)) {
      window.localStorage.removeItem(UPDATE_DONE_KEY);
      window.localStorage.removeItem(UPDATE_CHECK_THROTTLE_KEY);
      let label = '新版本';
      try {
        const resp = await fetch('/api/version');
        const data = await resp.json();
        if (data.version && data.version.version) label = data.version.version;
      } catch (_error) { /* 显示兜底文案 */ }
      showToast(`已更新到 ${label}`, 'success');
    }
  } catch (_error) { /* localStorage 不可用忽略 */ }
  if (isAppShell() && typeof window.SanArenaBridge.takeUpdateNotice === 'function') {
    try {
      const raw = window.SanArenaBridge.takeUpdateNotice();
      if (raw) {
        const notice = JSON.parse(raw);
        if (notice && notice.version) showToast(`已更新到 ${notice.version}`, 'success');
      }
    } catch (_error) { /* 旧桥无此方法 */ }
  }
  // v5.33：目录就绪后读取装备库（库藏页与武将详情装备页签共用；失败 toast）。
  loadEquipment();
  autoCheckUpdateOnOpen();
}

/** 打开页面时自动检查更新：本地落后才弹「版本更新」弹窗；失败一律静默。 */
async function autoCheckUpdateOnOpen() {
  // 新手教程进行中暂缓（教程结束后下一轮再查）。
  if (state.tutorial && state.tutorial.active) {
    window.setTimeout(autoCheckUpdateOnOpen, 5000);
    return;
  }
  try {
    const last = Number(window.localStorage.getItem(UPDATE_CHECK_THROTTLE_KEY) || 0);
    if (Date.now() - last < 10 * 60 * 1000) return;
    window.localStorage.setItem(UPDATE_CHECK_THROTTLE_KEY, String(Date.now()));
  } catch (_error) { return; }
  let data = null;
  try {
    const resp = await fetch('/api/update/check');
    data = await resp.json();
  } catch (_error) { return; }
  if (!data || !data.ok || !data.update_available) return;
  const remote = data.remote || {};
  try {
    if (remote.sha && window.sessionStorage.getItem(UPDATE_DISMISS_KEY) === remote.sha) {
      return;
    }
  } catch (_error) { /* sessionStorage 不可用忽略 */ }
  showUpdatePrompt(remote);
}

function showUpdatePrompt(remote) {
  state.updatePrompt = { phase: 'confirm', remote: remote || {}, message: '' };
  renderUpdatePrompt();
}

function closeUpdatePrompt() {
  state.updatePrompt = null;
  if (updatePromptRoot) updatePromptRoot.innerHTML = '';
}

/** v5.22：下载阶段进度文字（设置页在线更新卡与弹窗共用；
 * 有下载源标注时前缀「正在从xx下载更新：」，否则沿用「下载中 · …」）。 */
function updateDownloadCaption(update, noTotal, percent) {
  const label = update.downloadSource ? String(update.downloadSource) : '';
  const prefix = label ? `正在从${label}下载更新：` : '下载中 · ';
  if (noTotal) return `${prefix}已下载 ${fmtUpdateBytes(update.done || 0)}`;
  return `${prefix}${fmtUpdateBytes(update.done || 0)} / ${fmtUpdateBytes(update.total)} · ${percent}%`;
}

/** 进度条 + 阶段文字（设置页在线更新卡与弹窗共用）。 */
function renderUpdateProgressBar(update) {
  const spinning = update.phase === 'connecting';
  const ok = update.phase === 'success';
  const fail = update.phase === 'failed';
  const glyph = spinning
    ? '<span class="update-glyph is-spinning" aria-hidden="true"></span>'
    : `<span class="update-glyph ${fail ? 'is-fail' : 'is-ok'}" aria-hidden="true">${fail ? '✕' : '✓'}</span>`;
  const noTotal = !update.total;
  const percent = ok ? 100 : (update.percent || 0);
  const progressCaption = update.phase === 'downloading'
    ? updateDownloadCaption(update, noTotal, percent)
    : update.phase === 'applying' ? `更新中 · ${percent}%` : '';
  const barClass = (spinning || (update.phase === 'downloading' && noTotal))
    ? ' is-indeterminate'
    : '';
  return `
    <div class="update-status" data-update-phase="${esc(update.phase)}">
      <div class="update-status-row">
        ${glyph}
        <div class="update-progress-stack">
          <div class="update-progress${barClass}"><span style="width:${percent}%"></span></div>
          ${progressCaption ? `<p class="update-progress-caption">${esc(progressCaption)}</p>` : ''}
        </div>
      </div>
    </div>`;
}

/** 「版本更新」弹窗渲染（独立挂载点，不走 renderModal）。 */
function renderUpdatePrompt() {
  if (!updatePromptRoot) return;
  const prompt = state.updatePrompt;
  if (!prompt) {
    updatePromptRoot.innerHTML = '';
    return;
  }
  const version = (prompt.remote && prompt.remote.version) || '';
  const notes = (prompt.remote && prompt.remote.notes) || '';
  const versionPart = version ? `（${version}）` : '';
  const remoteChannel = prompt.remote.channel || state.settings.updateChannel || 'github';
  const remoteLabel = remoteChannel === 'gitee' ? 'Gitee' : 'Github';
  let body = '';
  let closeBtn = '';
  if (prompt.phase === 'confirm') {
    body = `
      <p class="update-prompt-text">检测到${remoteLabel}仓库有新版本${versionPart}可用，是否更新？</p>
      <p class="update-prompt-notes" title="${attr(notes || '暂无说明')}">更新说明：${esc(notes || '暂无说明')}</p>
      <div class="update-prompt-actions">
        <button type="button" class="btn primary" data-update-prompt-action="now">现在更新</button>
        <button type="button" class="btn ghost" data-update-prompt-action="later">下次再说</button>
      </div>`;
  } else if (prompt.phase === 'progress') {
    body = renderUpdateProgressBar(state.settings.updateState
      || { phase: 'connecting', percent: 0 });
  } else if (prompt.phase === 'done') {
    body = `
      <div class="update-prompt-done">
        <span class="update-glyph is-spinning" aria-hidden="true"></span>
        <p class="update-prompt-text">更新完成，正在重启……</p>
      </div>`;
  } else if (prompt.phase === 'failed') {
    closeBtn = '<button type="button" class="modal-close" data-update-prompt-action="close" aria-label="关闭">×</button>';
    body = `
      <p class="update-prompt-text is-fail">更新失败</p>
      <p class="update-prompt-error">${esc(prompt.message || '未知错误')}</p>
      <div class="update-prompt-actions">
        <button type="button" class="btn ghost" data-update-prompt-action="close">关闭</button>
      </div>`;
  }
  updatePromptRoot.innerHTML = `
    <div class="modal-backdrop update-prompt-backdrop">
      <section class="modal-panel update-prompt-panel" role="dialog" aria-modal="true" aria-label="版本更新">
        <header class="modal-head">
          <div><p class="eyebrow">VERSION UPDATE</p><h2>版本更新</h2></div>
          ${closeBtn}
        </header>
        <div class="update-prompt-body">${body}</div>
      </section>
    </div>`;
}

/** 更新成功后的统一收尾：标记重启落点 → 手机壳桥重启 / 网页等服务重启。 */
function announceUpdateSuccess() {
  try { window.localStorage.setItem(UPDATE_DONE_KEY, '1'); } catch (_error) { /* 忽略 */ }
  if (state.updatePrompt) {
    state.updatePrompt.phase = 'done';
    renderUpdatePrompt();
  }
  if (state.route === 'settings') render();
  if (isAppShell()) {
    if (typeof window.SanArenaBridge.restartApp === 'function') {
      try { window.SanArenaBridge.restartApp(); return; } catch (_error) { /* 落到回退 */ }
    }
    // 旧 APK 没有重启桥：提示手动重启。
    closeUpdatePrompt();
    showToast('更新完成，请重启 APP 生效（本地数据已保留）', 'success');
    return;
  }
  waitForServerRestart();
}

/** 等服务重启完成（epoch 或 version.commit 变化）后原地刷新；60 秒超时提示。 */
async function waitForServerRestart() {
  let baselineEpoch = state.serverStartedEpoch;
  if (typeof baselineEpoch !== 'number') {
    try {
      const resp = await fetch('/api/health');
      const health = await resp.json();
      if (typeof health.server_started_epoch === 'number') {
        baselineEpoch = health.server_started_epoch;
      }
    } catch (_error) { /* 基线拿不到就只比 commit */ }
  }
  let baselineCommit = null;
  try {
    const resp = await fetch('/api/version');
    const data = await resp.json();
    baselineCommit = (data.version && data.version.commit) || null;
  } catch (_error) { /* 只比 epoch */ }
  const startedAt = Date.now();
  const finishReload = () => {
    saveDaemonReloadSnapshot();
    window.location.reload();
  };
  const poll = async () => {
    try {
      const resp = await fetch('/api/health');
      const health = await resp.json();
      if (typeof baselineEpoch === 'number'
          && typeof health.server_started_epoch === 'number'
          && health.server_started_epoch !== baselineEpoch) {
        finishReload();
        return;
      }
    } catch (_error) { /* 重启间隙请求失败：继续 */ }
    if (baselineCommit !== null) {
      try {
        const resp = await fetch('/api/version');
        const data = await resp.json();
        const commit = (data.version && data.version.commit) || null;
        if (commit !== null && commit !== baselineCommit) {
          finishReload();
          return;
        }
      } catch (_error) { /* 忽略 */ }
    }
    if (Date.now() - startedAt > 60000) {
      const hint = '更新已完成，但服务未自动重启——请手动重启网页服务（关闭启动窗口后重新运行 start.bat）';
      if (state.updatePrompt) {
        state.updatePrompt = { phase: 'failed', remote: {}, message: hint };
        renderUpdatePrompt();
      } else {
        showToast(hint);
      }
      return;
    }
    window.setTimeout(poll, 1000);
  };
  poll();
}

/** 统一更新入口（v5.19）：弹窗与设置页共用；source 标记发起方供终态分流。 */
function startGithubUpdateFlow(source) {
  if (isGithubUpdateBusy()) return;
  state.settings.updateState = {
    phase: 'connecting', percent: 0, done: 0, total: 0, message: '', source,
    downloadSource: '',
  };
  if (state.updatePrompt && state.updatePrompt.phase === 'confirm') {
    state.updatePrompt.phase = 'progress';
    renderUpdatePrompt();
  } else {
    render();
  }
  if (isAppShell() && typeof window.SanArenaBridge.updateFromGithub === 'function') {
    try {
      window.SanArenaBridge.updateFromGithub('__onAppUpdate', '__onAppUpdateProgress');
    } catch (error) {
      state.settings.updateState = {
        phase: 'failed', percent: 0, done: 0, total: 0, source,
        message: `无法发起更新：${String(error && error.message || error)}`,
      };
      render();
    }
    return;
  }
  // 网页模式：POST 启动 + 500ms 轮询状态（v5.06 起的通道）。
  fetch('/api/update/github', { method: 'POST' })
    .then((resp) => resp.json())
    .then(() => {
      stopWebUpdatePolling();
      webUpdatePollTimer = window.setInterval(async () => {
        try {
          const resp = await fetch('/api/update/status');
          const data = await resp.json();
          if (data.running) {
            applyUpdateProgressPayload(data);
            return;
          }
          stopWebUpdatePolling();
          if (data.result === null || data.result === undefined) {
            // 未真正启动（例如服务刚重启）：回 idle
            state.settings.updateState = { phase: 'idle', percent: 0, done: 0, total: 0, message: '' };
            if (state.route === 'settings') render();
            if (state.updatePrompt) closeUpdatePrompt();
            return;
          }
          handleAppUpdateResult({
            ok: data.result,
            message: data.message,
            already_latest: data.already_latest,
            restart_required: data.restart_required,
          });
        } catch (_error) {
          stopWebUpdatePolling();
          handleAppUpdateResult({ ok: false, message: '无法连接本地服务' });
        }
      }, 500);
    })
    .catch((error) => {
      state.settings.updateState = {
        phase: 'failed', percent: 0, done: 0, total: 0, source,
        message: `无法发起更新：${String(error && error.message || error)}`,
      };
      render();
    });
}

/** 手机壳 UpdateCenter 的状态快照（切后台恢复 / 终态；v5.19）。 */
window.__onAppUpdateState = function (payload) {
  if (!payload || !isAppShell()) return;
  if (payload.phase === 'running') {
    applyUpdateProgressPayload({
      stage: payload.stage,
      done: payload.done,
      total: payload.total,
    });
    return;
  }
  handleAppUpdateResult(payload.result || {});
};

function resultAlive() {
  return Boolean(state.result)
    && state.resultFingerprint === lineupFingerprint();
}

function invalidateResultIfStale() {
  if (state.result && !resultAlive()) {
    state.result = null;
    state.resultSeed = null;
    // v5.32：多次对战的累计批次随整组结果一起失效。
    state.resultBatch = null;
    state.resultFingerprint = null;
    state.reportOpen = false;
  }
}

function afterBattle() {
  return resultAlive();
}

function teamFinalTroops(team) {
  // 战后按队汇总剩余兵力（unit_id = 队标 + 槽位序号，如 A1/B3）。
  if (!afterBattle()) return null;
  const units = state.result.stats?.units || {};
  return Object.values(units)
    .filter((unit) => unit.team_id === team)
    .reduce((total, unit) => total + Number(unit.final_troops || 0), 0);
}

function unitStatFor(team, slotIndex) {
  if (!afterBattle()) return null;
  // v4.97：按**上阵序号**取数——战斗单位编号按已上阵顺序分配（A1/A2…），
  // 与界面槽位序号只在满员时一致；中间槽位空着时靠右卡取相邻序号才正确。
  const slots = state.teams[team] || [];
  const orderedIndex = slots.slice(0, slotIndex + 1).filter(Boolean).length - 1;
  if (orderedIndex < 0) return null;
  return state.result.stats?.units?.[`${team}${orderedIndex + 1}`] || null;
}

function fieldSkillStat(team, slotIndex, skillId) {
  const unit = unitStatFor(team, slotIndex);
  if (!unit) return null;
  return unit.skills?.[skillId] || null;
}

function teamFactionText(team) {
  const selected = selectedSlots(team);
  if (!selected.length) return '等待上阵';
  const factions = selected.map((slot) => slot.general.faction).filter(Boolean);
  if (!factions.length) return '阵营未标注';
  const unique = [...new Set(factions)];
  if (unique.length > 1) return '阵营混杂';
  if (factions.length === selected.length && selected.length >= 2) {
    return `同阵营 · ${unique[0]} ×${selected.length}`;
  }
  return `阵营 · ${unique[0]}`;
}

function renderCardTroopMenu(team) {
  // 武将卡兵种菜单（v4.94 用户口径 0）：任一选择 = 全队统一
  //（复用 setTeamTroopType 语义，含「按武将默认」= 全队回默认）。
  const troopOptions = state.catalog.meta.troop_types || [];
  return `
    <div class="troop-menu card-troop-menu">
      <button type="button" data-action="set-card-troop" data-team="${team}" data-troop="DEFAULT">按武将默认</button>
      ${troopOptions.map((option) => `
        <button type="button" data-action="set-card-troop" data-team="${team}" data-troop="${attr(option.value)}">
          ${esc(option.label)}
        </button>`).join('')}
    </div>`;
}

function renderCenter() {
  const readiness = battleReadiness();
  // v5.32：次数下拉方向自适应——按上一帧次数框位置判断，下方空间不足
  // 130px 时向上展开（首帧无元素则默认向下）。
  const countWrap = document.querySelector('[data-count-wrap]');
  const dropUp = Boolean(countWrap)
    && window.innerHeight - countWrap.getBoundingClientRect().bottom < 130;
  // v5.32：多次对战进行中显示「推演中 i/N」，单场仍显示「推演中…」。
  const battleMainText = state.loading
    ? (state.battleProgress && state.battleProgress.total > 1
      ? `推演中 ${state.battleProgress.done}/${state.battleProgress.total}`
      : '推演中…')
    : '对战';
  return `
    <section class="center-column">
      <button type="button" class="battle-btn" data-action="run-battle" ${state.loading || !readiness.ok ? 'disabled' : ''}>
        <span class="battle-btn-main">${battleMainText}</span>
        <span class="battle-btn-sub">${readiness.ok ? '开始演武' : esc(readiness.reason)}</span>
      </button>
      <label class="seed-field">
        <span>随机种子</span>
        <input id="seed-input" type="number" inputmode="numeric" min="0" step="1"
          placeholder="留空随机" value="${attr(state.battleSeed)}" data-seed-input>
      </label>
      <div class="seed-field count-field">
        <span class="count-label">对战次数</span>
        <span class="count-input-wrap" data-count-wrap>
          <input id="battle-count-input" class="count-input" type="number" inputmode="numeric" min="1" step="1"
            value="${attr(state.battleCount)}" data-count-input aria-label="对战次数">
          <button type="button" class="count-menu-toggle${state.openCountMenu ? ' is-open' : ''}"
            data-action="toggle-count-menu" aria-label="展开对战次数选项" aria-expanded="${state.openCountMenu ? 'true' : 'false'}">▾</button>
          ${state.openCountMenu ? `<span class="count-menu${dropUp ? ' drop-up' : ''}" role="menu">${BATTLE_COUNT_PRESETS.map((n) => `
            <button type="button" class="count-option${String(n) === String(state.battleCount).trim() ? ' is-selected' : ''}"
              data-action="pick-count" data-count="${n}" role="menuitem">${n}</button>`).join('')}</span>` : ''}
        </span>
      </div>
      ${resultAlive() ? `
        <button type="button" class="report-reopen-btn" data-action="reopen-report">
          战报
        </button>` : ''}
    </section>`;
}

function renderGeneralCard(team, index, slot) {
  if (!slot) {
    return `
      <button type="button" class="general-card empty-card" data-action="pick-general" data-team="${team}" data-slot="${index}">
        <span class="empty-role">${roleLabel(index)}</span>
        <span class="empty-plus">＋</span>
        <span class="empty-label">选择武将</span>
        <span class="empty-hint">点击打开武将库</span>
      </button>`;
  }
  const general = slot.general;
  const troopType = slot.troopType || general.troop_type || null;
  const editorKey = `${team}:${index}`;
  const editorOpen = state.editingTroopNumber === editorKey;
  const troopMenuOpen = state.openTroopMenu === editorKey;
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const after = afterBattle();
  const unitStat = unitStatFor(team, index);
  const defeated = Boolean(after && unitStat?.defeated_round != null);
  const nowTroops = after && unitStat ? Number(unitStat.final_troops || 0) : Number(slot.troops);
  const troopPercent = clamp((nowTroops / maxTroops) * 100, 0, 100);
  return `
    <article class="general-card has-general field-card ${after ? 'is-after' : ''} ${defeated ? 'is-defeated' : ''}"
      data-team="${team}" data-slot="${index}" data-faction="${attr(general.faction || '未')}">
      <div class="card-tools">
        <button type="button" class="mini-btn" data-action="change-general" data-team="${team}" data-slot="${index}" title="更换武将">换</button>
        <button type="button" class="mini-btn danger" data-action="remove-general" data-team="${team}" data-slot="${index}" title="移除武将">×</button>
      </div>
      <div class="card-portrait">
        ${general.image
          ? `<img src="${attr(general.image)}" alt="" onerror="this.style.display='none'">`
          : ''}
        <span class="portrait-fallback ${general.image ? 'is-hidden' : ''}"><b>${esc(String(general.name || '?').slice(0, 1))}</b><small>无立绘</small></span>
        ${defeated ? '<span class="defeated-badge">阵亡</span>' : ''}
        <div class="portrait-caption">
          <span class="caption-name">${esc(general.name)}</span>
          <span class="caption-meta">Lv.${slot.level || general.level || 50}<span class="caption-role"> · ${roleLabel(index)}</span></span>
        </div>
      </div>
      <div class="card-troop-row">
        <div class="card-troop-picker">
          <button type="button" class="troop-type-pill" data-action="toggle-card-troop-menu"
            data-team="${team}" data-slot="${index}" aria-expanded="${troopMenuOpen}"
            title="设置兵种（全队生效）">
            ${esc(troopLabel(troopType))}
          </button>
          ${troopMenuOpen ? renderCardTroopMenu(team) : ''}
        </div>
        <div class="troop-control ${after ? 'is-after' : ''}">
          ${after ? `
            <span class="troop-value is-locked"><b>${formatNumber(nowTroops)}</b><small>/ ${formatNumber(slot.troops)}</small></span>` : `
            <button type="button" class="troop-value ${editorOpen ? 'is-hidden' : ''}"
              data-action="edit-troop-number" data-team="${team}" data-slot="${index}"
              aria-label="${attr(general.name)}兵力数值，点击输入">
              <b>${formatNumber(nowTroops)}</b>
            </button>
            <input type="number" class="troop-number-input ${editorOpen ? '' : 'is-hidden'}"
              min="1" max="${maxTroops}" step="1" value="${slot.troops}"
              data-troop-inline data-team="${team}" data-slot="${index}"
              aria-label="${attr(general.name)}兵力数值输入">`}
          <input type="range" class="troop-bar ${after ? 'is-locked' : ''}"
            min="1" max="${maxTroops}" step="1" value="${nowTroops}"
            style="--troop-percent:${troopPercent}%"
            data-troop-range data-team="${team}" data-slot="${index}"
            aria-label="${attr(general.name)}兵力" ${after ? 'disabled' : ''}>
        </div>
      </div>
      <div class="skill-slots">
        ${renderSkillSlot(general, slot, 'inherent', 0, true, team, index)}
        ${renderSkillSlot(general, slot, 'carried', 0, false, team, index)}
        ${renderSkillSlot(general, slot, 'carried', 1, false, team, index)}
        ${renderNormalAttackSlot(team, index)}
      </div>
    </article>`;
}

function portraitHtml(general, large = false) {
  const initial = String(general.name || '?').slice(0, 1);
  const image = general.image
    ? `<img src="${attr(general.image)}" alt="" onerror="this.style.display='none'">`
    : '';
  return `
    <div class="portrait ${large ? 'large' : ''}">
      ${image}
      <span class="portrait-fallback"><b>${esc(initial)}</b><small>无立绘</small></span>
    </div>`;
}

function skillIncompatible(skill, troopType) {
  if (!skill) return '';
  const required = skill.requires_troop_type;
  if (skill.type === 'TROOP' && required && troopType !== required) {
    return `需要${troopLabel(required)}`;
  }
  const applicable = skill.applicable_troop_types || [];
  if (skill.type === 'FORMATION' && applicable.length
    && (!troopType || !applicable.includes(troopType))) {
    return `适用${applicable.map(troopLabel).join('、')}`;
  }
  return '';
}

function isSharedTypeSkill(skill) {
  // 兵种/阵法战法可在任意武将槽位装备：不因是其他武将的自带战法而隐藏
  // 或禁止携带（如兀突骨自带的藤甲兵）；队伍内兵种/阵法唯一性由
  // teamTypeConflict（装备时）与 generalOwnTypeConflict（详情页）把关。
  return Boolean(skill)
    && (skill.type === 'TROOP' || skill.type === 'FORMATION');
}

function fieldSkillStatsRow(team, slotIndex, skill) {
  // v4.94：战法框统计行——战前全 0；战后读 stats.units[].skills[]
  //（杀敌 = 战法伤害量，与统计摘要同源，用户口径 3）。
  const stat = skill ? fieldSkillStat(team, slotIndex, skill.id) : null;
  const after = afterBattle();
  const isCast = skill && (skill.type === 'ACTIVE' || skill.type === 'ASSAULT');
  const casts = after && stat
    ? (isCast ? Number(stat.activations || 0) : Number(stat.trigger_count || 0))
    : 0;
  const damage = after && stat ? Number(stat.damage || 0) : 0;
  const recovery = after && stat ? Number(stat.recovery || 0) : 0;
  return `
    <span class="skill-stats-row">
      <em>发动 ${formatNumber(casts)}</em>
      <em>杀敌 ${formatNumber(damage)}</em>
      <em>救援 ${formatNumber(recovery)}</em>
    </span>`;
}

function renderNormalAttackSlot(team, slotIndex) {
  const stat = afterBattle() ? unitStatFor(team, slotIndex) : null;
  const attacks = stat ? Number(stat.normal_attacks || 0) : 0;
  const damage = stat ? Number(stat.normal_attack_damage || 0) : 0;
  const recovery = stat ? Number(stat.normal_attack_recovery || 0) : 0;
  return `
    <div class="skill-slot field-skill normal-attack-slot is-static">
      <span class="skill-badge is-normal-attack" aria-label="普通攻击">普</span>
      <span class="slot-content">
        <strong>普通攻击</strong>
        <small>兵刃伤害</small>
      </span>
      <span class="skill-stats-row">
        <em>发动 ${formatNumber(attacks)}</em>
        <em>杀敌 ${formatNumber(damage)}</em>
        <em>救援 ${formatNumber(recovery)}</em>
      </span>
    </div>`;
}

function renderSkillSlot(general, slot, kind, carriedIndex, locked, team, slotIndex) {
  const troopType = slot.troopType || general.troop_type || null;
  let skill = null;
  let uid = null;
  if (kind === 'inherent') {
    // v4.74：布阵页切换的槽级自带优先于武将默认自带。
    uid = slot.inherentSkillUid || general.inherent_skill_uid;
    skill = skillForUid(uid) || skillForId(general.inherent_skill_id);
  } else {
    uid = slot.carried?.[carriedIndex] || null;
    skill = skillForUid(uid);
  }
  const warning = skill ? skillIncompatible(skill, troopType) : '';
  const meta = skill
    ? `${esc(skillTypeLabel(skill))} · ${percent(skill.activation_chance)}`
    : '';
  if (locked) {
    // v4.94：自带框整框点击——有候选打开选择页、无候选看详情。
    const options = general.inherent_skill_option_uids || [];
    const fallbackName = !skill && general.inherent_skill_name
      ? esc(general.inherent_skill_name)
      : null;
    const displayName = skill ? esc(skill.name) : fallbackName || '无自带战法';
    const subText = skill
      ? meta
      : fallbackName ? '战法定义待创建' : '固定槽位';
    if (options.length > 1) {
      return `
      <button type="button" class="skill-slot field-skill is-inherent is-selectable ${warning ? 'is-incompatible' : ''}"
        data-action="pick-inherent" data-team="${team}" data-slot="${slotIndex}"
        data-general-uid="${attr(general.uid)}" title="选择自带战法">
        <span class="skill-badge is-inherent" aria-label="自带战法">自</span>
        <span class="slot-content">
          <strong>${displayName}</strong>
          <small>${subText}</small>
        </span>
        ${fieldSkillStatsRow(team, slotIndex, skill)}
        ${warning ? `<em class="slot-warning">${esc(warning)}</em>` : ''}
      </button>`;
    }
    if (!skill) {
      return `
      <div class="skill-slot field-skill is-inherent is-static">
        <span class="skill-badge is-inherent" aria-label="自带战法">自</span>
        <span class="slot-content">
          <strong>${displayName}</strong>
          <small>${subText}</small>
        </span>
      </div>`;
    }
    return `
      <button type="button" class="skill-slot field-skill is-inherent ${warning ? 'is-incompatible' : ''}"
        data-action="show-skill-detail" data-skill-uid="${attr(skill.uid)}" title="查看战法详情">
        <span class="skill-badge is-inherent" aria-label="自带战法">自</span>
        <span class="slot-content">
          <strong>${esc(skill.name)}</strong>
          <small>${meta}</small>
        </span>
        ${fieldSkillStatsRow(team, slotIndex, skill)}
        ${warning ? `<em class="slot-warning">${esc(warning)}</em>` : ''}
      </button>`;
  }
  if (!skill) {
    // v4.94 用户口径 5：空携带框直接打开战法选择页。
    return `
      <button type="button" class="skill-slot field-skill is-carried is-empty"
        data-action="pick-skill" data-team="${team}" data-slot="${slotIndex}" data-carried="${carriedIndex}">
        <span class="skill-badge is-carried" aria-label="携带战法">带</span>
        <span class="slot-content"><strong>＋ 选择携带战法</strong><small>最多 2 个</small></span>
        ${fieldSkillStatsRow(team, slotIndex, skill)}
      </button>`;
  }
  // v4.94：已装备携带框整框点击 = 小弹窗（详情 / 更换 / 卸下）。
  const menuKey = `${team}:${slotIndex}:${carriedIndex}`;
  const menuOpen = state.openSkillMenu === menuKey;
  return `
    <div class="skill-slot-wrap">
      <button type="button" class="skill-slot field-skill is-carried ${menuOpen ? 'is-menu-open' : ''} ${warning ? 'is-incompatible' : ''}"
        data-action="open-skill-menu" data-team="${team}" data-slot="${slotIndex}" data-carried="${carriedIndex}">
        <span class="skill-badge is-carried" aria-label="携带战法">带</span>
        <span class="slot-content">
          <strong>${esc(skill.name)}</strong>
          <small>${meta}</small>
        </span>
        ${fieldSkillStatsRow(team, slotIndex, skill)}
        ${warning ? `<em class="slot-warning">${esc(warning)}</em>` : ''}
      </button>
      ${menuOpen ? `
        <div class="skill-mini-menu">
          <button type="button" data-action="show-skill-detail" data-skill-uid="${attr(skill.uid)}">战法详情</button>
          <button type="button" data-action="pick-skill" data-team="${team}" data-slot="${slotIndex}" data-carried="${carriedIndex}">更换战法</button>
          <button type="button" class="is-danger" data-action="clear-skill" data-team="${team}" data-slot="${slotIndex}" data-carried="${carriedIndex}">卸下战法</button>
        </div>` : ''}
    </div>`;
}

function skillIssueForSlot(general, slot) {
  const troopType = slot.troopType || general.troop_type || null;
  const inherent = skillForUid(general.inherent_skill_uid)
    || skillForId(general.inherent_skill_id);
  const inherentIssue = skillIncompatible(inherent, troopType);
  if (inherentIssue) return `【${inherent.name}】${inherentIssue}`;
  for (const uid of slot.carried || []) {
    const skill = skillForUid(uid);
    if (!skill) continue;
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
      return `【${skill.name}】武将自带战法不可携带`;
    }
    const issue = skillIncompatible(skill, troopType);
    if (issue) return `【${skill.name}】${issue}`;
  }
  return '';
}

function battleReadiness() {
  if (!state.catalog) return { ok: false, reason: '军册未加载' };
  for (const team of ['A', 'B']) {
    const selected = selectedSlots(team);
    if (!selected.length) {
      return { ok: false, reason: `${team} 队尚未选择武将` };
    }
    const maxCost = Number(state.catalog.meta.max_command_cost || 20);
    if (teamCost(team) > maxCost) {
      return { ok: false, reason: `${team} 队御值超过上限` };
    }
    for (const slot of selected) {
      const issue = skillIssueForSlot(slot.general, slot);
      if (issue) {
        return { ok: false, reason: `${slot.general.name}：${issue}` };
      }
    }
  }
  return { ok: true, reason: '' };
}

function openGeneralPicker(team, slotIndex, replace = false) {
  const slots = state.teams[team];
  let target = Number(slotIndex);
  if (!replace) {
    if (slots[target]) {
      target = slots.findIndex((slot) => !slot);
    } else {
      const firstEmpty = slots.findIndex((slot) => !slot);
      if (firstEmpty >= 0) target = firstEmpty;
    }
  }
  if (target < 0 || target > 2) {
    showToast('该队已有 3 名武将，请先移除后再选择。');
    return;
  }
  state.modal = {
    kind: 'general',
    team,
    slot: target,
    replace,
    query: '',
  };
  renderModal();
  window.setTimeout(() => {
    const input = document.querySelector('[data-picker-search]');
    if (input) input.focus();
  }, 0);
}

function openSkillPicker(team, slotIndex, carriedIndex) {
  const slot = state.teams[team][slotIndex];
  if (!slot) return;
  state.modal = {
    kind: 'skill',
    team,
    slot: slotIndex,
    carried: Number(carriedIndex),
    query: '',
    type: 'ALL',
  };
  renderModal();
  window.setTimeout(() => {
    const input = document.querySelector('[data-picker-search]');
    if (input) input.focus();
  }, 0);
}

function closeModal() {
  if (state.modal?.kind === 'update-channel' && state.modal.saving) return;
  const returnTo = state.modal?.returnTo || null;
  state.modal = returnTo;
  renderModal();
}

let teamConfigScrollTop = 0;
let detailPointsScroll = { left: 0, top: 0 };

function captureDetailPointsScroll() {
  const panel = modalRoot.querySelector('.detail-tab-panel.is-points-tab');
  if (panel) detailPointsScroll = { left: panel.scrollLeft, top: panel.scrollTop };
}

function restoreDetailPointsScroll() {
  const panel = modalRoot.querySelector('.detail-tab-panel.is-points-tab');
  if (!panel) return;
  const maxLeft = Math.max(0, panel.scrollWidth - panel.clientWidth);
  const maxTop = Math.max(0, panel.scrollHeight - panel.clientHeight);
  panel.scrollLeft = clamp(detailPointsScroll.left, 0, maxLeft);
  panel.scrollTop = clamp(detailPointsScroll.top, 0, maxTop);
}

function captureTeamConfigScroll() {
  const list = modalRoot.querySelector('.team-config-list');
  if (list) teamConfigScrollTop = list.scrollTop;
}

function restoreTeamConfigScroll() {
  const list = modalRoot.querySelector('.team-config-list');
  if (!list) return;
  const maxScroll = Math.max(0, list.scrollHeight - list.clientHeight);
  list.scrollTop = clamp(teamConfigScrollTop, 0, maxScroll);
}

function renderModal() {
  captureTeamConfigScroll();
  captureDetailPointsScroll();
  if (state.result && state.reportOpen) {
    modalRoot.innerHTML = renderResultModal();
    bindReportScroll();
    return;
  }
  if (!state.modal) {
    teamConfigScrollTop = 0;
    detailPointsScroll = { left: 0, top: 0 };
    tuoScrollTop = 0;
    modalRoot.innerHTML = '';
    return;
  }
  if (state.modal.kind === 'music-export') {
    modalRoot.innerHTML = renderMusicExportModal();
    return;
  }
  if (state.modal.kind === 'playlist-create') {
    modalRoot.innerHTML = renderPlaylistCreateModal();
    return;
  }
  if (state.modal.kind === 'playlist-detail') {
    modalRoot.innerHTML = renderPlaylistDetailModal();
    return;
  }
  if (state.modal.kind === 'playlist-delete') {
    modalRoot.innerHTML = renderPlaylistDeleteModal();
    return;
  }
  if (state.modal.kind === 'playlist-picker') {
    modalRoot.innerHTML = renderPlaylistPickerModal();
    return;
  }
  if (state.modal.kind === 'update-channel') {
    modalRoot.innerHTML = renderUpdateChannelModal();
    return;
  }
  if (state.modal.kind === 'team-config') {
    modalRoot.innerHTML = renderTeamConfigModal();
    restoreTeamConfigScroll();
    return;
  }
  if (state.modal.kind === 'team-name') {
    modalRoot.innerHTML = renderTeamNameModal();
    return;
  }
  if (state.modal.kind === 'team-delete') {
    modalRoot.innerHTML = renderTeamDeleteModal();
    return;
  }
  if (state.modal.kind === 'team-select') {
    modalRoot.innerHTML = renderTeamSelectModal();
    return;
  }
  if (state.modal.kind === 'tutorial-prompt') {
    modalRoot.innerHTML = renderTutorialPromptModal();
    return;
  }
  if (state.modal.kind === 'general-detail') {
    modalRoot.innerHTML = renderGeneralDetailModal();
    bindPortraitShield();
    restoreDetailPointsScroll();
    return;
  }
  if (state.modal.kind === 'portrait-page') {
    modalRoot.innerHTML = renderPortraitPageModal();
    return;
  }
  if (state.modal.kind === 'portrait-crop') {
    modalRoot.innerHTML = renderPortraitCropModal();
    bindPortraitCrop();
    return;
  }
  if (state.modal.kind === 'portrait-delete-confirm') {
    modalRoot.innerHTML = renderPortraitDeleteConfirmModal();
    return;
  }
  if (state.modal.kind === 'portrait-add') {
    modalRoot.innerHTML = renderPortraitAddModal();
    return;
  }
  if (state.modal.kind === 'portrait-skin-name') {
    modalRoot.innerHTML = renderPortraitSkinNameModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-portrait-skin]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (state.modal.kind === 'troop-treasure') {
    modalRoot.innerHTML = renderTroopTreasureModal();
    return;
  }
  if (state.modal.kind === 'treasure-pick') {
    modalRoot.innerHTML = renderTreasurePickerModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-picker-search]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (state.modal.kind === 'equip-pick') {
    modalRoot.innerHTML = renderEquipPickModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-picker-search]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (state.modal.kind === 'equip-item-pick') {
    modalRoot.innerHTML = renderEquipItemPickModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-picker-search]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (state.modal.kind === 'equip-discard-confirm') {
    modalRoot.innerHTML = renderEquipDiscardConfirmModal();
    return;
  }
  if (state.modal.kind === 'confirm-troop') {
    modalRoot.innerHTML = renderConfirmTroopModal();
    return;
  }
  if (state.modal.kind === 'inherent') {
    const general = generalByUid.get(state.modal.generalUid);
    const title = general ? `更换${esc(general.name)}的自带战法` : '更换自带战法';
    modalRoot.innerHTML = `
      <div class="modal-backdrop" data-modal-backdrop>
        <section class="modal-panel" role="dialog" aria-modal="true" aria-label="更换自带战法">
          <header class="modal-head">
            <div><p class="eyebrow">INHERENT SKILL</p><h2>${title}</h2>
            <p>每个武将只能携带一个自带战法；切换后立即生效。</p></div>
            <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
          </header>
          ${renderInherentPickerList(state.modal)}
        </section>
      </div>`;
    return;
  }
  if (state.modal.kind === 'tuo') {
    modalRoot.innerHTML = renderTuoModal();
    restoreTuoScroll();
    return;
  }
  if (state.modal.kind === 'tuo-picker') {
    modalRoot.innerHTML = renderTuoPickerModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-picker-search]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (state.modal.kind === 'skill-detail') {
    modalRoot.innerHTML = renderSkillDetailModal();
    return;
  }
  if (state.modal.kind === 'general-edit') {
    modalRoot.innerHTML = renderGeneralEditModal();
    return;
  }
  if (state.modal.kind === 'ai-settings') {
    modalRoot.innerHTML = renderAiSettingsModal();
    return;
  }
  const isTeamGeneral = state.modal.kind === 'team-general';
  const isTeamSkill = state.modal.kind === 'team-skill';
  const isGeneral = state.modal.kind === 'general' || isTeamGeneral;
  const team = state.modal.team;
  const teamEntry = (isTeamGeneral || isTeamSkill)
    ? teamEntryById(state.modal.teamId) : null;
  const teamGeneral = teamEntry?.slots?.[state.modal.slot]
    ? generalForUid(teamEntry.slots[state.modal.slot].general_uid) : null;
  const replaceGeneral = state.modal.replaceGeneral === true;
  const title = isTeamGeneral
    ? `选择武将 · ${teamEntry?.name || '队伍配置'} ${roleLabel(state.modal.slot)}`
    : isTeamSkill
      ? `选择战法 · ${teamGeneral?.name || '队伍配置'}`
      : isGeneral
        ? `选择武将 · ${team} 队 ${roleLabel(state.modal.slot)}`
        : replaceGeneral
          ? `选择战法 · ${generalByUid.get(state.modal.generalUid)?.name || ''}`
          : `选择战法 · ${state.teams[team]?.[state.modal.slot]?.general.name || ''}`;
  const subtitle = isTeamGeneral
    ? '选择后自动保存到当前队伍槽位。'
    : isTeamSkill
      ? '选择后自动保存；也可以卸下当前携带战法。'
      : isGeneral
        ? '点击卡片上阵；同名武将请用来源标签区分。'
        : replaceGeneral
          ? '选择战法替换该携带槽；点击已选战法可查看详情。'
          : '顶部自带战法固定，只有两个携带槽可以更换。';
  modalRoot.innerHTML = `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel" role="dialog" aria-modal="true" aria-label="${attr(title)}">
        <header class="modal-head">
          <div>
            <p class="eyebrow">${isGeneral ? 'GENERAL LIBRARY' : 'SKILL LIBRARY'}</p>
            <h2>${esc(title)}</h2>
            <p>${esc(subtitle)}</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="picker-toolbar">
          <input type="search" class="search-input" placeholder="${isGeneral ? '搜索武将、阵营或来源' : '搜索战法名称、ID、标签或简介'}"
            data-picker-search value="${attr(state.modal.query || '')}">
          ${isGeneral ? '' : renderSkillTypeFilter(state.modal.type, 'picker')}
          ${isTeamSkill ? '<button type="button" class="btn ghost" data-action="clear-team-config-skill">卸下当前携带战法</button>' : ''}
        </div>
        <div class="picker-list" id="picker-list">
          ${isGeneral ? renderGeneralPickerList() : renderSkillPickerList()}
        </div>
      </section>
    </div>`;
}

function renderSkillDetailModal() {
  const skill = skillForUid(state.modal?.skillUid);
  if (!skill) {
    return `
      <div class="modal-backdrop" data-modal-backdrop>
        <section class="modal-panel">
          <header class="modal-head">
            <div><h2>战法详情</h2><p>未找到该战法。</p></div>
            <button type="button" class="modal-close" data-action="close-modal">×</button>
          </header>
        </section>
      </div>`;
  }
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel skill-detail-panel" role="dialog" aria-modal="true" aria-label="${attr(skill.name)}详情">
        <header class="modal-head">
          <div>
            <p class="eyebrow">WAR MANUAL</p>
            <h2>${esc(skill.name)}</h2>
            <p>${esc(skill.source_title)} · ${esc(skill.id)}</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="skill-modal-body">
          ${renderSkillExpanded(skill)}
        </div>
        <footer class="result-foot">
          <button type="button" class="btn ghost" data-action="close-modal">关闭</button>
        </footer>
      </section>
    </div>`;
}

function openGeneralEdit(uid) {
  const general = generalByUid.get(uid);
  if (!general) return;
  const base = {};
  const growth = {};
  const aptitudes = {};
  for (const key of STAT_KEYS) {
    base[key] = Number(general.base_attributes?.[key] ?? general[key] ?? 0);
    growth[key] = Number(general.growth?.[key] ?? 0);
  }
  for (const type of ['CAVALRY', 'SHIELD', 'SPEAR', 'BOW', 'SIEGE']) {
    // 编辑表单读写基础适性（兵种宝物的提升值不写回基础值）。
    aptitudes[type] = general.base_aptitudes?.[type]
      || general.aptitudes?.[type]
      || 'C';
  }
  state.modal = {
    kind: 'general-edit',
    uid,
    returnTo: state.modal?.kind === 'general-detail'
      ? {
          kind: 'general-detail',
          uid: state.modal.uid,
          tab: state.modal.tab || 'detail',
          pending: state.modal.pending || {},
        }
      : null,
    draft: {
      base,
      growth,
      aptitudes,
      faction: general.faction || '',
    },
    saving: false,
    error: null,
  };
  renderModal();
}

function renderGeneralEditModal() {
  const modal = state.modal;
  const general = generalByUid.get(modal.uid);
  if (!general) return '';
  const draft = modal.draft;
  const level = generalLevel(general);
  const aptitudeOrder = ['CAVALRY', 'SHIELD', 'SPEAR', 'BOW', 'SIEGE'];
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel edit-panel" role="dialog" aria-modal="true" aria-label="编辑武将">
        <header class="modal-head">
          <div>
            <p class="eyebrow">GENERAL EDITOR</p>
            <h2>编辑 · ${esc(general.name)}</h2>
            <p>修改会保存到 data/generals.json；属性按“基础 + 成长 × (等级-1)”计算。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="edit-body">
          <div class="edit-section">
            <h3>基础属性 / 每级成长</h3>
            <div class="edit-attr-grid">
              ${STAT_KEYS.map((key) => `
                <div class="edit-attr-row">
                  <strong>${esc(STAT_LABELS[key])}</strong>
                  <label><span>基础</span><input type="number" min="0" step="0.1"
                    data-edit-field="base.${key}" value="${attr(formatGrowth(draft.base[key]))}"></label>
                  <label><span>成长</span><input type="number" min="0" step="0.1"
                    data-edit-field="growth.${key}" value="${attr(formatGrowth(draft.growth[key]))}"></label>
                </div>`).join('')}
            </div>
            <p class="edit-hint">当前等级 Lv.${level}：${STAT_KEYS.map((key) => {
              const value = Number(draft.base[key]) + Number(draft.growth[key]) * (level - 1);
              return `${STAT_LABELS[key]} ${Number.isFinite(value) ? formatNumber(Math.round(value * 10) / 10) : '—'}`;
            }).join(' · ')}</p>
          </div>
          <div class="edit-section">
            <h3>兵种适性</h3>
            <div class="edit-aptitude-grid">
              ${aptitudeOrder.map((type) => `
                <label class="edit-aptitude">
                  <span>${esc(troopLabel(type))}</span>
                  <select data-edit-field="aptitudes.${type}">
                    ${['S', 'A', 'B', 'C'].map((grade) => `<option value="${grade}" ${draft.aptitudes[type] === grade ? 'selected' : ''}>${grade}</option>`).join('')}
                  </select>
                </label>`).join('')}
            </div>
          </div>
          <div class="edit-section">
            <h3>阵营</h3>
            <input type="text" class="search-input faction-input" maxlength="20"
              data-edit-field="faction" value="${attr(draft.faction)}" placeholder="例如：魏 / 蜀 / 吴 / 群">
          </div>
          ${modal.error ? `<p class="edit-error">${esc(modal.error)}</p>` : ''}
        </div>
        <footer class="result-foot edit-foot">
          <button type="button" class="btn ghost" data-action="close-modal">取消</button>
          <button type="button" class="btn primary" data-action="save-general" ${modal.saving ? 'disabled' : ''}>
            ${modal.saving ? '保存中…' : '保存'}
          </button>
        </footer>
      </section>
    </div>`;
}

function applyUpdatedGeneral(updated) {
  if (!updated) return;
  const index = state.catalog.generals.findIndex(
    (general) => general.uid === updated.uid
  );
  if (index >= 0) {
    const previous = state.catalog.generals[index];
    if (previous && updated.level == null && previous.level) {
      updated.level = previous.level;
    }
    state.catalog.generals[index] = updated;
  }
  for (const team of ['A', 'B']) {
    state.teams[team].forEach((slot) => {
      if (slot && slot.general.uid === updated.uid) {
        slot.general = updated;
        slot.level = generalLevel(updated);
      }
    });
  }
  indexCatalog();
}

async function saveGeneralEdit() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'general-edit') return;
  const base = {};
  const growth = {};
  for (const key of STAT_KEYS) {
    base[key] = Number(modal.draft.base[key]);
    growth[key] = Number(modal.draft.growth[key]);
    if (!Number.isFinite(base[key]) || !Number.isFinite(growth[key])) {
      modal.error = `${STAT_LABELS[key]}的基础值和成长值必须是数字。`;
      renderModal();
      return;
    }
  }
  modal.saving = true;
  modal.error = null;
  renderModal();
  try {
    const response = await fetch('/api/general/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uid: modal.uid,
        base_attributes: base,
        growth,
        aptitudes: modal.draft.aptitudes,
        faction: modal.draft.faction.trim() || null,
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    applyUpdatedGeneral(payload.general);
    state.modal = modal.returnTo || null;
    render();
    showToast('武将数据已保存。', 'success');
  } catch (error) {
    modal.saving = false;
    modal.error = error.message || '保存失败';
    renderModal();
    showToast(modal.error);
  }
}

let generalConfigSaveTimer = null;
let generalTroopsDirtyUid = null;
let pointHold = null;

function markGeneralLocal(general) {
  const level = generalLevel(general);
  const info = freePointInfo(general);
  general.free_points_total = info.total;
  general.free_points_spent = info.spent;
  general.available_free_points = info.available;
  for (const team of ['A', 'B']) {
    state.teams[team].forEach((slot) => {
      if (slot && slot.general.uid === general.uid) {
        slot.general = general;
        slot.level = level;
      }
    });
  }
}

function scheduleGeneralConfigSave(uid) {
  window.clearTimeout(generalConfigSaveTimer);
  generalConfigSaveTimer = window.setTimeout(
    () => saveGeneralConfig(uid), 260
  );
}

async function saveGeneralConfig(uid) {
  const general = generalByUid.get(uid);
  if (!general) return;
  try {
    const response = await fetch('/api/general/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uid,
        level: generalLevel(general),
        advancement: generalAdvancement(general),
        allocated_attributes: general.allocated_attributes || {},
        troop_type: general.troop_type || null,
        troops: Number(general.troops || 1000),
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    applyUpdatedGeneral(payload.general);
    render();
  } catch (error) {
    showToast(error.message || '武将进阶/属性保存失败');
    await loadCatalog();
  }
}

function setGeneralAdvancement(uid, count) {
  const general = generalByUid.get(uid);
  if (!general) return;
  const next = clamp(
    Number(count) || 0,
    0,
    generalStar(general)
  );
  const current = generalAdvancement(general);
  if (next !== current + 1) return;
  general.advancement = next;
  markGeneralLocal(general);
  scheduleGeneralConfigSave(uid);
  render();
}

function setGeneralTroopType(uid, value) {
  const general = generalByUid.get(uid);
  if (!general || !value) return;
  general.troop_type = String(value).toUpperCase();
  scheduleGeneralConfigSave(uid);
  render();
}

function setGeneralTroops(uid, rawTroops) {
  const general = generalByUid.get(uid);
  if (!general) return;
  const text = String(rawTroops ?? '').trim();
  const numeric = Number(text);
  if (!text || !Number.isFinite(numeric)) {
    showToast('兵力请输入有效数字。');
    render();
    return;
  }
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const troops = clamp(Math.round(numeric), 1, maxTroops);
  const changed = troops !== Number(general.troops) || generalTroopsDirtyUid === uid;
  general.troops = troops;
  if (!changed) {
    render();
    return;
  }
  generalTroopsDirtyUid = null;
  scheduleGeneralConfigSave(uid);
  render();
}

function setGeneralLevel(uid, rawLevel) {
  const general = generalByUid.get(uid);
  if (!general) return;
  const currentLevel = generalLevel(general);
  const maxLevel = Number(state.catalog.meta.max_level || MAX_LEVEL);
  const level = clamp(parseInt(rawLevel, 10) || 1, 1, maxLevel);
  if (level < currentLevel) {
    showToast('等级只能增加，不能降低。');
    render();
    return;
  }
  const nextTotal = Math.floor(level / 10) * 10 + generalAdvancement(general) * 10;
  const spent = freePointInfo(general).spent;
  if (nextTotal < spent) {
    showToast('当前等级对应的自由点不足以覆盖已分配点数。');
    render();
    return;
  }
  general.level = level;
  markGeneralLocal(general);
  scheduleGeneralConfigSave(uid);
  render();
  window.setTimeout(() => {
    const input = Array.from(
      document.querySelectorAll('[data-general-level]')
    ).find((node) => node.dataset.generalUid === uid);
    if (input) {
      input.focus();
      input.select();
    }
  }, 0);
}

async function resetGeneral(uid) {
  const general = generalByUid.get(uid);
  if (!general) return;
  window.clearTimeout(generalConfigSaveTimer);
  generalConfigSaveTimer = null;
  try {
    const response = await fetch('/api/general/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ uid, reset: true }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    applyUpdatedGeneral(payload.general);
    render();
    showToast('武将已重置为 1 级、零进阶，清空自由点并熄灭典藏/动态。', 'success');
  } catch (error) {
    showToast(error.message || '重置失败');
  }
}

function increaseGeneralLevel(uid) {
  const general = generalByUid.get(uid);
  if (!general) return;
  const maxLevel = Number(state.catalog.meta.max_level || MAX_LEVEL);
  const next = Math.min(maxLevel, generalLevel(general) + 1);
  if (next > generalLevel(general)) {
    setGeneralLevel(uid, next);
  }
}

function adjustPendingPoint(uid, key, delta) {
  const modal = state.modal;
  if (!modal || modal.kind !== 'general-detail') return;
  const general = generalByUid.get(uid);
  if (!general) return;
  const info = freePointInfo(general);
  const pending = modal.pending || (modal.pending = {});
  const current = Number(pending[key] || 0);
  if (delta > 0) {
    if (info.available - pendingAllocationTotal(pending) <= 0) return;
    pending[key] = current + 1;
  } else {
    if (current <= 0) return;
    pending[key] = current - 1;
    if (pending[key] === 0) delete pending[key];
  }
  renderModal();
}

async function savePendingAllocation(uid) {
  const modal = state.modal;
  if (!modal || modal.kind !== 'general-detail') return;
  const general = generalByUid.get(uid);
  if (!general) return;
  const pending = modal.pending || {};
  const pendingTotal = pendingAllocationTotal(pending);
  if (pendingTotal <= 0) return;
  const merged = { ...(general.allocated_attributes || {}) };
  for (const [key, delta] of Object.entries(pending)) {
    merged[key] = Number(merged[key] || 0) + Number(delta || 0);
  }
  modal.savingPoints = true;
  renderModal();
  try {
    const response = await fetch('/api/general/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uid,
        level: generalLevel(general),
        advancement: generalAdvancement(general),
        allocated_attributes: merged,
        troop_type: general.troop_type || null,
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    applyUpdatedGeneral(payload.general);
    modal.pending = {};
    showToast(`已保存 ${pendingTotal} 点自由属性分配。`, 'success');
  } catch (error) {
    showToast(error.message || '保存加点失败');
  } finally {
    modal.savingPoints = false;
    renderModal();
  }
}


function renderSkillTypeFilter(active, scope) {
  const options = [
    ['ALL', '全部'],
    ['ACTIVE', '主动'],
    ['ASSAULT', '突击'],
    ['PASSIVE', '被动'],
    ['COMMAND', '指挥'],
    ['TROOP', '兵种'],
    ['FORMATION', '阵法'],
  ];
  return `
    <div class="type-filter" role="group" aria-label="战法类型">
      ${options.map(([value, label]) => `
        <button type="button" class="${active === value ? 'is-active' : ''}"
          data-action="${scope === 'picker' ? 'picker-type' : 'library-type'}"
          data-type="${value}">${label}</button>`).join('')}
    </div>`;
}

function generalUsedInTeam(generalUid, team, ignoreSlot) {
  return state.teams[team].some(
    (slot, index) => slot && index !== ignoreSlot
      && slot.general.uid === generalUid
  );
}

function generalNameUsedInTeam(general, team, ignoreSlot) {
  return state.teams[team].some(
    (slot, index) => slot && index !== ignoreSlot
      && slot.general.name === general.name
  );
}

function renderGeneralPickerList() {
  const modal = state.modal;
  if (!modal || !['general', 'team-general'].includes(modal.kind)) return '';
  const teamDraft = modal.kind === 'team-general' ? teamEntryById(modal.teamId) : null;
  const query = String(modal.query || '').trim().toLowerCase();
  const list = state.catalog.generals.filter((general) => {
    // 与武将库一致：隐状态下测试分类不出现在选择列表。
    if (!state.library.showTest && general.group === 'test') return false;
    if (!query) return true;
    return [general.name, general.faction, general.source_title, general.source]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  if (!list.length) return '<p class="picker-empty">没有匹配的武将。</p>';
  // 与武将库一致：按分类分组 + 三角折叠（v4.64）。
  return libraryGroups(list).map((group) => `
    <section class="library-group">
      ${renderLibraryGroupHead('generals', group.id, group.label, `${group.items.length} 名武将`)}
      ${groupCollapsed('generals', group.id) ? '' : `
      <div class="general-picker-grid">
        ${group.items.map((general) => {
          const swapIndex = teamDraft
            ? teamDraft.slots.findIndex((slot, index) => index !== modal.slot
              && slot?.general_uid === general.uid)
            : -1;
          const duplicateUid = teamDraft
            ? false
            : generalUsedInTeam(general.uid, modal.team, modal.replace ? modal.slot : -1);
          const duplicateName = teamDraft
            ? teamDraft.slots.some((slot, index) => index !== modal.slot
              && generalForUid(slot?.general_uid)?.name === general.name)
            : generalNameUsedInTeam(general, modal.team, modal.replace ? modal.slot : -1);
          const disabled = duplicateUid || duplicateName;
          const reason = duplicateUid
            ? '同一武将已上阵'
            : duplicateName ? '同名武将已上阵' : '';
          const swapLabel = swapIndex >= 0 ? '交换' : '';
          return `
            <button type="button" class="picker-general ${disabled ? 'is-disabled' : ''}"
              data-action="pick-general" data-pick-general="${attr(general.uid)}" ${disabled ? 'disabled' : ''}
              title="${attr(reason)}">
              ${portraitHtml(general)}
              <span class="picker-general-copy">
                <strong>${esc(general.name)}</strong>
                <small>${esc(general.faction || '阵营未标注')} · 御 ${general.command_cost == null ? '—' : esc(general.command_cost)}</small>
                <small>${esc(troopLabel(general.troop_type))} · ${esc(general.source_title)}</small>
              </span>
              ${general.name_duplicate_count > 1 ? `<span class="source-tag">${esc(general.source_title)}</span>` : ''}
              ${disabled ? `<span class="picker-disabled">${esc(reason)}</span>` : ''}
              ${!disabled && swapLabel ? `<span class="picker-swap-label">${swapLabel}</span>` : ''}
            </button>`;
        }).join('')}
      </div>`}
    </section>`).join('');
}

const TREASURE_TROOPS = [
  { type: 'CAVALRY', label: '骑' },
  { type: 'SHIELD', label: '盾' },
  { type: 'BOW', label: '弓' },
  { type: 'SPEAR', label: '枪' },
];

function treasureHolders() {
  // 当前已装备兵种宝物的武将，按 `${troop}:${slot}` 索引。
  const holders = {};
  for (const general of state.catalog.generals) {
    if (!general.troop_treasure) continue;
    const slot = general.troop_treasure_slot === 1 ? 1 : 0;
    holders[`${general.troop_treasure}:${slot}`] = general;
  }
  return holders;
}

function treasureDisabledReason(general, troopType) {
  // 不可选原因（逐字文案，2026-11-27 用户确认）：适性缺失 / 适性为 S /
  // 已持有任意兵种宝物。判断一律用基础适性。
  const grade = (general.base_aptitudes || general.aptitudes || {})[troopType];
  const label = troopLabel(troopType);
  if (!grade) return `该武将没有${label}适性，无法提升`;
  if (grade === 'S') return `该武将${label}适性为S，无法提升`;
  if (general.troop_treasure) return '该武将已装备兵种宝物';
  return '';
}

function renderTreasureSlot(slot) {
  const troop = state.modal?.troop;
  if (!troop) return '';
  const holder = treasureHolders()[`${troop}:${slot}`];
  if (holder) {
    return `
      <div class="treasure-slot filled">
        <button type="button" class="treasure-slot-remove"
          data-action="remove-treasure"
          data-treasure-uid="${attr(holder.uid)}"
          title="卸下" aria-label="卸下${attr(holder.name)}的兵种宝物">×</button>
        <button type="button" class="treasure-slot-body"
          data-action="open-treasure-picker" data-treasure-slot="${slot}"
          title="点击更换武将">
          ${portraitHtml(holder, true)}
          <strong>${esc(holder.name)}</strong>
        </button>
      </div>`;
  }
  return `
    <button type="button" class="treasure-slot empty"
      data-action="open-treasure-picker" data-treasure-slot="${slot}">
      <span class="treasure-slot-plus" aria-hidden="true">＋</span>
      <small>点击选择武将</small>
    </button>`;
}

function renderTroopTreasureModal() {
  const troop = state.modal?.troop || null;
  const slots = troop
    ? `<div class="treasure-slots">
        ${renderTreasureSlot(0)}
        ${renderTreasureSlot(1)}
      </div>`
    : '<p class="treasure-hint">选择兵种查看宝物槽位。</p>';
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel treasure-panel" role="dialog" aria-modal="true" aria-label="兵种宝物">
        <header class="modal-head">
          <div>
            <p class="eyebrow">TROOP TREASURE</p>
            <h2>兵种宝物</h2>
            <p>提升武将对应兵种适性一级（最高 S）；每名武将至多持有一件。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="treasure-troops" role="tablist" aria-label="兵种">
          ${TREASURE_TROOPS.map((item) => `
            <button type="button" role="tab" aria-selected="${troop === item.type}"
              class="treasure-troop ${troop === item.type ? 'is-active' : ''}"
              data-action="select-treasure-troop"
              data-treasure-troop="${item.type}">${esc(item.label)}</button>`).join('')}
        </div>
        ${slots}
      </section>
    </div>`;
}

function renderTreasurePickerModal() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'treasure-pick') return '';
  const troop = modal.troop;
  const title = `选择武将 · ${troopLabel(troop)}宝物`;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel treasure-picker-panel" role="dialog" aria-modal="true" aria-label="${attr(title)}">
        <header class="modal-head">
          <div>
            <p class="eyebrow">GENERAL PICKER</p>
            <h2>${esc(title)}</h2>
            <p>装备后该武将${esc(troopLabel(troop))}适性提升一级（最高 S）。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="返回兵种宝物">×</button>
        </header>
        <div class="picker-toolbar">
          <input type="search" class="search-input" placeholder="搜索武将、阵营或来源"
            data-picker-search value="${attr(modal.query || '')}">
        </div>
        <div class="picker-list" id="picker-list">
          ${renderTreasurePickerList()}
        </div>
      </section>
    </div>`;
}

function renderTreasurePickerList() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'treasure-pick') return '';
  const troop = modal.troop;
  const query = String(modal.query || '').trim().toLowerCase();
  // 与武将库同范围：隐状态下测试分类不出现。
  const list = state.catalog.generals.filter((general) => {
    if (!state.library.showTest && general.group === 'test') return false;
    if (!query) return true;
    return [general.name, general.faction, general.source_title, general.source]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  if (!list.length) return '<p class="picker-empty">没有匹配的武将。</p>';
  return `
    <div class="general-picker-grid">
      ${list.map((general) => {
        const grade = (general.base_aptitudes || general.aptitudes || {})[troop];
        const reason = treasureDisabledReason(general, troop);
        return `
          <button type="button" class="picker-general ${reason ? 'is-disabled' : ''}"
            data-action="pick-treasure-general" data-treasure-uid="${attr(general.uid)}"
            ${reason ? 'disabled' : ''} title="${attr(reason)}">
            ${portraitHtml(general)}
            <span class="picker-general-copy">
              <strong>${esc(general.name)}</strong>
              <small>${esc(general.faction || '阵营未标注')} · 御 ${general.command_cost == null ? '—' : esc(general.command_cost)}</small>
              <small>${esc(troopLabel(troop))}适性 ${esc(grade || '—')}</small>
            </span>
            ${general.name_duplicate_count > 1 ? `<span class="source-tag">${esc(general.source_title)}</span>` : ''}
            ${reason ? `<span class="picker-disabled">${esc(reason)}</span>` : ''}
          </button>`;
      }).join('')}
    </div>`;
}

function teamSkillNameClash(team, incomingSkills, exclude) {
  // 同队同名战法检查（v4.55）：返回与传入战法同名的已有战法名；无则 null。
  // 按战法名比对（主库与测试库的同名变体也算同名）；自带与携带都算。
  const existing = collectTeamSkills(team, exclude);
  const incoming = (incomingSkills || []).filter(Boolean);
  for (const { skill } of existing) {
    for (const item of incoming) {
      if (item && item.name === skill.name) return skill.name;
    }
  }
  return null;
}

// v5.22：武将不能携带自己自带战法的拓版（tuo_<母本id> 的母本属于该武将）。
function isOwnTuoSkill(skill, general) {
  if (!skill.id.startsWith('tuo_') || !general) return false;
  if (isSharedTypeSkill(skill)) return false;
  const motherId = skill.id.slice(4);
  if (general.inherent_skill_id === motherId) return true;
  return (general.inherent_skill_options || []).includes(motherId);
}

function skillDisabledReason(skill, team, slotIndex, carriedIndex) {
  const modal = state.modal;
  if (modal && modal.kind === 'skill' && modal.replaceGeneral) {
    // 详情页“携带战法”更换：不绑定队伍槽位，按该武将的默认携带校验。
    const general = generalByUid.get(modal.generalUid);
    if (!general) return '武将不存在';
    if (skill.id === general.inherent_skill_id) return '已作为自带战法';
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
      return '武将自带战法不可携带';
    }
    if (isOwnTuoSkill(skill, general)) return '自己的拓印战法不可携带';
    const otherIds = (general.carried_skill_ids || []).filter(
      (_, index) => index !== carriedIndex
    );
    if (otherIds.includes(skill.id)) return '已装备在另一槽';
    return '';
  }
  const slot = state.teams[team][slotIndex];
  if (!slot) return '武将不存在';
  const general = slot.general;
  if (skill.id === general.inherent_skill_id) return '已作为自带战法';
  if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
    return '武将自带战法不可携带';
  }
  if (isOwnTuoSkill(skill, general)) return '自己的拓印战法不可携带';
  const otherUids = (slot.carried || []).filter(
    (_, index) => index !== carriedIndex
  );
  if (otherUids.map((uid) => skillForUid(uid)?.id).includes(skill.id)) {
    return '已装备在另一槽';
  }
  // 同队同名战法（v4.55）：同队其他人已有同名战法时置灰。
  const nameClash = teamSkillNameClash(
    team, [skill], { slotIndex, carriedIndex }
  );
  if (nameClash) return '同队已有同名战法';
  // 兵种不适用不再禁用：点击后进入“切换兵种”确认流程
  //（不适用提示仍显示在槽位的 warning 标记上）。
  return '';
}

function renderSkillPickerList() {
  const modal = state.modal;
  if (!modal || !['skill', 'team-skill'].includes(modal.kind)) return '';
  const query = String(modal.query || '').trim().toLowerCase();
  const type = modal.type || 'ALL';
  const list = allSkills().filter((skill) => {
    // 自带战法不能装在携带位，选择器直接不显示
    // （兵种/阵法战法除外：可被任意武将携带，见 isSharedTypeSkill）。
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
      return false;
    }
    // 与战法库一致：隐状态下测试分类不出现在选择列表。
    if (!state.library.showTest && skill.group === 'test') return false;
    if (type !== 'ALL' && skill.type !== type) return false;
    if (!query) return true;
    return [
      skill.name,
      skill.id,
      skill.description,
      skill.source_title,
      skill.type_label,
      skillTagText(skill),
    ]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  if (!list.length) return '<p class="picker-empty">没有匹配的战法。</p>';
  // 与战法库一致：按分类分组 + 三角折叠（v4.64）。
  return libraryGroups(list).map((group) => `
    <section class="library-group">
      ${renderLibraryGroupHead('skills', group.id, group.label, `${group.items.length} 个战法`)}
      ${groupCollapsed('skills', group.id) ? '' : `
      <div class="skill-picker-list">
        ${group.items.map((skill) => {
          const reason = modal.kind === 'team-skill'
            ? teamConfigSkillDisabledReason(skill, modal)
            : modal.replaceGeneral
              ? skillDisabledReason(skill, null, null, modal.carried)
              : skillDisabledReason(skill, modal.team, modal.slot, modal.carried);
          const disabled = Boolean(reason);
          return `
            <button type="button" class="picker-skill ${disabled ? 'is-disabled' : ''}"
              data-action="pick-skill" data-pick-skill="${attr(skill.uid)}" ${disabled ? 'disabled' : ''}>
              <span class="picker-skill-name">
                <strong>${esc(skill.name)}</strong>
                <small>${esc(skill.id)} · ${esc(skill.source_title)}</small>
              </span>
              <span class="type-chip type-${skill.type.toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
              <span class="rate">${percent(skill.activation_chance)}</span>
              <span class="picker-skill-desc">${esc(skill.description || '无')}</span>
              ${reason ? `<span class="picker-disabled">${esc(reason)}</span>` : ''}
            </button>`;
        }).join('')}
      </div>`}
    </section>`).join('');
}

function updatePickerList() {
  const list = document.getElementById('picker-list');
  if (!list || !state.modal) return;
  if (state.modal.kind === 'equip-pick') {
    list.innerHTML = renderEquipPickList();
    return;
  }
  if (state.modal.kind === 'equip-item-pick') {
    list.innerHTML = renderEquipItemPickList();
    return;
  }
  list.innerHTML = ['general', 'team-general'].includes(state.modal.kind)
    ? renderGeneralPickerList()
    : state.modal.kind === 'treasure-pick'
      ? renderTreasurePickerList()
      : state.modal.kind === 'tuo-picker'
        ? renderTuoPickerList()
        : renderSkillPickerList();
}

function skillRequiredTroop(skill) {
  // 战法要求的兵种（TROOP=required_troop_type；FORMATION=第一个适用兵种）。

  if (!skill) return null;
  if (skill.type === 'TROOP') return skill.requires_troop_type || null;
  if (skill.type === 'FORMATION') {
    const applicable = skill.applicable_troop_types || [];
    return applicable.length ? applicable[0] : null;
  }
  return null;
}

function troopMismatchFor(skill, troopType) {
  // 返回战法与兵种不适用时的要求兵种；适用返回 null。

  if (!skill) return null;
  const required = skillRequiredTroop(skill);
  if (!required) return null;
  if (skill.type === 'TROOP') {
    return troopType === required ? null : required;
  }
  const applicable = skill.applicable_troop_types || [];
  if (!applicable.length) return null;
  return applicable.includes(troopType) ? null : required;
}

function collectTeamSkills(team, exclude) {
  // 收集队伍全部战法；exclude={slotIndex,carriedIndex} 跳过被替换的携带槽。

  const result = [];
  state.teams[team].forEach((slot, index) => {
    if (!slot) return;
    const inherent = skillForUid(slot.general.inherent_skill_uid)
      || skillForId(slot.general.inherent_skill_id);
    if (inherent) {
      result.push({ skill: inherent, slotIndex: index, carriedIndex: -1 });
    }
    (slot.carried || []).forEach((uid, ci) => {
      if (exclude && exclude.slotIndex === index && exclude.carriedIndex === ci) {
        return;
      }
      const skill = skillByUid.get(uid);
      if (skill) result.push({ skill, slotIndex: index, carriedIndex: ci });
    });
  });
  return result;
}

function teamTypeConflict(team, incomingSkills, exclude) {
  // 阵法/兵种唯一检查。返回冲突提示文案；无冲突返回 null。

  const existing = collectTeamSkills(team, exclude);
  const count = (skills, type) => skills.filter((s) => s.type === type).length;
  const incoming = incomingSkills.filter(Boolean);
  const label = { FORMATION: '阵法', TROOP: '兵种' };
  for (const type of ['FORMATION', 'TROOP']) {
    const own = count(incoming, type);
    if (own >= 2) {
      const name = incoming.find((s) => s.type === type)?.name || '';
      return `${label[type]}唯一：【${name}】等多个${label[type]}战法不能同时装备`;
    }
    if (own === 1) {
      const incomingSkill = incoming.find((s) => s.type === type);
      const clash = existing.find(({ skill }) => skill.type === type);
      if (clash) {
        return `${label[type]}唯一：队伍已装备${label[type]}战法【${clash.skill.name}】，无法再装备【${incomingSkill.name}】`;
      }
    }
  }
  return null;
}

function generalOwnTypeConflict(general, incomingSkill, carriedIndex) {
  // 详情页：新战法与武将自身其他战法的阵法/兵种唯一检查。

  if (!incomingSkill) return null;
  const own = [];
  const inherent = skillForUid(general.inherent_skill_uid)
    || skillForId(general.inherent_skill_id);
  if (inherent) own.push(inherent);
  (general.carried_skill_ids || []).forEach((id, index) => {
    if (index === carriedIndex) return;
    const skill = skillForId(id);
    if (skill) own.push(skill);
  });
  const label = { FORMATION: '阵法', TROOP: '兵种' };
  const type = incomingSkill.type;
  if ((type === 'FORMATION' || type === 'TROOP')
    && own.some((skill) => skill.type === type)) {
    const clash = own.find((skill) => skill.type === type);
    return `${label[type]}唯一：【${general.name}】已装备${label[type]}战法【${clash.name}】，无法再携带【${incomingSkill.name}】`;
  }
  return null;
}

function openTroopSwitchConfirm(message, pending) {
  state.modal = {
    kind: 'confirm-troop',
    message,
    pending,
  };
  renderModal();
}

function renderConfirmTroopModal() {
  const modal = state.modal;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel confirm-panel" role="dialog" aria-modal="true" aria-label="切换兵种">
        <header class="modal-head">
          <div>
            <p class="eyebrow">TROOP SWITCH</p>
            <h2>兵种切换确认</h2>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <p class="confirm-message">${esc(modal.message)}</p>
        <div class="confirm-actions">
          <button type="button" class="btn" data-action="confirm-troop-switch">是，切换兵种</button>
          <button type="button" class="btn ghost" data-action="close-modal">取消</button>
        </div>
      </section>
    </div>`;
}

function chooseGeneral(uid) {
  const modal = state.modal;
  if (modal?.kind === 'team-general') {
    chooseTeamConfigGeneral(uid);
    return;
  }
  const general = generalForUid(uid);
  if (!modal || modal.kind !== 'general' || !general) return;
  const team = modal.team;
  const slotIndex = modal.slot;
  const targetSlot = state.teams[team][slotIndex];
  if (targetSlot && targetSlot.general.uid === uid && !modal.replace) {
    closeModal();
    return;
  }
  const carried = [];
  for (const skillUid of general.carried_skill_uids || []) {
    const skill = skillByUid.get(skillUid);
    if (!skill) continue;
    if (skill.id === general.inherent_skill_id) continue;
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) continue;
    if (!carried.includes(skillUid)) carried.push(skillUid);
    if (carried.length === 2) break;
  }
  while (carried.length < 2) carried.push(null);
  // 冲突检测：该武将的全部战法（自带 + 携带）与当前队伍。
  const inherentSkill = skillForUid(general.inherent_skill_uid)
    || skillForId(general.inherent_skill_id);
  const incomingSkills = [
    inherentSkill,
    ...carried.map((skillUid) => skillByUid.get(skillUid)),
  ].filter(Boolean);
  const conflict = teamTypeConflict(team, incomingSkills, null);
  if (conflict) {
    showToast(conflict);
    return;
  }
  // 同队同名战法（v4.55）：新武将的自带+携带与队内已有战法按名比对。
  const nameClash = teamSkillNameClash(team, incomingSkills, null);
  if (nameClash) {
    showToast(`同队不能携带同名战法：【${nameClash}】`);
    return;
  }
  // 兵种适用检查：以队伍当前兵种为准。
  const intendedTroop = state.teamTroopType[team] || general.troop_type || null;
  for (const skill of incomingSkills) {
    const required = troopMismatchFor(skill, intendedTroop);
    if (required) {
      openTroopSwitchConfirm(
        `战法【${skill.name}】要求兵种为${troopLabel(required)}，是否将队伍兵种切换为${troopLabel(required)}？`,
        { type: 'add-general', uid, slotIndex, team, troop: required },
      );
      return;
    }
  }
  applyAddGeneral(team, slotIndex, uid, null);
}

function applyAddGeneral(team, slotIndex, uid, troopOverride) {
  const modal = state.modal;
  const general = generalForUid(uid);
  if (!general) return;
  const carried = [];
  for (const skillUid of general.carried_skill_uids || []) {
    const skill = skillByUid.get(skillUid);
    if (!skill) continue;
    if (skill.id === general.inherent_skill_id) continue;
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) continue;
    if (!carried.includes(skillUid)) carried.push(skillUid);
    if (carried.length === 2) break;
  }
  while (carried.length < 2) carried.push(null);
  if (troopOverride) {
    // 用户确认切换队伍兵种：同步到全队。
    setTeamTroopType(team, troopOverride);
  }
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  state.teams[team][slotIndex] = {
    general,
    inherentSkillUid: null,   // v4.74：新上场的武将用默认自带
    troops: Math.min(Number(general.troops || 1000), maxTroops),
    level: generalLevel(general),
    troopType: troopOverride || state.teamTroopType[team]
      || general.troop_type || null,
    carried,
  };
  state.editingTroopNumber = null;
  state.openTroopMenu = null;
  closeModal();
  render();
}

async function chooseSkill(uid) {
  const modal = state.modal;
  if (modal?.kind === 'team-skill') {
    await chooseTeamConfigSkill(uid);
    return;
  }
  if (!modal || modal.kind !== 'skill') return;
  if (modal.replaceGeneral) {
    // 详情页“携带战法”更换：写回武将的默认携带（data/generals）。
    const general = generalByUid.get(modal.generalUid);
    if (!general) return;
    // picker 传入的是战法 uid，落库需要战法 id。
    const skill = skillByUid.get(uid);
    const skillId = skill?.id || uid;
    // 冲突检测：与武将自身其他战法的阵法/兵种唯一。
    const conflict = generalOwnTypeConflict(general, skill, modal.carried);
    if (conflict) {
      showToast(conflict);
      return;
    }
    // 兵种适用检查：以武将当前兵种为准。
    const required = troopMismatchFor(skill, general.troop_type || null);
    if (required) {
      openTroopSwitchConfirm(
        `战法【${skill.name}】要求兵种为${troopLabel(required)}，是否将【${general.name}】的兵种切换为${troopLabel(required)}？`,
        {
          type: 'replace-carried',
          generalUid: general.uid,
          carriedIndex: modal.carried,
          skillId,
          troop: required,
        },
      );
      return;
    }
    await applyReplaceCarried(general.uid, modal.carried, skillId, null);
    return;
  }
  const slot = state.teams[modal.team][modal.slot];
  if (!slot) return;
  const skill = skillByUid.get(uid);
  // 冲突检测：阵法/兵种唯一（排除被替换的携带槽）。
  const conflict = teamTypeConflict(
    modal.team, skill ? [skill] : [], {
      slotIndex: modal.slot, carriedIndex: modal.carried,
    },
  );
  if (conflict) {
    showToast(conflict);
    return;
  }
  // 同队同名战法（v4.55）：排除被替换的携带槽后按名比对。
  const nameClash = teamSkillNameClash(
    modal.team, skill ? [skill] : [], {
      slotIndex: modal.slot, carriedIndex: modal.carried,
    },
  );
  if (nameClash) {
    showToast(`同队不能携带同名战法：【${nameClash}】`);
    return;
  }
  // 兵种适用检查：以该槽位当前兵种为准。
  const troopType = slot.troopType || slot.general.troop_type || null;
  const required = troopMismatchFor(skill, troopType);
  if (required) {
    const scope = skill?.type === 'TROOP' ? '队伍兵种' : '该武将的兵种';
    openTroopSwitchConfirm(
      `战法【${skill.name}】要求兵种为${troopLabel(required)}，是否将${scope}切换为${troopLabel(required)}？`,
      {
        type: 'pick-skill',
        team: modal.team,
        slotIndex: modal.slot,
        carriedIndex: modal.carried,
        uid,
        troop: required,
      },
    );
    return;
  }
  applyPickSkill(modal.team, modal.slot, modal.carried, uid, null);
}

async function applyReplaceCarried(
  generalUid, carriedIndex, skillId, troopOverride
) {
  const general = generalByUid.get(generalUid);
  if (!general) return;
  try {
    if (troopOverride) {
      // 用户确认切换兵种：先持久化武将兵种。
      general.troop_type = troopOverride;
      await fetch('/api/general/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          uid: generalUid,
          level: generalLevel(general),
          advancement: generalAdvancement(general),
          allocated_attributes: general.allocated_attributes || {},
          troop_type: troopOverride,
        }),
      });
    }
    const carried = [...(general.carried_skill_ids || [])];
    while (carried.length < 2) carried.push(null);
    carried[carriedIndex] = skillId;
    const response = await fetch('/api/general/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uid: generalUid,
        carried_skills: carried.filter(Boolean),
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    applyUpdatedGeneral(payload.general);
    // 保持详情弹窗打开并回到详情页。
    state.modal = {
      kind: 'general-detail',
      uid: generalUid,
      tab: 'detail',
      pending: {},
    };
    renderModal();
    showToast('携带战法已更新。', 'success');
  } catch (error) {
    showToast(error.message || '保存失败');
  }
}

function applyPickSkill(team, slotIndex, carriedIndex, uid, troopOverride) {
  const slot = state.teams[team][slotIndex];
  if (!slot) return;
  if (troopOverride) {
    const skill = skillByUid.get(uid);
    if (skill?.type === 'TROOP') {
      // 兵种战法要求全队一致：切换队伍兵种。
      setTeamTroopType(team, troopOverride);
    } else {
      slot.troopType = troopOverride;
    }
  }
  slot.carried[carriedIndex] = uid;
  closeModal();
  render();
}

function removeGeneral(team, slotIndex) {
  // 移除武将不改变队内位置：该位置清空，其余武将保持原槽位。
  state.teams[team][slotIndex] = null;
  state.editingTroopNumber = null;
  state.openTroopMenu = null;
  state.openSkillMenu = null;
  state.openForceMenu = null;
  render();
}

function clearTeam(team) {
  if (!state.teams[team]) return;
  state.teams[team] = [null, null, null];
  state.teamTroopType[team] = null;
  state.editingTroopNumber = null;
  state.openTroopMenu = null;
  state.openSkillMenu = null;
  state.openForceMenu = null;
  state.openTeamActions = null;
  render();
  showToast(`${team} 队已全部下阵。`, 'success');
}

function setTeamTroopType(team, value) {
  state.teamTroopType[team] = value === 'DEFAULT' ? null : value;
  state.teams[team].forEach((slot) => {
    if (!slot) return;
    slot.troopType = value === 'DEFAULT'
      ? (slot.general.troop_type || null)
      : value;
  });
  state.openTroopMenu = null;
  render();
}

function updateTroop(team, slotIndex, rawValue) {
  const slot = state.teams[team][slotIndex];
  if (!slot) return;
  if (afterBattle()) return; // v4.94：战后兵力只读（正常入口已禁用，双保险）
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const numeric = Number(rawValue);
  if (!Number.isFinite(numeric)) return;
  const value = clamp(Math.round(numeric), 1, maxTroops);
  slot.troops = value;
  const card = document.querySelector(
    `.general-card[data-team="${team}"][data-slot="${slotIndex}"]`
  );
  if (card) {
    const label = card.querySelector('.troop-value b');
    const range = card.querySelector('[data-troop-range]');
    const inline = card.querySelector('[data-troop-inline]');
    const percent = clamp((value / maxTroops) * 100, 0, 100);
    if (label) label.textContent = formatNumber(value);
    if (range) {
      if (Number(range.value) !== value) range.value = String(value);
      range.style.setProperty('--troop-percent', `${percent}%`);
    }
    if (inline && document.activeElement !== inline) inline.value = String(value);
  }
  // 不整页 render，保持滑条拖动与数字输入焦点。
  updateForceBarDom();
}

function beginTroopNumberEdit(team, slotIndex) {
  const slot = state.teams[team][slotIndex];
  if (!slot || afterBattle()) return;
  const key = `${team}:${slotIndex}`;
  state.editingTroopNumber = key;
  state.openTroopMenu = null;
  state.openSkillMenu = null;
  state.openForceMenu = null;
  render();
  const input = document.querySelector(
    `[data-troop-inline][data-team="${team}"][data-slot="${slotIndex}"]`
  );
  if (!input) return;
  input.value = String(slot.troops);
  input.focus();
  input.select();
}

function finishTroopNumberEdit(input, commit, restoreFocus = false) {
  const team = input.dataset.team;
  const slotIndex = Number(input.dataset.slot);
  const key = `${team}:${slotIndex}`;
  if (state.editingTroopNumber !== key) return;
  const slot = state.teams[team][slotIndex];
  const card = input.closest('.general-card');
  const valueButton = card?.querySelector('[data-action="edit-troop-number"]');
  state.editingTroopNumber = null;

  const raw = input.value.trim();
  const numeric = Number(raw);
  if (commit && raw && Number.isFinite(numeric)) {
    updateTroop(team, slotIndex, numeric);
  } else if (commit && (!raw || !Number.isFinite(numeric))) {
    showToast('兵力请输入有效的数字。');
  }

  input.value = String(slot?.troops || 1);
  input.classList.add('is-hidden');
  valueButton?.classList.remove('is-hidden');
  if (restoreFocus) valueButton?.focus({ preventScroll: true });
}

function updateForceBarDom() {
  const wrap = document.querySelector('.force-bar-wrap');
  if (!wrap) return;
  const aTroops = teamTroops('A');
  const bTroops = teamTroops('B');
  // v4.95：与 renderForceBar 同一口径——每侧按「该队兵力 ÷ 满编兵力」填充。
  const aFill = forceFillPercent(aTroops, teamTroopCapacity('A'));
  const bFill = forceFillPercent(bTroops, teamTroopCapacity('B'));
  const sideA = wrap.querySelector('.force-side.side-a');
  const sideB = wrap.querySelector('.force-side.side-b');
  if (sideA) {
    const fill = sideA.querySelector('.force-fill');
    const num = sideA.querySelector('.force-num');
    if (fill) fill.style.width = `${aFill}%`;
    if (num) num.childNodes[0].nodeValue = formatNumber(aTroops);
  }
  if (sideB) {
    const fill = sideB.querySelector('.force-fill');
    const num = sideB.querySelector('.force-num');
    if (fill) fill.style.width = `${bFill}%`;
    if (num) num.childNodes[0].nodeValue = formatNumber(bTroops);
  }
}

// v5.32：把一场战斗的单位统计累计进 sums（多次对战求平均用）。
// 口径：损失 = max(0, max_troops - final_troops)；伤兵 = wounded_troops。
function accumulateBattleSums(sums, battleResult) {
  const units = (battleResult && battleResult.stats && battleResult.stats.units) || {};
  for (const unitId of Object.keys(units)) {
    const unit = units[unitId] || {};
    const bucket = sums[unitId] || (sums[unitId] = {
      normal_attack_damage: 0,
      skill_damage: 0,
      recovery_dealt: 0,
      loss: 0,
      wounded: 0,
    });
    bucket.normal_attack_damage += Number(unit.normal_attack_damage || 0);
    bucket.skill_damage += Number(unit.skill_damage || 0);
    bucket.recovery_dealt += Number(unit.recovery_dealt || 0);
    bucket.loss += Math.max(0, Number(unit.max_troops || 0) - Number(unit.final_troops || 0));
    bucket.wounded += Number(unit.wounded_troops || 0);
  }
}

async function runBattle() {
  if (state.loading) return;
  const readiness = battleReadiness();
  if (!readiness.ok) {
    showToast(readiness.reason);
    return;
  }
  // v5.32：种子解析之前先解析对战次数——留空按 1；仅做 1–10000 整数
  // 防误输入校验（输入框本身允许任意键入）。
  const countInput = document.querySelector('[data-count-input]');
  const countRaw = String((countInput && countInput.value) ?? state.battleCount ?? '').trim();
  let battleCount = 1;
  if (!countRaw) {
    state.battleCount = '1';
  } else {
    battleCount = Number(countRaw);
    if (!Number.isInteger(battleCount) || battleCount < 1 || battleCount > 10000) {
      showToast('对战次数必须是 1–10000 的整数。');
      return;
    }
    state.battleCount = String(battleCount);
  }
  const seedInput = document.querySelector('[data-seed-input]');
  let seed = null;
  if (seedInput && seedInput.value.trim()) {
    seed = Number(seedInput.value);
    if (!Number.isInteger(seed) || seed < 0) {
      showToast('随机种子必须是非负整数。');
      return;
    }
    state.battleSeed = String(seed);
  } else {
    seed = Math.floor(Math.random() * 1_000_000_000);
    state.battleSeed = String(seed);
  }
  const payload = {
    max_rounds: Number(state.catalog.meta.max_rounds || 8),
    seed,
    teams: ['A', 'B'].map((team) => ({
      generals: selectedSlots(team).map((slot) => ({
        uid: slot.general.uid,
        troops: Number(slot.troops),
        level: Number(slot.level || generalLevel(slot.general)),
        troop_type: slot.troopType || slot.general.troop_type || null,
        carried_skill_uids: (slot.carried || []).filter(Boolean),
        inherent_skill_uid: slot.inherentSkillUid || null,
      })),
    })),
  };
  state.loading = true;
  state.modal = null;
  state.openCountMenu = false;
  state.battleProgress = { done: 0, total: battleCount };
  render();
  // v5.32：多次对战逐场请求（第 i 场种子 = 基础种子 + i），按单位累计
  // 各项统计与胜负；任一场失败走统一 catch（丢弃已累计数据）。
  const sums = {};
  const wins = { A: 0, B: 0 };
  let draws = 0;
  let result = null;
  try {
    for (let index = 0; index < battleCount; index += 1) {
      const response = await fetch('/api/battle', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...payload, seed: seed + index }),
      });
      result = await response.json();
      if (!response.ok || !result.ok) {
        // 后端代码更新后旧进程仍在运行时，接口会带 stale 标记与重启提示
        // （提示文本已并入 error，会随 toast 显示）。
        throw new Error(result.error || `HTTP ${response.status}`);
      }
      accumulateBattleSums(sums, result.result);
      const winner = result.result && result.result.winner_team_id;
      if (winner === 'A') wins.A += 1;
      else if (winner === 'B') wins.B += 1;
      else draws += 1;
      state.battleProgress.done = index + 1;
      if (index < battleCount - 1) render();
    }
    state.result = result.result;
    state.resultSeed = result.seed;
    state.resultTab = 'summary';
    // v4.94：战后保留结果（布阵页兵力条/剩余兵力/战法统计刷新），
    // 弹窗开合由 reportOpen 控制；阵容指纹变化时整组失效。
    state.resultFingerprint = lineupFingerprint();
    state.reportOpen = true;
    // v5.32：多次对战额外保留 N 场累计与胜负，弹窗默认平均统计；
    // 单场保持原行为（无批次数据，默认战报详情）。
    state.resultBatch = battleCount > 1
      ? { count: battleCount, wins, draws, units: sums }
      : null;
    state.resultView = battleCount > 1 ? 'avg' : 'report';
    state.battleProgress = null;
    state.openForceMenu = null;
    state.openTroopMenu = null;
    state.openSkillMenu = null;
    state.editingTroopNumber = null;
    state.loading = false;
    render();
  } catch (error) {
    state.loading = false;
    state.battleProgress = null;
    render();
    showToast(error.message || '对战失败');
  }
}

function libraryGroups(items) {
  const metaGroups = (state.catalog && state.catalog.meta && state.catalog.meta.groups) || [];
  const order = metaGroups.map((group) => group.id);
  const labels = new Map(metaGroups.map((group) => [group.id, group.label]));
  const buckets = new Map();
  items.forEach((item) => {
    const id = item.group || 'main';
    if (!buckets.has(id)) buckets.set(id, []);
    buckets.get(id).push(item);
  });
  const ids = [...buckets.keys()].sort((left, right) => {
    const leftIndex = order.indexOf(left);
    const rightIndex = order.indexOf(right);
    return (leftIndex < 0 ? 99 : leftIndex) - (rightIndex < 0 ? 99 : rightIndex);
  });
  return ids.map((id) => ({
    id,
    label: labels.get(id) || buckets.get(id)[0].group_label || id,
    items: buckets.get(id),
  }));
}

function renderLibraryGroupHead(scope, groupId, label, countText) {
  const collapsed = groupCollapsed(scope, groupId);
  return `
    <header class="library-group-head is-collapsible ${collapsed ? 'is-collapsed' : ''}"
      data-action="toggle-library-group" data-scope="${attr(scope)}" data-group="${attr(groupId)}"
      title="点击展开/收起该分类" aria-expanded="${collapsed ? 'false' : 'true'}">
      <span class="group-triangle" aria-hidden="true"></span>
      <h2>${esc(label)}</h2>
      <span>${esc(countText)}</span>
    </header>`;
}

// ---------- 共享队伍配置 / 快捷上阵 ----------

function cloneTeamValue(value) {
  return JSON.parse(JSON.stringify(value));
}

function normalizeTeamName(value) {
  return String(value || '').normalize('NFKC').trim().toLocaleLowerCase();
}

function teamEntryById(teamId) {
  return state.teamCatalog.find((entry) => entry.team_id === teamId) || null;
}

function teamEntryReady(entry) {
  return Boolean(entry && Array.isArray(entry.slots) && entry.slots.length === 3
    && entry.slots.every((slot) => slot && slot.general_uid));
}

function defaultCarriedForGeneral(general) {
  const carried = [];
  for (const skillUid of general.carried_skill_uids || []) {
    const skill = skillByUid.get(skillUid);
    if (!skill) continue;
    if (skill.id === general.inherent_skill_id) continue;
    if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) continue;
    if (!carried.includes(skillUid)) carried.push(skillUid);
    if (carried.length === 2) break;
  }
  while (carried.length < 2) carried.push(null);
  return carried;
}

function newTeamConfigSlot(general, entry) {
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  return {
    general_uid: general.uid,
    troops: clamp(Math.round(Number(general.troops || 1000)), 1, maxTroops),
    troop_type: entry?.team_troop_type || general.troop_type || null,
    inherent_skill_uid: null,
    carried_skill_uids: defaultCarriedForGeneral(general),
  };
}

function teamApiPayload(entry) {
  return {
    team_id: entry.team_id,
    name: String(entry.name || '').trim(),
    team_troop_type: entry.team_troop_type || null,
    slots: (entry.slots || [null, null, null]).map((slot) => slot ? {
      general_uid: slot.general_uid,
      troops: Number(slot.troops),
      troop_type: slot.troop_type || null,
      inherent_skill_uid: slot.inherent_skill_uid || null,
      carried_skill_uids: [...(slot.carried_skill_uids || [null, null])],
    } : null),
  };
}

async function teamRequest(path, body) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const payload = await response.json();
  if (!response.ok || !payload.ok) {
    throw new Error(payload.error || `HTTP ${response.status}`);
  }
  return payload;
}

async function persistTeamEntry(entry, successMessage = '') {
  if (state.teamSaving) return null;
  const previous = cloneTeamValue(state.teamCatalog);
  const next = cloneTeamValue(entry);
  const index = state.teamCatalog.findIndex((item) => item.team_id === next.team_id);
  if (index >= 0) state.teamCatalog[index] = next;
  else state.teamCatalog.push(next);
  state.teamSaving = true;
  state.modal = { kind: 'team-config', troopMenu: null, saving: true };
  renderModal();
  try {
    const payload = await teamRequest('/api/teams', {
      action: 'update',
      team: teamApiPayload(next),
    });
    state.teamCatalog = payload.teams || [];
    state.modal = { kind: 'team-config', troopMenu: null };
    renderModal();
    if (successMessage) showToast(successMessage, 'success');
    return payload.team;
  } catch (error) {
    state.teamCatalog = previous;
    state.modal = { kind: 'team-config', troopMenu: null };
    renderModal();
    showToast(error.message || '队伍保存失败');
    return null;
  } finally {
    state.teamSaving = false;
    if (state.modal?.kind === 'team-config') {
      state.modal.saving = false;
      renderModal();
    }
  }
}

function openTeamNameModal(teamId = null) {
  const entry = teamId ? teamEntryById(teamId) : null;
  state.modal = {
    kind: 'team-name',
    teamId,
    name: entry?.name || '',
    returnTo: { kind: 'team-config', troopMenu: null },
  };
  renderModal();
  window.setTimeout(() => document.querySelector('[data-team-name-input]')?.focus(), 0);
}

async function confirmTeamName() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'team-name' || state.teamSaving) return;
  const name = String(modal.name || '').trim();
  if (!name) {
    showToast('请给队伍命名。');
    return;
  }
  const normalized = normalizeTeamName(name);
  const duplicate = state.teamCatalog.some((entry) => entry.team_id !== modal.teamId
    && normalizeTeamName(entry.name) === normalized);
  if (duplicate) {
    showToast('队伍名称已存在，请使用其他名称。');
    return;
  }
  if (modal.teamId) {
    const entry = cloneTeamValue(teamEntryById(modal.teamId));
    if (!entry) return;
    entry.name = name;
    await persistTeamEntry(entry, '队伍名称已保存。');
    return;
  }
  state.teamSaving = true;
  modal.busy = true;
  renderModal();
  try {
    const payload = await teamRequest('/api/teams', { action: 'create', name });
    state.teamCatalog = payload.teams || [];
    state.modal = { kind: 'team-config', troopMenu: null };
    renderModal();
    showToast('队伍草稿已创建，请配置 3 名武将。', 'success');
  } catch (error) {
    modal.busy = false;
    showToast(error.message || '创建队伍失败');
  } finally {
    state.teamSaving = false;
    if (state.modal === modal) {
      modal.busy = false;
      renderModal();
    } else if (state.modal?.kind === 'team-config') {
      state.modal.saving = false;
      renderModal();
    }
  }
}

function openTeamGeneralPicker(teamId, slotIndex) {
  state.modal = {
    kind: 'team-general',
    teamId,
    slot: Number(slotIndex),
    query: '',
    returnTo: { kind: 'team-config', troopMenu: null },
  };
  renderModal();
}

async function chooseTeamConfigGeneral(uid) {
  const modal = state.modal;
  const general = generalForUid(uid);
  const entry = cloneTeamValue(teamEntryById(modal?.teamId));
  if (!general || !entry) return;
  const existingIndex = entry.slots.findIndex((slot, index) => index !== modal.slot
    && slot?.general_uid === uid);
  const duplicate = entry.slots.some((slot, index) => index !== modal.slot && slot
    && slot.general_uid !== uid && generalForUid(slot.general_uid)?.name === general.name);
  if (duplicate) {
    showToast('同一队伍不能使用重复或同名武将。');
    return;
  }
  if (existingIndex >= 0) {
    // 同 UID 已存在于另一槽：与当前槽交换，避免复制出重复武将。
    const previous = entry.slots[modal.slot];
    entry.slots[existingIndex] = previous;
    entry.slots[modal.slot] = newTeamConfigSlot(general, entry);
    await persistTeamEntry(entry, `已交换 ${general.name} 的位置。`);
    return;
  }
  entry.slots[modal.slot] = newTeamConfigSlot(general, entry);
  await persistTeamEntry(entry, `${general.name}已加入队伍。`);
}

function openTeamSkillPicker(teamId, slotIndex, carriedIndex) {
  state.modal = {
    kind: 'team-skill',
    teamId,
    slot: Number(slotIndex),
    carried: Number(carriedIndex),
    query: '',
    type: 'ALL',
    returnTo: { kind: 'team-config', troopMenu: null },
  };
  renderModal();
}

async function chooseTeamConfigSkill(uid) {
  const modal = state.modal;
  const entry = cloneTeamValue(teamEntryById(modal?.teamId));
  const slot = entry?.slots?.[modal.slot];
  const skill = skillForUid(uid);
  if (!entry || !slot || !skill) return;
  slot.carried_skill_uids = [...(slot.carried_skill_uids || [null, null])];
  slot.carried_skill_uids[modal.carried] = uid;
  await persistTeamEntry(entry, `已装备【${skill.name}】。`);
}

async function clearTeamConfigSkill() {
  const modal = state.modal;
  const entry = cloneTeamValue(teamEntryById(modal?.teamId));
  const slot = entry?.slots?.[modal.slot];
  if (!slot) return;
  slot.carried_skill_uids = [...(slot.carried_skill_uids || [null, null])];
  slot.carried_skill_uids[modal.carried] = null;
  await persistTeamEntry(entry, '携带战法已卸下。');
}

function openTeamInherentPicker(teamId, slotIndex) {
  const slot = teamEntryById(teamId)?.slots?.[slotIndex];
  const general = slot ? generalForUid(slot.general_uid) : null;
  if (!general) return;
  state.modal = {
    kind: 'inherent',
    generalUid: general.uid,
    teamConfigId: teamId,
    slotIndex: Number(slotIndex),
    query: '',
    returnTo: { kind: 'team-config', troopMenu: null },
  };
  renderModal();
}

function teamConfigSkillDisabledReason(skill, modal) {
  const entry = teamEntryById(modal.teamId);
  const slot = entry?.slots?.[modal.slot];
  const general = slot ? generalForUid(slot.general_uid) : null;
  if (!general) return '武将不存在';
  if (skill.id === general.inherent_skill_id) return '已作为自带战法';
  if (inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
    return '武将自带战法不可携带';
  }
  const otherUids = (slot.carried_skill_uids || []).filter(
    (_, index) => index !== modal.carried
  );
  if (otherUids.map((uid) => skillForUid(uid)?.id).includes(skill.id)) {
    return '已装备在另一槽';
  }
  const selectedName = skill.name;
  for (const [index, other] of entry.slots.entries()) {
    if (!other) continue;
    if (index === modal.slot) continue;
    const otherGeneral = generalForUid(other.general_uid);
    const inherent = skillForUid(other.inherent_skill_uid)
      || skillForUid(otherGeneral?.inherent_skill_uid)
      || skillForId(otherGeneral?.inherent_skill_id);
    if (inherent?.name === selectedName) return '同队已有同名战法';
    if ((other.carried_skill_uids || []).some(
      (uid) => skillForUid(uid)?.name === selectedName
    )) return '同队已有同名战法';
  }
  return '';
}

function teamConfigSkillButton(entry, slot, slotIndex, carriedIndex) {
  const general = generalForUid(slot.general_uid);
  const isInherent = carriedIndex < 0;
  const skill = isInherent
    ? (skillForUid(slot.inherent_skill_uid)
      || skillForUid(general?.inherent_skill_uid)
      || skillForId(general?.inherent_skill_id))
    : skillForUid(slot.carried_skill_uids?.[carriedIndex]);
  const action = isInherent ? 'team-config-pick-inherent' : 'team-config-pick-skill';
  const label = isInherent ? '自' : '带';
  return `
    <button type="button" class="team-config-skill ${skill ? '' : 'is-empty'}"
      data-action="${action}" data-team-id="${attr(entry.team_id)}" data-slot="${slotIndex}"
      data-carried="${carriedIndex}" ${state.teamSaving ? 'disabled' : ''}>
      <span>${label}</span><strong>${esc(skill?.name || (isInherent ? '自带战法缺失' : `携带${carriedIndex + 1}未配置`))}</strong>
    </button>`;
}

function renderTeamConfigSlot(entry, slot, slotIndex) {
  if (!slot) {
    return `
      <button type="button" class="team-config-general is-empty" data-action="team-config-pick-general"
        data-team-id="${attr(entry.team_id)}" data-slot="${slotIndex}" ${state.teamSaving ? 'disabled' : ''}>
        <span>＋</span><strong>${roleLabel(slotIndex)}</strong><small>选择武将</small>
      </button>`;
  }
  const general = generalForUid(slot.general_uid);
  if (!general) {
    return `<div class="team-config-general is-missing"><strong>武将数据缺失</strong><small>${esc(slot.general_uid)}</small></div>`;
  }
  const troopMenuKey = `${entry.team_id}:${slotIndex}`;
  const troopOpen = state.modal?.troopMenu === troopMenuKey;
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const troopType = entry.team_troop_type || slot.troop_type || general.troop_type || null;
  return `
    <article class="team-config-general">
      <button type="button" class="team-config-portrait" data-action="team-config-pick-general"
        data-team-id="${attr(entry.team_id)}" data-slot="${slotIndex}" ${state.teamSaving ? 'disabled' : ''}>
        ${general.image ? `<img src="${attr(general.image)}" alt="" onerror="this.style.display='none'">` : ''}
        <span class="team-config-portrait-fallback">${esc(String(general.name || '?').slice(0, 1))}</span>
        <strong>${esc(general.name)}</strong>
      </button>
      <button type="button" class="team-config-remove-general" data-action="team-config-remove-general"
        data-team-id="${attr(entry.team_id)}" data-slot="${slotIndex}"
        aria-label="${attr(general.name)}下阵" title="移除该武将">×</button>
      <div class="team-config-troop-row">
        <div class="team-config-troop-picker">
          <button type="button" data-action="team-config-troop-menu" data-menu-key="${attr(troopMenuKey)}"
            ${state.teamSaving ? 'disabled' : ''}>${esc(troopLabel(troopType))}</button>
          ${troopOpen ? `
            <div class="team-config-troop-menu">
              <button type="button" data-action="team-config-set-troop" data-team-id="${attr(entry.team_id)}" data-troop="DEFAULT">默认兵种</button>
              ${(state.catalog.meta.troop_types || []).map((item) => `
                <button type="button" data-action="team-config-set-troop" data-team-id="${attr(entry.team_id)}" data-troop="${attr(item.value)}">${esc(item.label)}</button>`).join('')}
            </div>` : ''}
        </div>
        <div class="team-config-troops">
          <b data-team-troop-value="${attr(entry.team_id)}:${slotIndex}">${formatNumber(slot.troops)}</b>
          <input type="range" min="1" max="${maxTroops}" step="1" value="${slot.troops}"
            data-team-troop-range data-team-id="${attr(entry.team_id)}" data-slot="${slotIndex}"
            ${state.teamSaving ? 'disabled' : ''} aria-label="${attr(general.name)}兵力">
        </div>
      </div>
      <div class="team-config-skills">
        ${teamConfigSkillButton(entry, slot, slotIndex, -1)}
        ${teamConfigSkillButton(entry, slot, slotIndex, 0)}
        ${teamConfigSkillButton(entry, slot, slotIndex, 1)}
      </div>
    </article>`;
}

async function deleteTeamEntry(teamId) {
  if (state.teamSaving) return;
  const previous = cloneTeamValue(state.teamCatalog);
  state.teamSaving = true;
  try {
    const payload = await teamRequest('/api/teams/delete', { team_id: teamId });
    state.teamCatalog = payload.teams || [];
    state.modal = { kind: 'team-config', troopMenu: null };
    renderModal();
    showToast('队伍已从当前设备删除。', 'success');
  } catch (error) {
    state.teamCatalog = previous;
    showToast(error.message || '删除队伍失败');
  } finally {
    state.teamSaving = false;
    if (state.modal?.kind === 'team-config') renderModal();
  }
}

function renderTeamConfigModal() {
  const cards = state.teamCatalog.map((entry) => {
    const ready = teamEntryReady(entry);
    const issue = ready ? teamEntryIssue(entry) : `草稿：还需 ${3 - entry.slots.filter(Boolean).length} 名武将`;
    return `
      <section class="team-config-card ${ready ? 'is-ready' : 'is-draft'}">
        <header class="team-config-card-head">
          <div><strong>${esc(entry.name)}</strong><small>${ready ? (issue || '已配置') : issue}</small></div>
          <button type="button" data-action="team-config-rename" data-team-id="${attr(entry.team_id)}">重命名</button>
          <button type="button" class="is-danger" data-action="team-config-delete" data-team-id="${attr(entry.team_id)}">删除</button>
        </header>
        <div class="team-config-general-grid">
          ${entry.slots.map((slot, index) => renderTeamConfigSlot(entry, slot, index)).join('')}
        </div>
      </section>`;
  }).join('');
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel team-config-panel" role="dialog" aria-modal="true" aria-label="队伍配置">
        <header class="modal-head">
          <div><p class="eyebrow">SAVED FORMATIONS</p><h2>队伍配置</h2><p>草稿自动保存；集满 3 名武将后可用于一键上阵。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="team-config-list">
          ${cards}
          <button type="button" class="team-config-new" data-action="team-config-create">
            <span>＋</span><strong>新建队伍</strong><small>点击后为队伍命名</small>
          </button>
        </div>
      </section>
    </div>`;
}

function renderTeamNameModal() {
  const modal = state.modal;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel team-name-panel" role="dialog" aria-modal="true" aria-label="队伍命名">
        <header class="modal-head"><div><h2>${modal.teamId ? '重命名队伍' : '请给队伍命名'}</h2><p>名称用于跨端合并，同一文件内不能重名。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></header>
        <div class="team-name-body">
          <input type="text" class="search-input" data-team-name-input value="${attr(modal.name || '')}" placeholder="输入队伍名称">
          <button type="button" class="btn primary" data-action="team-config-name-confirm" ${modal.busy ? 'disabled' : ''}>${modal.busy ? '保存中…' : '确定'}</button>
        </div>
      </section>
    </div>`;
}

function renderTeamDeleteModal() {
  const entry = teamEntryById(state.modal?.teamId);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel confirm-panel" role="dialog" aria-modal="true" aria-label="删除队伍">
        <header class="modal-head"><div><h2>删除队伍</h2><p>仅删除当前设备中的配置，其他端不会被强制同步删除。</p></div></header>
        <p class="confirm-message">确定删除「${esc(entry?.name || '')}」吗？</p>
        <div class="confirm-actions"><button type="button" class="btn danger" data-action="team-config-delete-confirm">确认删除</button>
          <button type="button" class="btn ghost" data-action="close-modal">取消</button></div>
      </section>
    </div>`;
}

function builderSlotsForTeamEntry(entry) {
  if (!teamEntryReady(entry)) return null;
  return entry.slots.map((saved) => {
    const general = generalForUid(saved.general_uid);
    if (!general) return null;
    return {
      general,
      inherentSkillUid: saved.inherent_skill_uid || null,
      troops: Number(saved.troops),
      level: generalLevel(general),
      troopType: entry.team_troop_type || saved.troop_type || general.troop_type || null,
      carried: [...(saved.carried_skill_uids || [null, null])],
    };
  });
}

function teamEntryIssue(entry) {
  if (!teamEntryReady(entry)) return '队伍尚未集满 3 名武将';
  const ids = entry.slots.map((slot) => slot.general_uid);
  const names = entry.slots.map((slot) => generalForUid(slot.general_uid)?.name || slot.general_uid);
  if (new Set(ids).size !== 3 || new Set(names).size !== 3) return '队伍存在重复或同名武将';
  const slots = builderSlotsForTeamEntry(entry);
  if (!slots || slots.some((slot) => !slot)) return '当前端缺少队伍中的武将';
  const maxCost = Number(state.catalog.meta.max_command_cost || 20);
  const cost = slots.reduce((sum, slot) => sum + Number(slot.general.command_cost || 0), 0);
  if (cost > maxCost) return `队伍御值 ${cost} 超过上限 ${maxCost}`;
  const skillNames = new Set();
  const typeCounts = { TROOP: 0, FORMATION: 0 };
  for (let index = 0; index < 3; index += 1) {
    const saved = entry.slots[index];
    const slot = slots[index];
    const allowedInherent = slot.general.inherent_skill_option_uids || [];
    if (saved.inherent_skill_uid && !allowedInherent.includes(saved.inherent_skill_uid)) {
      return `${slot.general.name}配置了不属于该武将的自带战法`;
    }
    const inherent = skillForUid(saved.inherent_skill_uid)
      || skillForUid(slot.general.inherent_skill_uid)
      || skillForId(slot.general.inherent_skill_id);
    if (!inherent) return `${slot.general.name}的自带战法缺失`;
    const skills = [inherent, ...slot.carried.map((uid) => skillForUid(uid))];
    if (slot.carried.some((uid) => uid && !skillForUid(uid))) return `${slot.general.name}存在缺失战法`;
    for (const skill of skills.filter(Boolean)) {
      if (skillNames.has(skill.name)) return `同队不能携带同名战法：【${skill.name}】`;
      skillNames.add(skill.name);
      if (skill.type in typeCounts) {
        typeCounts[skill.type] += 1;
        if (typeCounts[skill.type] > 1) return `同队只能携带一个${skill.type === 'TROOP' ? '兵种' : '阵法'}战法`;
      }
      if (skill.id !== inherent.id && inherentSkillIds.has(skill.id) && !isSharedTypeSkill(skill)) {
        return `【${skill.name}】是武将自带战法，不能携带`;
      }
      const issue = skillIncompatible(skill, slot.troopType);
      if (issue) return `${slot.general.name}：【${skill.name}】${issue}`;
    }
  }
  return '';
}

function renderTeamSelectModal() {
  const team = state.modal?.team;
  const entries = state.teamCatalog.filter(teamEntryReady);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel team-select-panel" role="dialog" aria-modal="true" aria-label="选择队伍">
        <header class="modal-head"><div><p class="eyebrow">READY FORMATIONS</p><h2>一键上阵 · ${team} 队</h2><p>选择后替换当前队伍；武将养成读取本机最新数据。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></header>
        <div class="team-select-list">
          ${entries.length ? entries.map((entry) => {
            const issue = teamEntryIssue(entry);
            return `<button type="button" class="team-select-entry" data-action="apply-saved-team" data-team-id="${attr(entry.team_id)}">
              <span class="team-select-name"><strong>${esc(entry.name)}</strong><small>${esc(issue || '点击布阵')}</small></span>
              <span class="team-select-portraits">${entry.slots.map((slot) => {
                const general = generalForUid(slot.general_uid);
                return general ? portraitHtml(general) : '<span>缺失</span>';
              }).join('')}</span>
            </button>`;
          }).join('') : '<p class="empty-note">暂无已配置满 3 人的队伍，请先到“武将库 → 队伍配置”。</p>'}
        </div>
      </section>
    </div>`;
}

function applySavedTeam(teamId) {
  const target = state.modal?.team;
  const entry = teamEntryById(teamId);
  if (!target || !entry) return;
  const issue = teamEntryIssue(entry);
  if (issue) {
    showToast(issue);
    return;
  }
  const slots = builderSlotsForTeamEntry(entry);
  state.teams[target] = slots;
  state.teamTroopType[target] = entry.team_troop_type || null;
  state.editingTroopNumber = null;
  state.openTroopMenu = null;
  state.openSkillMenu = null;
  state.openForceMenu = null;
  state.openTeamActions = null;
  state.modal = null;
  render();
  renderModal();
  showToast(`已将「${entry.name}」布阵到 ${target} 队。`, 'success');
}

function renderGeneralLibrary() {
  const query = String(state.library.generalQuery || '').trim().toLowerCase();
  const list = state.catalog.generals.filter((general) => {
    // 默认隐藏测试分类（隐/显切换控制）。
    if (!state.library.showTest && general.group === 'test') return false;
    if (!query) return true;
    return [general.name, general.faction, general.source_title, general.source]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  const groups = libraryGroups(list);
  return `
    <section class="library-page">
      ${renderLibraryHead('generals', '武将库', 'GENERAL ARCHIVE', `${list.length} / ${state.catalog.generals.length} 名武将`)}
      ${groups.map((group) => `
        <section class="library-group">
          ${renderLibraryGroupHead('generals', group.id, group.label, `${group.items.length} 名武将`)}
          ${groupCollapsed('generals', group.id) ? '' : `
          <div class="library-grid">
            ${group.items.map((general) => renderGeneralLibraryCard(general)).join('')}
          </div>`}
        </section>`).join('')}
      ${list.length ? '' : '<p class="empty-note">没有匹配的武将。</p>'}
    </section>`;
}

function renderLibraryHead(scope, title, subtitle, countText) {
  const isGeneral = scope === 'generals';
  // 兵种宝物入口只在武将库显示，与隐/显按钮同列竖排（隐/显在上）。
  const headActions = `
    <div class="library-head-actions ${isGeneral ? 'is-general' : ''}">
      <button type="button" class="visibility-toggle ivory-paper-toggle ${state.library.showTest ? 'is-show-active' : 'is-hide-active'}"
        data-action="toggle-test-visibility"
        title="隐藏或显示测试分类"
        aria-label="隐藏或显示测试分类">
        <span class="vis-half ${state.library.showTest ? '' : 'is-active'}">隐</span>
        <span class="vis-divider" aria-hidden="true"></span>
        <span class="vis-half ${state.library.showTest ? 'is-active' : ''}">显</span>
      </button>
      ${isGeneral ? `
        <button type="button" class="treasure-entry ivory-paper-btn"
          data-action="open-treasure-modal"
          title="兵种宝物：提升武将对应兵种适性一级（最高 S）"
          aria-label="打开兵种宝物">兵种宝物</button>
        <button type="button" class="team-config-entry ivory-paper-btn"
          data-action="open-team-config"
          title="配置可跨端共享的三人队伍"
          aria-label="打开队伍配置">队伍配置</button>` : `
        <button type="button" class="tuo-entry ivory-paper-btn"
          data-action="open-tuo-modal"
          title="战法拓印：把武将自带战法拓成可携带版本（影响系数 b +100）"
          aria-label="打开战法拓印">战法拓印</button>`}
    </div>`;
  return `
    <header class="library-head ${isGeneral ? 'is-general-library' : ''}">
      <button type="button" class="back-btn" data-nav="builder">← 返回布阵</button>
      <div class="library-title">
        <p class="eyebrow">${esc(subtitle)}</p>
        <h1>${esc(title)}</h1>
      </div>
      ${headActions}
      <span class="library-count">${esc(countText)}</span>
      <div class="library-tools">
        <input type="search" class="search-input" data-library-search="${scope}"
          placeholder="${isGeneral ? '搜索姓名 / 阵营 / 来源' : '搜索战法 / 类型 / 标签 / 简介'}"
          value="${attr(isGeneral ? state.library.generalQuery : state.library.skillQuery)}">
        ${isGeneral ? '' : renderSkillTypeFilter(state.library.skillType, 'library')}
      </div>
    </header>`;
}

function renderStarCircles(general) {
  const star = generalStar(general);
  const advancement = generalAdvancement(general);
  return `
    <div class="star-circles" aria-label="星级与进阶">
      ${Array.from({ length: star }, (_, index) => `
        <button type="button"
          class="star-circle ${index < advancement ? 'is-advanced' : ''}"
          data-action="set-advancement"
          data-general-uid="${attr(general.uid)}"
          data-count="${index + 1}"
          title="${index < advancement
            ? `已进阶 ${advancement} 次`
            : index === advancement
              ? `点击进阶到 ${index + 1} 次`
              : '需先完成前一阶'}"
          aria-label="进阶 ${index + 1}"></button>`).join('')}
    </div>`;
}

function renderGeneralLibraryCard(general) {
  const level = generalLevel(general);
  const attributes = attributesAt(general, level);
  return `
    <article class="library-general-card"
      data-action="open-general-detail" data-general-uid="${attr(general.uid)}"
      data-faction="${attr(general.faction || '未')}"
      tabindex="0" role="button" aria-haspopup="dialog">
      <div class="library-general-top">
        <div class="library-portrait-block">
          ${portraitHtml(general, true)}
          <span class="library-cost-flag" aria-label="御值 ${general.command_cost == null ? '未标注' : attr(general.command_cost)}"><span>御</span><strong>${general.command_cost == null ? '—' : esc(general.command_cost)}</strong></span>
          <span class="faction-seal library-faction-seal" data-faction="${attr(general.faction || '未')}" aria-label="阵营 ${attr(general.faction || '未标注')}">${esc(general.faction ? general.faction.slice(0, 1) : '将')}</span>
        </div>
        <div class="library-general-copy">
          <div class="library-name-row">
            <h2>${esc(general.name)}</h2>
            ${general.name_duplicate_count > 1 ? `<span class="source-tag">${esc(general.source_title)}</span>` : ''}
          </div>
          <p>${esc(general.faction || '阵营未标注')} · Lv.${level} · 御 ${general.command_cost == null ? '—' : esc(general.command_cost)} · ${esc(troopLabel(general.troop_type))}</p>
          <div class="mini-stats">
            <span>武 ${statValueWithBonus(attributes.attack, equipmentBonusFor(general, 'attack'))}</span>
            <span>统 ${statValueWithBonus(attributes.defense, equipmentBonusFor(general, 'defense'))}</span>
            <span>速 ${statValueWithBonus(attributes.speed, equipmentBonusFor(general, 'speed'))}</span>
            <span>智 ${statValueWithBonus(attributes.intelligence, equipmentBonusFor(general, 'intelligence'))}</span>
            <span>魅 ${statValueWithBonus(attributes.charisma, equipmentBonusFor(general, 'charisma'))}</span>
            <span>政 ${statValueWithBonus(attributes.politics, equipmentBonusFor(general, 'politics'))}</span>
          </div>
          <span class="library-source">${esc(general.source_title)} · ${esc(general.origin === 'library' ? '武将库' : '示例队伍')}</span>
        </div>
        <span class="expand-mark" aria-hidden="true">详情 →</span>
      </div>
    </article>`;
}

function renderGeneralDetail(general, tab = 'detail') {
  if (tab === 'equipment') return renderEquipmentTab(general);
  if (tab === 'points') return renderPointsTab(general);
  if (tab === 'bio') return renderBioTab(general);
  return renderDetailInfoTab(general);
}

function renderDetailInfoTab(general) {
  const inherent = skillForUid(general.inherent_skill_uid)
    || skillForId(general.inherent_skill_id);
  const carried = (general.carried_skill_uids || [])
    .map((uid) => skillForUid(uid))
    .filter(Boolean);
  const aptitudeOrder = ['CAVALRY', 'SHIELD', 'SPEAR', 'BOW', 'SIEGE'];
  const level = generalLevel(general);
  const maxLevel = Number(state.catalog.meta.max_level || MAX_LEVEL);
  const maxTroops = Number(state.catalog.meta.max_troops || 10000);
  const troops = Math.min(general.troops, maxTroops);
  const attributes = attributesAt(general, level);
  return `
    <div class="general-detail">
      <div class="detail-meter-row">
        <label class="detail-meter">
          <span>等级</span>
          <span class="level-input-wrap">
            <input type="text" inputmode="numeric" pattern="[0-9]*"
              value="${level}" data-general-level data-general-uid="${attr(general.uid)}">
            <button type="button" class="level-step" data-action="increase-level" data-general-uid="${attr(general.uid)}" title="增加等级">▲</button>
          </span>
          <small>${level} / ${maxLevel}</small>
        </label>
        <div class="detail-troops-editor">
          <span>兵力</span>
          <input type="range" class="troop-bar detail-troops-range"
            min="1" max="${maxTroops}" step="1" value="${troops}"
            style="--troop-percent:${clamp((troops / maxTroops) * 100, 0, 100)}%"
            data-general-troops-range data-general-uid="${attr(general.uid)}"
            aria-label="${attr(general.name)}兵力滑杆">
          <input type="number" class="detail-troops-number"
            min="1" max="${maxTroops}" step="1" value="${troops}"
            data-general-troops-number data-general-uid="${attr(general.uid)}"
            aria-label="${attr(general.name)}兵力数值">
          <small>/ ${formatNumber(maxTroops)}</small>
        </div>
      </div>
      <div class="detail-section">
        <div class="detail-title-row detail-aptitude-title-row">
          <div class="detail-aptitude-heading">
            <h3>兵种适性</h3>
            <span class="detail-aptitude-divider" aria-hidden="true"></span>
            <label class="detail-troop-select">
              <span>选用兵种</span>
              <select data-general-troop data-general-uid="${attr(general.uid)}">
                ${['CAVALRY', 'SHIELD', 'SPEAR', 'BOW', 'SIEGE'].map((type) => `<option value="${type}" ${general.troop_type === type ? 'selected' : ''}>${esc(troopLabel(type))}</option>`).join('')}
              </select>
            </label>
          </div>
          <div class="detail-title-actions">
            <button type="button" class="btn mini-edit" data-action="edit-general" data-general-uid="${attr(general.uid)}">编辑</button>
            <button type="button" class="btn mini-edit ghost" data-action="reset-general" data-general-uid="${attr(general.uid)}" title="重置为 1 级、零进阶并清空自由点与兵种宝物">重置</button>
          </div>
        </div>
        <div class="aptitude-grid">
          ${aptitudeOrder.map((type) => {
            const grade = general.aptitudes?.[type];
            const baseGrade = general.base_aptitudes?.[type];
            const boosted = Boolean(
              grade && baseGrade && grade !== baseGrade
            );
            // 兵种宝物提升：显示生效适性 + 金色上箭头，悬停显示来源。
            const tooltip = boosted
              ? `兵种宝物：${troopLabel(type)} ${baseGrade} → ${grade}`
              : '';
            return `<span class="aptitude aptitude-${String(grade || 'none').toLowerCase()} aptitude-type-${type.toLowerCase()}${boosted ? ' is-boosted' : ''}"${tooltip ? ` title="${attr(tooltip)}"` : ''}>
              ${boosted ? '<span class="aptitude-arrow" aria-hidden="true"></span>' : ''}
              <small>${esc(troopLabel(type))}</small><strong>${esc(grade || '—')}</strong>
            </span>`;
          }).join('')}
        </div>
      </div>
      <div class="detail-section">
        <div class="detail-title-row"><h3>属性</h3></div>
        <div class="stat-grid">
          ${detailStat('武力', `${statValueWithBonus(attributes.attack, equipmentBonusFor(general, 'attack'))} <small>(+${formatGrowth(general.growth?.attack)})</small>`, true)}
          ${detailStat('智力', `${statValueWithBonus(attributes.intelligence, equipmentBonusFor(general, 'intelligence'))} <small>(+${formatGrowth(general.growth?.intelligence)})</small>`, true)}
          ${detailStat('统率', `${statValueWithBonus(attributes.defense, equipmentBonusFor(general, 'defense'))} <small>(+${formatGrowth(general.growth?.defense)})</small>`, true)}
          ${detailStat('速度', `${statValueWithBonus(attributes.speed, equipmentBonusFor(general, 'speed'))} <small>(+${formatGrowth(general.growth?.speed)})</small>`, true)}
          ${detailStat('政治', `${statValueWithBonus(attributes.politics, equipmentBonusFor(general, 'politics'))} <small>(+${formatGrowth(general.growth?.politics)})</small>`, true)}
          ${detailStat('魅力', `${statValueWithBonus(attributes.charisma, equipmentBonusFor(general, 'charisma'))} <small>(+${formatGrowth(general.growth?.charisma)})</small>`, true)}
        </div>
        <p class="detail-foot">当前属性 = 基础 + 成长 × (等级-1) + 已分配自由点${equipmentBonusTotalFor(general) ? ' + 装备加成（金色数字）' : ''}；分配请前往「加点」页。</p>
      </div>
      <div class="detail-section">
        <div class="detail-title-row">
          <h3>自带战法</h3>
          ${(general.inherent_skill_option_uids || []).length > 1
            ? `<button type="button" class="mini-edit" data-action="replace-inherent-skill"
              data-general-uid="${attr(general.uid)}" title="更换自带战法">更换</button>`
            : ''}
        </div>
        ${inherent
          ? renderSkillDetail(inherent, true)
          : general.inherent_skill_name
            ? `<div class="skill-detail"><div class="skill-detail-head"><strong>${esc(general.inherent_skill_name)}</strong></div><p class="empty-note">战法定义尚未创建，暂只展示名称。</p></div>`
            : '<p class="empty-note">无自带战法。</p>'}
      </div>
      <div class="detail-section">
        <div class="detail-title-row">
          <h3>携带战法</h3>
        </div>
        ${carriedSkillBoxes(general)}
      </div>
      <p class="detail-foot">来源：${esc(general.source_title)}${general.derived_from ? ` · 模板 ${esc(general.derived_from)}` : ''} · 士气 ${formatNumber(general.morale)}</p>
    </div>`;
}

function carriedSkillBoxes(general) {
  const uids = general.carried_skill_uids || [];
  const boxes = [];
  for (let index = 0; index < 2; index += 1) {
    const skill = skillForUid(uids[index]);
    if (skill) {
      boxes.push(`
        <div class="carried-skill-row">
          ${renderSkillDetail(skill, true)}
          <button type="button" class="mini-edit carried-skill-replace"
            data-action="replace-carried-skill"
            data-general-uid="${attr(general.uid)}"
            data-carried="${index}" title="更换携带战法">更换</button>
        </div>`);
    } else {
      boxes.push(`
        <button type="button" class="carried-skill-empty"
          data-action="replace-carried-skill"
          data-general-uid="${attr(general.uid)}"
          data-carried="${index}">
          <span class="slot-tag">携带${index + 1}</span>
          <span class="slot-content"><strong>＋ 选择携带战法</strong></span>
        </button>`);
    }
  }
  return boxes.join('');
}

// v4.74：自带战法多选一——布阵页槽级切换（本局）与详情页持久切换共用弹窗。
function openInherentPicker(generalUid, slotTeam, slotIndex) {
  const general = generalByUid.get(generalUid);
  if (!general) return;
  // 从详情页打开时记住父弹窗（同 general-edit / skill-detail 的 returnTo 约定）：
  // 切换成功或点 × / 蒙版都回到详情页，页签与待分配点数原样保留。
  const fromDetail = slotTeam == null && state.modal?.kind === 'general-detail';
  state.modal = {
    kind: 'inherent',
    generalUid,
    slotTeam: slotTeam || null,
    slotIndex: slotIndex == null ? null : Number(slotIndex),
    query: '',
    returnTo: fromDetail
      ? {
          kind: 'general-detail',
          uid: state.modal.uid,
          tab: state.modal.tab || 'detail',
          pending: state.modal.pending || {},
        }
      : null,
  };
  renderModal();
}

function renderInherentPickerList(modal) {
  const general = generalByUid.get(modal.generalUid);
  if (!general) return '';
  const teamConfigSlot = modal.teamConfigId
    ? teamEntryById(modal.teamConfigId)?.slots?.[modal.slotIndex] : null;
  const currentUid = (teamConfigSlot
    ? teamConfigSlot.inherent_skill_uid
    : modal.slotTeam != null
      ? state.teams[modal.slotTeam]?.[modal.slotIndex]?.inherentSkillUid
      : general.inherent_skill_uid) || general.inherent_skill_uid;
  const options = general.inherent_skill_option_uids || [];
  return `<div class="picker-list inherent-picker-list">${options.map((uid) => {
    const skill = skillForUid(uid);
    if (!skill) return '';
    const selected = uid === currentUid;
    return `
      <button type="button" class="inherent-option ${selected ? 'is-current' : ''}"
        data-action="choose-inherent" data-choose-inherent="${attr(uid)}"
        ${selected ? 'disabled aria-current="true"' : ''}>
        ${selected ? '<span class="inherent-current-tag">当前</span>' : ''}
        <span class="inherent-option-info">
          <strong class="inherent-option-name">${esc(skill.name)}</strong>
          <span class="type-chip type-${String(skill.type || '').toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
          <span class="inherent-option-rate">发动率 ${percent(skill.activation_chance)}</span>
        </span>
        <span class="inherent-option-desc">${esc(skill.description || '')}</span>
      </button>`;
  }).join('')}</div>`;
}

// ===== v5.18 战法拓印：弹窗渲染与提交 =====

function tuoInscribedSkills() {
  // 已拓印战法（目录序 = 槽位序：后端按 items 列表顺序落盘）。
  return (state.catalog?.skills || []).filter((skill) => skill.group === 'tuo');
}

// v5.22：从弹窗打开战法详情后的回退目标（武将详情保留页签，
// 拓印页保留滚动位置）。
function skillDetailReturnTo() {
  const modal = state.modal;
  if (!modal) return null;
  if (modal.kind === 'general-detail') {
    return {
      kind: 'general-detail',
      uid: modal.uid,
      tab: modal.tab || 'detail',
      pending: modal.pending || {},
    };
  }
  if (modal.kind === 'tuo') {
    captureTuoScroll();
    return { kind: 'tuo' };
  }
  return null;
}

// v5.22：拓印弹窗滚动位置（进入选择页/详情时捕获，返回时恢复；
// 新拓印/更换后定位到目标框）。直接 scrollTop 赋值——内嵌浏览器上
// rAF/scrollIntoView 组合不可靠（见 focusReportPage 注释）。
let tuoScrollTop = 0;

function cssEscape(value) {
  return window.CSS && CSS.escape ? CSS.escape(value) : String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&');
}

function captureTuoScroll() {
  const body = modalRoot.querySelector('[data-tuo-scroll]');
  if (body) tuoScrollTop = body.scrollTop;
}

function restoreTuoScroll() {
  const body = modalRoot.querySelector('[data-tuo-scroll]');
  if (!body) return;
  const maxScroll = Math.max(0, body.scrollHeight - body.clientHeight);
  body.scrollTop = clamp(tuoScrollTop, 0, maxScroll);
}

function focusTuoFrame(skillId) {
  const body = modalRoot.querySelector('[data-tuo-scroll]');
  if (!body) return;
  if (!skillId) {
    restoreTuoScroll();
    return;
  }
  const frame = body.querySelector(`[data-tuo-skill-id="${cssEscape(skillId)}"]`);
  if (!frame) {
    restoreTuoScroll();
    return;
  }
  const target = (
    frame.getBoundingClientRect().top
    - body.getBoundingClientRect().top
    + body.scrollTop
    - body.clientHeight / 2
    + frame.offsetHeight / 2
  );
  body.scrollTop = Math.max(0, target);
  tuoScrollTop = body.scrollTop;
}

function renderTuoModal() {
  const inscribed = tuoInscribedSkills();
  // v5.22：动态槽位——只渲染已拓印战法 + 末尾一个空框（空框永远在底）；
  // 初始无拓印时只有一个空框；满 8 无空框。
  const frames = inscribed.map((skill, slot) => {
    const sourceId = skill.id.replace(/^tuo_/, '');
    const source = skillForId(sourceId);
    return `
      <div class="tuo-frame is-filled" role="button" tabindex="0"
        data-action="show-skill-detail" data-skill-uid="${attr(skill.uid)}"
        data-tuo-skill-id="${attr(skill.id)}">
        <div class="tuo-frame-head">
          <strong class="tuo-frame-name">${esc(skill.name)}</strong>
          <span class="type-chip type-${String(skill.type || '').toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
        </div>
        <small class="tuo-frame-id">${esc(skill.id)}</small>
        <small class="tuo-frame-source">母本：${esc(source ? source.name : sourceId)}</small>
        <button type="button" class="tuo-replace" data-action="tuo-replace" data-slot="${slot}">更换</button>
      </div>`;
  });
  if (inscribed.length < 8) {
    frames.push(`
      <button type="button" class="tuo-frame is-empty" data-action="tuo-open-picker" data-slot="${inscribed.length}">
        <span class="tuo-frame-plus">＋</span>
        <span class="tuo-frame-empty-label">拓印自带战法</span>
      </button>`);
  }
  return `
  <div class="modal-backdrop" data-modal-backdrop>
    <section class="modal-panel" role="dialog" aria-modal="true" aria-label="战法拓印">
      <header class="modal-head">
        <div><p class="eyebrow">TUO INSCRIPTION</p><h2>战法拓印</h2>
        <p>此处可选择武将的自带战法并拓印，拓印战法可被其他武将携带，同时会有一定程度上的削弱</p></div>
        <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
      </header>
      <div class="tuo-modal-body" data-tuo-scroll>
        <div class="tuo-grid">${frames.join('')}</div>
      </div>
    </section>
  </div>`;
}

function renderTuoPickerModal() {
  return `
  <div class="modal-backdrop" data-modal-backdrop>
    <section class="modal-panel" role="dialog" aria-modal="true" aria-label="选择要拓印的自带战法">
      <header class="modal-head">
        <div><p class="eyebrow">TUO SOURCE</p><h2>选择自带战法</h2>
        <p>只能拓印武将自带战法（含多选一候选）；拓印后为可携带的「拓版」。</p></div>
        <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
      </header>
      <div class="picker-toolbar">
        <input type="search" class="search-input" placeholder="搜索战法或武将"
          data-picker-search value="${attr(state.modal.query || '')}">
      </div>
      <div class="picker-list" id="picker-list">
        ${renderTuoPickerList()}
      </div>
    </section>
  </div>`;
}

function tuoCandidates(query) {
  // 母本候选：各武将 inherent_skill_id + inherent_skill_options 去重
  //（同一战法归属首个提供它的武将），已拓母本标记禁用。
  const q = String(query || '').trim().toLowerCase();
  const inscribed = new Set(
    tuoInscribedSkills().map((skill) => skill.id.replace(/^tuo_/, ''))
  );
  const seen = new Set();
  const result = [];
  (state.catalog?.generals || []).forEach((general) => {
    const ids = [general.inherent_skill_id, ...(general.inherent_skill_options || [])];
    ids.filter(Boolean).forEach((id) => {
      if (seen.has(id)) return;
      const skill = skillForId(id);
      if (!skill) return;
      seen.add(id);
      if (q && ![
        skill.name, skill.id, skill.description || '', general.name,
      ].some((value) => String(value).toLowerCase().includes(q))) {
        return;
      }
      result.push({ skill, general, inscribed: inscribed.has(id) });
    });
  });
  return result;
}

function renderTuoPickerList() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'tuo-picker') return '';
  const candidates = tuoCandidates(modal.query);
  if (!candidates.length) return '<p class="picker-empty">没有匹配的自带战法。</p>';
  // 候选按武将分组（去重后每战法只出现一次，归首个提供它的武将）。
  const groups = [];
  candidates.forEach((entry) => {
    const last = groups[groups.length - 1];
    if (!last || last.general !== entry.general) {
      groups.push({ general: entry.general, items: [] });
    }
    groups[groups.length - 1].items.push(entry);
  });
  return groups.map((group) => `
    <section class="tuo-general-group">
      <h3 class="tuo-general-name">${esc(group.general.name)}</h3>
      <div class="tuo-candidate-list">${group.items.map(({ skill, inscribed }) => `
        <button type="button" class="picker-skill tuo-candidate ${inscribed ? 'is-disabled' : ''}"
          data-action="tuo-pick" data-source-id="${attr(skill.id)}" ${inscribed ? 'disabled' : ''}>
          <span class="picker-skill-name">
            <strong>${esc(skill.name)}</strong>
            <small>${esc(skill.id)} · ${esc(skillTypeLabel(skill))}</small>
          </span>
          <span class="type-chip type-${String(skill.type || '').toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
          <span class="rate">${percent(skill.activation_chance)}</span>
          <span class="picker-skill-desc">${esc(skill.description || '无')}</span>
          ${inscribed ? '<span class="picker-disabled">已拓印</span>' : ''}
        </button>`).join('')}
      </div>
    </section>`).join('');
}

async function inscribeTuoSkill(sourceId, slot) {
  if (state.tuoSaving) return;
  state.tuoSaving = true;
  try {
    const response = await fetch('/api/tuo', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action: 'create',
        source_skill_id: sourceId,
        ...(slot == null ? {} : { slot }),
      }),
    });
    const result = await response.json();
    if (!result.ok) throw new Error(result.error || '拓印失败');
    await loadCatalog();
    state.modal = { kind: 'tuo' };
    renderModal();
    // v5.22：拓印/更换后视图停留在该战法框位置（同步几何定位）。
    focusTuoFrame(result.skill?.id);
    showToast(`已拓印【${result.skill?.name || ''}】`, 'success');
  } catch (error) {
    showToast(error.message);
  } finally {
    state.tuoSaving = false;
  }
}

function applyInherentChoice(uid) {
  const modal = state.modal;
  if (!modal) return;
  const general = generalByUid.get(modal.generalUid);
  if (!general) return;
  if (modal.teamConfigId) {
    const entry = cloneTeamValue(teamEntryById(modal.teamConfigId));
    const slot = entry?.slots?.[modal.slotIndex];
    if (!slot) return;
    slot.inherent_skill_uid = uid;
    persistTeamEntry(entry, '队伍自带战法已保存。');
    return;
  }
  if (modal.slotTeam != null) {
    // 布阵页：槽级覆盖，只影响本局。
    const slot = state.teams[modal.slotTeam]?.[modal.slotIndex];
    if (!slot) return;
    slot.inherentSkillUid = uid;
    state.modal = null;
    render();
    renderModal();
    showToast(`自带战法已切换（仅本局布阵生效）`, 'success');
    return;
  }
  // 详情页：持久化到武将配置。
  fetch('/api/general/inherent-choice', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ uid: modal.generalUid, inherent_skill_uid: uid }),
  })
    .then((response) => response.json())
    .then((result) => {
      if (!result.ok) throw new Error(result.error || '保存失败');
      // 与其他保存武将的流程一致：更新目录源数据 + 阵上槽位，再重建索引
      // （直接改 generalByUid 会被下一次 indexCatalog 用旧目录覆盖）。
      applyUpdatedGeneral(result.general);
      // 回到详情弹窗。详情弹窗按 uid 取武将（不是 generalUid）。
      state.modal = modal.returnTo
        || { kind: 'general-detail', uid: modal.generalUid, tab: 'detail', pending: {} };
      render();
      renderModal();
      showToast(`自带战法已切换为【${skillForUid(uid)?.name || ''}】`, 'success');
    })
    .catch((error) => showToast(error.message, 'error'));
}

function openReplaceCarriedSkill(generalUid, carriedIndex) {
  const general = generalByUid.get(generalUid);
  if (!general) return;
  state.modal = {
    kind: 'skill',
    generalUid,
    carried: Number(carriedIndex),
    query: '',
    type: 'ALL',
    replaceGeneral: true,
  };
  renderModal();
  window.setTimeout(() => {
    const input = document.querySelector('.modal-panel input[type="search"]');
    input?.focus();
  }, 60);
}

// ---------------------------------------------------------------------------
// v5.33：库藏（装备库 / 装备铸造）
// ---------------------------------------------------------------------------

const EQUIP_TYPE_FALLBACK = [
  { id: 'weapon', label: '武器', glyph: '武' },
  { id: 'armor', label: '防具', glyph: '防' },
  { id: 'mount', label: '坐骑', glyph: '骑' },
  { id: 'treasure', label: '宝物', glyph: '宝' },
];

const EQUIP_QUALITY_FALLBACK = [
  { id: 'common', label: '凡品', rank: 0, base_prob: 0.64 },
  { id: 'refined', label: '精品', rank: 1, base_prob: 0.25 },
  { id: 'superior', label: '上品', rank: 2, base_prob: 0.10 },
  { id: 'legendary', label: '珍品', rank: 3, base_prob: 0.01 },
];

const EQUIP_ATTRIBUTE_FALLBACK = [
  ['attack', '武力'],
  ['defense', '统率'],
  ['intelligence', '智力'],
  ['speed', '速度'],
  ['politics', '政治'],
  ['charisma', '魅力'],
];

const EQUIP_FILTER_LABELS = { sort: '排序', type: '类型', quality: '品质' };

// 武将详情「持有装备」列表里未穿戴装备的展示上限，超出走装备槽选择弹窗。
const EQUIP_OWNED_UNWORN_LIMIT = 24;

const EQUIP_SORT_OPTIONS = [
  { value: 'quality-desc', label: '品质从高到低' },
  { value: 'quality-asc', label: '品质从低到高' },
  { value: 'type', label: '类型' },
  { value: 'name', label: '名称' },
];

// v5.33：目录读取优先用 /api/equipment 返回的 catalog，缺省时用上面的兜底表。
function equipTypes() {
  const types = state.equipment?.catalog?.types;
  return Array.isArray(types) && types.length ? types : EQUIP_TYPE_FALLBACK;
}

function equipQualities() {
  const qualities = state.equipment?.catalog?.qualities;
  return Array.isArray(qualities) && qualities.length ? qualities : EQUIP_QUALITY_FALLBACK;
}

function equipAttributeEntries() {
  const attributes = state.equipment?.catalog?.attributes;
  if (Array.isArray(attributes) && attributes.length) {
    return attributes.map((entry) => [entry.key, entry.label]);
  }
  return EQUIP_ATTRIBUTE_FALLBACK;
}

function equipTypeMeta(typeId) {
  return equipTypes().find((type) => type.id === typeId) || { id: typeId, label: typeId, glyph: '?' };
}

function equipTypeLabel(typeId) {
  return equipTypeMeta(typeId).label;
}

function equipTypeGlyph(typeId) {
  const meta = equipTypeMeta(typeId);
  return meta.glyph || String(meta.label || '?').slice(0, 1);
}

function equipQualityMeta(qualityId) {
  return equipQualities().find((quality) => quality.id === qualityId)
    || { id: qualityId, label: qualityId, rank: 0 };
}

function equipQualityLabel(qualityId) {
  return equipQualityMeta(qualityId).label;
}

function equipQualityRank(qualityId) {
  return Number(equipQualityMeta(qualityId).rank) || 0;
}

function equipSkillInfo(skillId) {
  return state.equipment?.catalog?.skills?.[skillId] || null;
}

function equipItemById(itemId) {
  if (!itemId || !state.equipment) return null;
  return (state.equipment.items || []).find((item) => item.id === itemId) || null;
}

// 属性数值展示统一保留两位以内小数（装备属性由后端按两位小数生成）。
function formatEquipBonus(value) {
  const number = Number(value) || 0;
  return String(Math.round(number * 100) / 100);
}

function formatPercentText(fraction) {
  const value = (Number(fraction) || 0) * 100;
  return `${Math.round(value * 100) / 100}%`;
}

// 带符号数值：正数「+15」、负数「-5」（不出现「+-」），0 返回空串由调用方决定不显示。
function formatSignedBonus(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number === 0) return '';
  return `${number > 0 ? '+' : '-'}${formatEquipBonus(Math.abs(number))}`;
}

// 属性条目文本：正「统率+15」、负「速度-5」，0 不显示。
function equipAttrEntryText(label, value) {
  const text = formatSignedBonus(value);
  return text ? `${label}${text}` : '';
}

let equipmentLoading = false;
let equipmentLoadFailed = false;

// 装备数据晚于战报就位时（如启动读取失败后「重新读取」成功）：以当前
// 已加载的装备签名重算结果指纹，避免旧战报仅因数据晚到被判过期。
// 阵容若真有变化，中间的 render 已按旧指纹把 result 清掉，这里自然空转。
function settleEquipmentFingerprint() {
  if (state.result && state.resultFingerprint != null) {
    state.resultFingerprint = lineupFingerprint();
  }
}

async function loadEquipment() {
  if (equipmentLoading) return;
  equipmentLoading = true;
  try {
    const response = await fetch('/api/equipment');
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    state.equipment = payload;
    equipmentLoadFailed = false;
    settleEquipmentFingerprint();
    if (state.route === 'arsenal' || state.modal?.kind === 'general-detail') {
      render();
    }
  } catch (error) {
    equipmentLoadFailed = true;
    showToast(`装备数据读取失败：${error.message || error}`);
    if (state.route === 'arsenal') render();
  } finally {
    equipmentLoading = false;
  }
}

async function equipmentAction(payload) {
  if (state.arsenal.busy) return null;
  state.arsenal.busy = true;
  let body = null;
  let errorText = '';
  try {
    const response = await fetch('/api/equipment', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    body = await response.json();
    if (!response.ok || !body.ok) {
      throw new Error(body.error || `HTTP ${response.status}`);
    }
    // 写操作成功：整体替换最新状态（items / holders / forge_slots / last_forge / catalog）。
    state.equipment = body;
  } catch (error) {
    errorText = error.message || '装备操作失败';
    body = null;
  } finally {
    // busy 必须先复位、后重绘：重绘时锻造等按钮才不会带着 disabled 留在页面。
    state.arsenal.busy = false;
  }
  if (body) {
    applyUpdatedGenerals(body.generals || []);
    closeEquipmentActionModals();
  }
  if (errorText) showToast(errorText);
  // 成功与失败都重绘：失败也要让按钮恢复可点。
  render();
  return body;
}

function closeEquipmentActionModals() {
  // 操作成功后回到来源弹窗（如武将详情），无来源（库藏页发起）则直接关闭。
  if (state.modal && (state.modal.kind === 'equip-pick'
    || state.modal.kind === 'equip-item-pick'
    || state.modal.kind === 'equip-discard-confirm')) {
    state.modal = state.modal.returnTo || null;
  }
}

// 面板/卡片属性：面板值 + 装备加成，加成部分金色标注（undefined 当 0）。
function equipmentBonusFor(general, key) {
  const value = Number(general?.equipment_bonuses?.[key]);
  return Number.isFinite(value) ? value : 0;
}

function equipmentBonusTotalFor(general) {
  return equipAttributeEntries().reduce(
    (sum, [key]) => sum + equipmentBonusFor(general, key), 0
  );
}

function statValueWithBonus(value, bonus) {
  if (value == null) return '—';
  // 装备加成可能为负（如「沉重」-5 速度）：带符号显示，不出现「+-」。
  const bonusHtml = bonus
    ? ` <span class="attr-equip-bonus" title="装备加成">${formatSignedBonus(bonus)}</span>`
    : '';
  return `${formatNumber(Number(value) + bonus)}${bonusHtml}`;
}

// 阵容指纹的装备签名：该武将穿戴装备的 id + 锻造次数 + 属性 + 特技，
// 按类型名排序拼接；无穿戴返回空串。换装 / 重锻后指纹变化，旧战报失效。
function generalEquipmentSignature(uid) {
  const held = state.equipment?.holders?.[uid];
  if (!held) return '';
  const parts = [];
  for (const type of Object.keys(held).sort()) {
    const item = equipItemById(held[type]);
    if (!item) continue;
    const attrs = Object.keys(item.attributes || {})
      .sort()
      .map((key) => `${key}=${item.attributes[key]}`)
      .join(',');
    const skills = [...(item.skills || [])].sort().join(',');
    parts.push(`${type}:${item.id}:${Number(item.forge_count) || 0}:${attrs}:${skills}`);
  }
  return parts.join('|');
}

function equipAttrsText(item) {
  const parts = [];
  for (const [key, label] of equipAttributeEntries()) {
    const entry = equipAttrEntryText(label, item.attributes?.[key]);
    if (entry) parts.push(entry);
  }
  // 静态属性类特技（effect.kind = "attribute"）的加成并入显示并注明来源。
  for (const skillId of item.skills || []) {
    const skill = equipSkillInfo(skillId);
    if (!skill || skill.effect?.kind !== 'attribute') continue;
    const pieces = [];
    for (const [key, label] of equipAttributeEntries()) {
      const piece = equipAttrEntryText(label, skill.effect?.bonus?.[key]);
      if (piece) pieces.push(piece);
    }
    if (pieces.length) parts.push(`特技「${skill.name}」${pieces.join('、')}`);
  }
  return parts.join(' · ');
}

function renderEquipSkillTags(item) {
  return (item.skills || []).map((skillId) => {
    const skill = equipSkillInfo(skillId);
    if (!skill) return '';
    const unimplemented = skill.implemented === false || skill.effect?.kind === 'none';
    return `<span class="equip-skill ${unimplemented ? 'is-unimplemented' : ''}" title="${attr(skill.description || '')}">${esc(skill.name)}</span>`;
  }).join('');
}

function renderArsenalPage() {
  const tab = state.arsenal.tab === 'forge' ? 'forge' : 'library';
  const body = tab === 'forge' ? renderForgeLayout() : renderEquipLibrary();
  return `
    <section class="arsenal-page">
      <header class="arsenal-head">
        <h2 class="arsenal-title">库藏</h2>
        <nav class="arsenal-tabs">
          <button type="button" class="arsenal-tab ${tab === 'library' ? 'is-active' : ''}"
            data-action="arsenal-tab" data-tab="library">装备库</button>
          <button type="button" class="arsenal-tab ${tab === 'forge' ? 'is-active' : ''}"
            data-action="arsenal-tab" data-tab="forge">装备铸造</button>
        </nav>
      </header>
      <div class="arsenal-body">${body}</div>
    </section>`;
}

function renderEquipDataPending() {
  if (state.equipment) return '';
  const retry = equipmentLoadFailed
    ? '<button type="button" class="equip-act" data-action="equip-reload">重新读取</button>'
    : '';
  return `
    <div class="equip-library">
      <p class="equip-empty">${equipmentLoadFailed ? '装备数据读取失败。' : '装备数据读取中……'}</p>
      ${retry}
    </div>`;
}

function equipFilterOptions(filter) {
  if (filter === 'sort') return EQUIP_SORT_OPTIONS;
  if (filter === 'type') {
    return [{ value: 'all', label: '全部' },
      ...equipTypes().map((type) => ({ value: type.id, label: type.label }))];
  }
  return [{ value: 'all', label: '全部' },
    ...equipQualities().map((quality) => ({ value: quality.id, label: quality.label }))];
}

function equipFilterCurrentValue(filter) {
  if (filter === 'sort') return state.arsenal.sort;
  if (filter === 'type') return state.arsenal.type;
  return state.arsenal.quality;
}

function renderEquipFilterButton(filter) {
  const open = state.arsenal.openFilter === filter;
  return `<button type="button" class="equip-filter ${open ? 'is-open' : ''}"
    data-action="equip-filter" data-filter="${attr(filter)}">${EQUIP_FILTER_LABELS[filter] || filter} ${open ? '▼' : '▲'}</button>`;
}

function renderEquipFilterMenu(filter) {
  const current = equipFilterCurrentValue(filter);
  const options = equipFilterOptions(filter).map((option) => `
    <button type="button" class="equip-filter-option ${option.value === current ? 'is-selected' : ''}"
      data-action="equip-filter-pick" data-filter="${attr(filter)}" data-value="${attr(option.value)}">${esc(option.label)}</button>`).join('');
  return `<div class="equip-filter-menu">${options}</div>`;
}

// 筛选按钮与其打开时的菜单包进同一个定位容器（E 按 position:relative +
// 菜单 top:100%/left:0 写样式，菜单才能落在自己按钮的正下方，而不是对齐
// 工具栏左缘）。
function renderEquipFilterItem(filter) {
  return `
    <span class="equip-filter-item">
      ${renderEquipFilterButton(filter)}
      ${state.arsenal.openFilter === filter ? renderEquipFilterMenu(filter) : ''}
    </span>`;
}

function filteredEquipItems() {
  const items = state.equipment?.items || [];
  const type = state.arsenal.type;
  const quality = state.arsenal.quality;
  const query = String(state.arsenal.query || '').trim().toLowerCase();
  const filtered = items.filter((item) => {
    if (type !== 'all' && item.type !== type) return false;
    if (quality !== 'all' && item.quality !== quality) return false;
    if (query && !String(item.name || '').toLowerCase().includes(query)) return false;
    return true;
  });
  const sort = state.arsenal.sort || 'quality-desc';
  const byId = (a, b) => String(a.id).localeCompare(String(b.id));
  const rankOf = (item) => equipQualityRank(item.quality);
  const typeOrderOf = (item) => equipTypes().findIndex((entry) => entry.id === item.type);
  const sorted = [...filtered];
  if (sort === 'quality-desc') {
    sorted.sort((a, b) => rankOf(b) - rankOf(a) || byId(a, b));
  } else if (sort === 'quality-asc') {
    sorted.sort((a, b) => rankOf(a) - rankOf(b) || byId(a, b));
  } else if (sort === 'type') {
    sorted.sort((a, b) => typeOrderOf(a) - typeOrderOf(b) || rankOf(b) - rankOf(a) || byId(a, b));
  } else if (sort === 'name') {
    sorted.sort((a, b) => String(a.name || '').localeCompare(String(b.name || ''), 'zh-Hans-CN') || byId(a, b));
  }
  return sorted;
}

function renderEquipHolderCell(item) {
  const holderName = item.holder
    ? (generalForUid(item.holder)?.name || item.holder)
    : '';
  if (!holderName) {
    return `<button type="button" class="equip-act" data-action="equip-pick-general" data-item-id="${attr(item.id)}">穿戴</button>`;
  }
  return `${esc(holderName)} <button type="button" class="equip-act" data-action="equip-unequip" data-item-id="${attr(item.id)}">卸下</button>`;
}

function renderEquipRow(item) {
  const worn = Boolean(item.holder);
  const rowActions = [
    worn ? `<button type="button" class="equip-act" data-action="equip-unequip" data-item-id="${attr(item.id)}">卸下</button>` : '',
    `<button type="button" class="equip-act" data-action="equip-to-forge" data-item-id="${attr(item.id)}">放入锻造位</button>`,
    `<button type="button" class="equip-act is-danger" data-action="equip-discard" data-item-id="${attr(item.id)}">丢弃</button>`,
  ].join('');
  return `
    <tr class="equip-row is-quality-${attr(item.quality)}" data-item-id="${attr(item.id)}">
      <td class="equip-quality"><span class="equip-glyph">${esc(equipTypeGlyph(item.type))}</span><span class="equip-name">${esc(item.name)}</span></td>
      <td class="equip-type">${esc(equipTypeLabel(item.type))}</td>
      <td class="equip-holder">${renderEquipHolderCell(item)}</td>
      <td class="equip-detail">
        <div class="equip-detail-inner">
          <span class="equip-attrs">${esc(equipAttrsText(item))}</span>
          ${renderEquipSkillTags(item)}
          <span class="equip-row-actions">${rowActions}</span>
        </div>
      </td>
    </tr>`;
}

function renderEquipLibrary() {
  const pending = renderEquipDataPending();
  if (pending) return pending;
  const equip = state.equipment;
  const items = filteredEquipItems();
  const total = (equip.items || []).length;
  const capacity = Number(equip.capacity) || 300;
  return `
    <div class="equip-library">
      <div class="equip-toolbar">
        ${renderEquipFilterItem('sort')}
        ${renderEquipFilterItem('type')}
        ${renderEquipFilterItem('quality')}
      </div>
      <div class="equip-list-wrap">
        <table class="equip-table">
          <thead><tr><th class="col-quality">品质</th><th class="col-type">类型</th><th class="col-holder">持有</th><th>详情</th></tr></thead>
          <tbody>${items.map(renderEquipRow).join('')}</tbody>
        </table>
        ${total ? '' : '<p class="equip-empty">暂无装备，前往「装备铸造」锻造第一件装备。</p>'}
        ${total && !items.length ? '<p class="equip-empty">没有匹配的装备。</p>' : ''}
      </div>
      <footer class="equip-foot">
        <span class="equip-capacity">可容纳 <b>${total}</b>/${capacity}</span>
        <input class="equip-search" data-equip-search placeholder="装备名称" value="${attr(state.arsenal.query || '')}">
      </footer>
    </div>`;
}

// 本次失败概率（与后端 failure_chance 同式）：min(50%, 1% × 2^(已锻次数-1))，空位为 0。
function forgeFailureChance(forgeCount) {
  const count = Math.max(0, Number(forgeCount) || 0);
  if (!count) return 0;
  return Math.min(0.5, 0.01 * Math.pow(2, count - 1));
}

// 空位 = 四个基础概率；有装备 = 基础概率在不低于当前品质的档位内等比放大。
function forgeQualityDistribution(qualityId) {
  const qualities = equipQualities();
  const rank = equipQualityRank(qualityId);
  const candidates = qualities.filter((quality) => Number(quality.rank) >= rank);
  const total = candidates.reduce((sum, quality) => sum + Number(quality.base_prob || 0), 0);
  const result = {};
  for (const quality of qualities) result[quality.id] = 0;
  if (total > 0) {
    for (const quality of candidates) {
      result[quality.id] = Number(quality.base_prob || 0) / total;
    }
  }
  return result;
}

function baseQualityDistribution() {
  const result = {};
  for (const quality of equipQualities()) {
    result[quality.id] = Number(quality.base_prob || 0);
  }
  return result;
}

function forgeQualityOddsText(distribution) {
  return equipQualities()
    .map((quality) => [equipQualityLabel(quality.id), distribution[quality.id] || 0])
    .filter(([, chance]) => chance > 0)
    .map(([label, chance]) => `${label} ${formatPercentText(chance)}`)
    .join(' · ');
}

const FORGE_QUALITY_COLORS = {
  common: '#b9c0c8',
  refined: '#5aa7e6',
  superior: '#b07cf0',
  legendary: '#e8a13a',
};

let activeForgeRun = null;
let activeForgeTakeOut = null;

function forgeQualityColor(qualityId) {
  const metaColor = equipQualityMeta(qualityId)?.color;
  if (metaColor) return metaColor;
  return FORGE_QUALITY_COLORS[qualityId] || FORGE_QUALITY_COLORS.common;
}

function forgeStageSnapshot(type) {
  const equip = state.equipment;
  const slotItemId = equip?.forge_slots?.[type] || null;
  const rawItem = slotItemId ? equipItemById(slotItemId) : null;
  const item = rawItem ? {
    ...rawItem,
    skills: Array.isArray(rawItem.skills) ? rawItem.skills.slice() : [],
  } : null;
  const forgeCount = item ? Math.max(0, Number(item.forge_count) || 0) : 0;
  return {
    type,
    item,
    forgeCount,
    failChance: forgeFailureChance(forgeCount),
    qualityColor: item ? forgeQualityColor(item.quality) : FORGE_QUALITY_COLORS.common,
  };
}

function syncForgeStageDataset(stageEl, type) {
  if (!stageEl) return;
  const snap = forgeStageSnapshot(type);
  stageEl.dataset.forgeType = snap.type;
  stageEl.dataset.itemId = snap.item ? snap.item.id : '';
  stageEl.dataset.itemName = snap.item ? snap.item.name : '';
  stageEl.dataset.itemQuality = snap.item ? snap.item.quality : '';
  stageEl.dataset.forgeCount = String(snap.forgeCount);
  stageEl.dataset.failChance = String(snap.failChance);
}

function abortForgeFx(shouldRender = true) {
  if (activeForgeTakeOut && !activeForgeTakeOut.settled) {
    activeForgeTakeOut.aborted = true;
    activeForgeTakeOut.settled = true;
    activeForgeTakeOut = null;
    state.arsenal.busy = false;
  }
  if (activeForgeRun) {
    const run = activeForgeRun;
    run.aborted = true;
    if (run.pendingResult && !run.settled) {
      run.finalizeFallback(shouldRender);
    }
  }
  window.ForgeFX?.abort?.();
}

function forgeResultKey(lastForge) {
  if (!lastForge || typeof lastForge !== 'object') return '';
  return `${lastForge.type || ''}|${lastForge.kind || ''}|${lastForge.at || ''}|${lastForge.summary || ''}`;
}

function dismissForgeResult(mode) {
  const lf = state.equipment?.last_forge;
  if (!lf) return;
  if (mode === 'fail' && lf.kind !== 'fail') return;
  if (mode === 'success' && lf.kind === 'fail') return;
  const key = forgeResultKey(lf);
  if (key && state.arsenal?.dismissedForgeResults) {
    state.arsenal.dismissedForgeResults.add(key);
  }
}

function takeForgeSlotItem() {
  if (state.arsenal.busy) return;
  const type = state.arsenal.forgeType;
  const slotItemId = state.equipment?.forge_slots?.[type] || null;
  const item = slotItemId ? equipItemById(slotItemId) : null;
  if (!item) return;

  // 取走锻造成功的装备后，隐藏对应成功提示条
  dismissForgeResult('success');
  window.ForgeFX?.unlockAudio?.();
  const stageEl = document.querySelector('[data-forge-stage]');
  if (stageEl && typeof window.ForgeFX?.playTakeOut === 'function') {
    state.arsenal.busy = true;
    const runBtn = document.querySelector('[data-action="forge-run"]');
    if (runBtn) runBtn.disabled = true;

    const takeOut = { aborted: false, settled: false };
    activeForgeTakeOut = takeOut;
    try {
      window.ForgeFX.playTakeOut(stageEl, () => {
        if (takeOut.settled) return;
        takeOut.settled = true;
        if (activeForgeTakeOut === takeOut) activeForgeTakeOut = null;
        if (takeOut.aborted) {
          state.arsenal.busy = false;
          return;
        }
        state.arsenal.busy = false;
        equipmentAction({ action: 'set-forge-slot', type, item_id: null });
      });
    } catch (error) {
      if (!takeOut.settled) {
        takeOut.settled = true;
        if (activeForgeTakeOut === takeOut) activeForgeTakeOut = null;
        state.arsenal.busy = false;
        if (!takeOut.aborted) {
          equipmentAction({ action: 'set-forge-slot', type, item_id: null });
        }
      }
    }
    return;
  }

  equipmentAction({ action: 'set-forge-slot', type, item_id: null });
}

function mountForgeStage() {
  if (state.route === 'arsenal' && state.arsenal.tab === 'forge') {
    const el = document.querySelector('[data-forge-stage]');
    if (el) {
      window.ForgeFX?.mount?.(el, forgeStageSnapshot(state.arsenal.forgeType), {
        onTakeItem: takeForgeSlotItem,
      });
    }
    return;
  }
  abortForgeFx(false);
}

function renderForgeInfoInner(type) {
  const equip = state.equipment;
  const slotItemId = equip.forge_slots?.[type] || null;
  const item = slotItemId ? equipItemById(slotItemId) : null;
  const typeLabel = equipTypeLabel(type);
  const rawLastForge = equip.last_forge && equip.last_forge.type === type ? equip.last_forge : null;
  const isDismissed = !rawLastForge
    || Boolean(state.arsenal?.dismissedForgeResults?.has(forgeResultKey(rawLastForge)))
    || (rawLastForge.kind !== 'fail' && !item);
  const lastForge = isDismissed ? null : rawLastForge;
  const current = item ? `
    <div class="forge-current">
      <div class="forge-item">
        <span class="equip-glyph">${esc(equipTypeGlyph(type))}</span>
        <span class="equip-name is-quality-${attr(item.quality)}">${esc(item.name)}</span>
        <span class="equip-attrs">${esc(equipAttrsText(item))}</span>
        ${renderEquipSkillTags(item)}
      </div>
    </div>` : '<p class="forge-empty">铁砧待锻 · 点击下方锻造按钮开炉铸兵</p>';
  const resultClass = !lastForge ? '' : (
    lastForge.kind === 'fail'
      ? 'is-fail'
      : ((lastForge.kind === 'legendary_reroll' || (item && item.quality === 'legendary')) ? 'is-ok is-gold' : 'is-ok')
  );
  const result = lastForge ? `
    <div class="forge-result ${resultClass}">${esc(lastForge.summary || '')}</div>` : '';
  return `
    ${current}
    <div class="forge-actions">
      <button type="button" class="btn forge-btn" data-action="forge-run" ${state.arsenal.busy ? 'disabled' : ''}>锻造</button>
    </div>
    <p class="forge-take-hint ${item ? '' : 'is-empty'}">点击铁砧上的${esc(typeLabel)}图标，取走${esc(typeLabel)}</p>
    ${result}`;
}

function renderForgePanel(type) {
  const equip = state.equipment;
  const slotItemId = equip.forge_slots?.[type] || null;
  const item = slotItemId ? equipItemById(slotItemId) : null;
  const forgeCount = item ? Math.max(0, Number(item.forge_count) || 0) : 0;
  return `
    <section class="forge-panel">
      <div class="forge-stage is-idle" data-forge-stage
        data-forge-type="${attr(type)}"
        data-item-id="${attr(item ? item.id : '')}"
        data-item-name="${attr(item ? item.name : '')}"
        data-item-quality="${attr(item ? item.quality : '')}"
        data-forge-count="${forgeCount}"
        data-fail-chance="${forgeFailureChance(forgeCount)}"></div>
      <div class="forge-info" data-forge-info>
        ${renderForgeInfoInner(type)}
      </div>
    </section>`;
}

function runForgeWithFx() {
  if (state.arsenal.busy) return;
  window.ForgeFX?.unlockAudio?.();
  const type = state.arsenal.forgeType;
  const beforeSnap = forgeStageSnapshot(type);
  const stageEl = document.querySelector('[data-forge-stage]');
  if (!stageEl || typeof window.ForgeFX?.playForge !== 'function') {
    equipmentAction({ action: 'forge', type });
    return;
  }

  state.arsenal.busy = true;
  const runBtn = document.querySelector('[data-action="forge-run"]');
  if (runBtn) runBtn.disabled = true;

  let settled = false;
  const run = {
    type,
    aborted: false,
    revealed: false,
    pendingResult: null,
    get settled() { return settled; },
    set settled(value) { settled = value; },
    finalizeFallback(shouldRender = true) {
      if (settled) return;
      settled = true;
      if (activeForgeRun === run) activeForgeRun = null;
      const result = run.pendingResult;
      state.arsenal.busy = false;
      if (result?.ok && result.body) {
        state.equipment = result.body;
        applyUpdatedGenerals(result.body.generals || []);
      } else if (result && !result.ok) {
        showToast(result.errorText || '锻造失败');
      }
      if (shouldRender) render();
    },
  };
  activeForgeRun = run;

  const requestPromise = (async () => {
    try {
      const response = await fetch('/api/equipment', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action: 'forge', type }),
      });
      const body = await response.json();
      if (!response.ok || !body.ok) {
        throw new Error(body.error || `HTTP ${response.status}`);
      }
      return { ok: true, body };
    } catch (error) {
      return { ok: false, errorText: error.message || '装备操作失败' };
    }
  })();

  requestPromise.then((result) => {
    run.pendingResult = result;
    if (run.aborted && !settled) {
      run.finalizeFallback(true);
    }
  });

  const isSameForgeView = () => state.route === 'arsenal'
    && state.arsenal.tab === 'forge'
    && state.arsenal.forgeType === type;

  try {
    window.ForgeFX.playForge(stageEl, beforeSnap, requestPromise, {
      onReveal(body) {
        if (settled || run.aborted) return;
        if (body && typeof body === 'object') {
          state.equipment = body;
          applyUpdatedGenerals(body.generals || []);
          run.revealed = true;
        }
        const infoEl = document.querySelector('[data-forge-info]');
        if (infoEl && isSameForgeView()) {
          infoEl.innerHTML = renderForgeInfoInner(type);
          const innerRunBtn = infoEl.querySelector('[data-action="forge-run"]');
          if (innerRunBtn) innerRunBtn.disabled = true;
        }
        syncForgeStageDataset(stageEl.isConnected ? stageEl : document.querySelector('[data-forge-stage]'), type);
      },
      onDone(body) {
        if (settled || run.aborted) return;
        settled = true;
        if (activeForgeRun === run) activeForgeRun = null;
        if (body && typeof body === 'object') {
          state.equipment = body;
          if (!run.revealed) applyUpdatedGenerals(body.generals || []);
        }
        state.arsenal.busy = false;
        const infoEl = document.querySelector('[data-forge-info]');
        if (infoEl && isSameForgeView()) {
          infoEl.innerHTML = renderForgeInfoInner(type);
        }
        syncForgeStageDataset(stageEl.isConnected ? stageEl : document.querySelector('[data-forge-stage]'), type);
      },
      onError(errorText) {
        if (settled || run.aborted) return;
        settled = true;
        if (activeForgeRun === run) activeForgeRun = null;
        state.arsenal.busy = false;
        showToast(errorText || '锻造失败');
        render();
      },
    });
  } catch (error) {
    if (!settled && !run.aborted) {
      settled = true;
      if (activeForgeRun === run) activeForgeRun = null;
      state.arsenal.busy = false;
      showToast(error?.message || '锻造动画启动失败');
      render();
    }
  }
}

function renderForgeLayout() {
  const pending = renderEquipDataPending();
  if (pending) return pending;
  const activeType = state.arsenal.forgeType;
  return `
    <div class="forge-layout">
      <nav class="forge-types">
        ${equipTypes().map((type) => `
          <button type="button" class="forge-type ${activeType === type.id ? 'is-active' : ''}"
            data-action="forge-type" data-type="${attr(type.id)}">${esc(type.label)}</button>`).join('')}
      </nav>
      ${renderForgePanel(activeType)}
    </div>`;
}

// ---------- 库藏：选将 / 选装备 / 丢弃确认弹窗 ----------

function openEquipPickModal(itemId) {
  const item = equipItemById(itemId);
  if (!item) return;
  state.modal = { kind: 'equip-pick', itemId: item.id, itemType: item.type, query: '' };
  renderModal();
  window.setTimeout(() => {
    const input = document.querySelector('[data-picker-search]');
    if (input) input.focus();
  }, 0);
}

function renderEquipPickModal() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'equip-pick') return '';
  const item = equipItemById(modal.itemId);
  const title = item ? `选择穿戴「${item.name}」的武将` : '选择穿戴武将';
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel equip-pick-panel" role="dialog" aria-modal="true" aria-label="${attr(title)}">
        <header class="modal-head">
          <div>
            <p class="eyebrow">EQUIPMENT</p>
            <h2>${esc(title)}</h2>
            <p>每名武将每类装备限穿一件；穿戴后自动卸下原有同类装备。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="picker-toolbar">
          <input type="search" class="search-input" placeholder="搜索武将、阵营或来源"
            data-picker-search value="${attr(modal.query || '')}">
        </div>
        <div class="picker-list" id="picker-list">
          ${renderEquipPickList()}
        </div>
      </section>
    </div>`;
}

function renderEquipPickList() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'equip-pick') return '';
  const itemType = equipItemById(modal.itemId)?.type || modal.itemType || 'weapon';
  const typeLabel = equipTypeLabel(itemType);
  const query = String(modal.query || '').trim().toLowerCase();
  const holders = state.equipment?.holders || {};
  const list = state.catalog.generals.filter((general) => {
    if (!state.library.showTest && general.group === 'test') return false;
    if (!query) return true;
    return [general.name, general.faction, general.source_title, general.source]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  if (!list.length) return '<p class="picker-empty">没有匹配的武将。</p>';
  return list.map((general) => {
    const heldId = holders[general.uid]?.[itemType] || null;
    const held = heldId ? equipItemById(heldId) : null;
    const heldText = `当前${typeLabel}：${held ? held.name : '无'}`;
    return `
      <button type="button" class="equip-pick-general" data-action="equip-pick-apply" data-uid="${attr(general.uid)}">
        ${portraitHtml(general)}
        <span class="picker-general-copy">
          <strong>${esc(general.name)}</strong>
          <small class="equip-pick-held">${esc(heldText)}</small>
        </span>
      </button>`;
  }).join('');
}

function openEquipItemPickModal(uid, itemType) {
  const general = generalForUid(uid);
  if (!general) return;
  state.modal = {
    kind: 'equip-item-pick',
    uid,
    itemType: itemType || 'weapon',
    query: '',
    returnTo: state.modal?.kind === 'general-detail' ? state.modal : null,
  };
  renderModal();
  window.setTimeout(() => {
    const input = document.querySelector('[data-picker-search]');
    if (input) input.focus();
  }, 0);
}

// 武将详情装备槽点击：列出库中该类型全部装备（当前穿戴的排最前并标记）。
function renderEquipItemPickModal() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'equip-item-pick') return '';
  const general = generalForUid(modal.uid);
  const typeLabel = equipTypeLabel(modal.itemType);
  const title = general ? `为${general.name}选择${typeLabel}` : `选择${typeLabel}`;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel equip-item-panel" role="dialog" aria-modal="true" aria-label="${attr(title)}">
        <header class="modal-head">
          <div>
            <p class="eyebrow">EQUIPMENT</p>
            <h2>${esc(title)}</h2>
            <p>点击装备立即穿上；再次点击其他装备即完成更换。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="picker-toolbar">
          <input type="search" class="search-input" placeholder="搜索装备名称"
            data-picker-search value="${attr(modal.query || '')}">
        </div>
        <div class="picker-list" id="picker-list">
          ${renderEquipItemPickList()}
        </div>
      </section>
    </div>`;
}

function renderEquipItemPickList() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'equip-item-pick') return '';
  const query = String(modal.query || '').trim().toLowerCase();
  const currentId = state.equipment?.holders?.[modal.uid]?.[modal.itemType] || null;
  const items = (state.equipment?.items || [])
    .filter((item) => item.type === modal.itemType
      && (!query || String(item.name || '').toLowerCase().includes(query)));
  if (!items.length) return '<p class="picker-empty">库里没有该类型的装备。</p>';
  const sorted = [...items].sort((a, b) => {
    if (a.id === currentId) return -1;
    if (b.id === currentId) return 1;
    return equipQualityRank(b.quality) - equipQualityRank(a.quality)
      || String(a.id).localeCompare(String(b.id));
  });
  return sorted.map((item) => {
    const isCurrent = item.id === currentId;
    const holderName = item.holder
      ? (generalForUid(item.holder)?.name || item.holder) : '';
    return `
      <button type="button" class="equip-pick-item is-quality-${attr(item.quality)} ${isCurrent ? 'is-current' : ''}"
        data-action="equip-item-pick-apply" data-item-id="${attr(item.id)}">
        <span class="equip-glyph">${esc(equipTypeGlyph(item.type))}</span>
        <span class="equip-name">${esc(item.name)}</span>
        <span class="equip-attrs">${esc(equipAttrsText(item))}</span>
        ${renderEquipSkillTags(item)}
        <small class="equip-pick-held">${isCurrent ? '当前穿戴' : (holderName ? `持有者：${esc(holderName)}` : '未穿戴')}</small>
      </button>`;
  }).join('');
}

function renderEquipDiscardConfirmModal() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'equip-discard-confirm') return '';
  const item = equipItemById(modal.itemId);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel equip-confirm-panel" role="dialog" aria-modal="true" aria-label="丢弃装备">
        <header class="modal-head">
          <div><h2>丢弃装备</h2><p>丢弃后无法恢复。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <p class="confirm-message">确定丢弃「${esc(item?.name || '')}」吗？</p>
        <div class="confirm-actions">
          <button type="button" class="btn danger" data-action="equip-discard-confirm" data-item-id="${attr(modal.itemId)}">确认丢弃</button>
          <button type="button" class="btn ghost" data-action="close-modal">取消</button>
        </div>
      </section>
    </div>`;
}

function renderEquipmentTab(general) {
  const equip = state.equipment;
  const holders = equip?.holders?.[general.uid] || null;
  const slots = equipTypes().map((type) => {
    const heldId = holders?.[type.id] || null;
    const held = heldId ? equipItemById(heldId) : null;
    const slotClass = ['equip-slot', held ? 'is-filled' : '', held ? `is-quality-${attr(held.quality)}` : '']
      .filter(Boolean).join(' ');
    const tooltip = held
      ? `${type.label}：${held.name}（点击更换）`
      : `${type.label}：空（点击选择装备）`;
    return `
      <button type="button" class="${slotClass}" data-action="equip-slot-pick" data-type="${attr(type.id)}" title="${attr(tooltip)}">
        <span>${esc(type.glyph || String(type.label || '?').slice(0, 1))}</span>
        <small>${esc(type.label)}</small>
        <em class="equip-slot-name">${held ? esc(held.name) : '空'}</em>
      </button>`;
  }).join('');
  // 持有列表 = 该武将穿戴中的装备（「卸下」）+ 库中未被任何人穿戴的装备
  // （「穿戴」，最多 24 件，超出提示走装备槽选择）；被其他武将穿着的不列。
  const items = equip?.items || [];
  const typeThenQuality = (a, b) => {
    const typeOrder = (item) => equipTypes().findIndex((entry) => entry.id === item.type);
    return typeOrder(a) - typeOrder(b)
      || equipQualityRank(b.quality) - equipQualityRank(a.quality)
      || String(a.id).localeCompare(String(b.id));
  };
  const wornRow = (item) => `
    <li class="equip-owned-row">
      <span class="equip-glyph">${esc(equipTypeGlyph(item.type))}</span>
      <span class="equip-name is-quality-${attr(item.quality)}">${esc(item.name)}</span>
      <span class="equip-attrs">${esc(equipAttrsText(item))}</span>
      ${renderEquipSkillTags(item)}
      <span class="equip-owned-actions">
        <button type="button" class="equip-act" data-action="equip-unequip" data-item-id="${attr(item.id)}">卸下</button>
      </span>
    </li>`;
  const unwornRow = (item) => `
    <li class="equip-owned-row">
      <span class="equip-glyph">${esc(equipTypeGlyph(item.type))}</span>
      <span class="equip-name is-quality-${attr(item.quality)}">${esc(item.name)}</span>
      <span class="equip-attrs">${esc(equipAttrsText(item))}</span>
      ${renderEquipSkillTags(item)}
      <span class="equip-owned-actions">
        <button type="button" class="equip-act" data-action="equip-wear" data-item-id="${attr(item.id)}">穿戴</button>
      </span>
    </li>`;
  const worn = items.filter((item) => item.holder === general.uid).sort(typeThenQuality);
  const unworn = items.filter((item) => !item.holder).sort(typeThenQuality);
  const unwornShown = unworn.slice(0, EQUIP_OWNED_UNWORN_LIMIT);
  let ownedHtml;
  if (!items.length) {
    ownedHtml = '<p class="empty-note">暂无装备，前往「库藏」锻造第一件装备。</p>';
  } else if (!worn.length && !unworn.length) {
    ownedHtml = '<p class="empty-note">库中暂无可穿戴的装备。</p>';
  } else {
    ownedHtml = `
      <ul class="equip-owned">
        ${worn.map(wornRow).join('')}
        ${unwornShown.map(unwornRow).join('')}
      </ul>
      ${unworn.length > unwornShown.length
        ? '<div class="equip-owned-more">其余装备请点击上方装备槽选择</div>'
        : ''}`;
  }
  return `
    <div class="general-detail">
      <div class="detail-section">
        <div class="detail-title-row"><h3>装备</h3></div>
        <div class="equip-slots">${slots}</div>
      </div>
      <div class="detail-section">
        <h3>持有装备</h3>
        ${ownedHtml}
      </div>
    </div>`;
}

function pendingAllocationTotal(pending) {
  return Object.values(pending || {}).reduce(
    (sum, value) => sum + (Number(value) || 0), 0
  );
}

function renderPointsTab(general) {
  const modal = state.modal;
  const pending = modal?.pending || {};
  const level = generalLevel(general);
  const attributes = attributesAt(general, level);
  const info = freePointInfo(general);
  const pendingTotal = pendingAllocationTotal(pending);
  const rows = [
    ['attack', '武力'],
    ['defense', '统率'],
    ['intelligence', '智力'],
    ['speed', '速度'],
    ['politics', '政治'],
    ['charisma', '魅力'],
  ];
  return `
    <div class="general-detail">
      <div class="detail-section">
        <div class="detail-title-row"><h3>武将加点</h3></div>
        <div class="point-rows">
          ${rows.map(([key, label]) => {
            const current = attributes[key];
            const delta = Number(pending[key] || 0);
            const base = current == null ? 0 : Number(current);
            const showDelta = delta !== 0;
            return `
              <div class="point-row">
                <span class="point-label">${esc(label)}</span>
                <span class="point-values">
                  <strong>${current == null ? '—' : formatNumber(current)}</strong>
                  ${showDelta ? `
                    <span class="point-arrow">→</span>
                    <strong class="point-preview">${formatNumber(base + delta)}</strong>
                    <small class="point-delta">+${formatNumber(delta)}</small>` : ''}
                </span>
                <span class="point-actions">
                  <button type="button" class="point-btn" data-action="allocate-pending-point"
                    data-general-uid="${attr(general.uid)}" data-attribute="${key}" data-delta="-1"
                    title="撤销 1 点未保存分配" ${delta <= 0 ? 'disabled' : ''}>−</button>
                  <button type="button" class="point-btn point-btn-add" data-action="allocate-pending-point"
                    data-general-uid="${attr(general.uid)}" data-attribute="${key}" data-delta="1"
                    title="分配 1 点（长按连续分配）" ${info.available - pendingTotal <= 0 ? 'disabled' : ''}>＋</button>
                </span>
              </div>`;
          }).join('')}
        </div>
        <p class="point-remaining">剩余点数：<strong>${formatNumber(info.available - pendingTotal)}</strong>
          <small>（未保存 ${formatNumber(pendingTotal)} 点）</small></p>
        <div class="point-foot">
          <button type="button" class="btn mini-edit ghost" data-action="reset-general" data-general-uid="${attr(general.uid)}"
            title="洗点：重置为 1 级、零进阶并清空全部已分配自由点">洗点</button>
          <button type="button" class="btn mini-edit" data-action="save-pending-points" data-general-uid="${attr(general.uid)}"
            ${pendingTotal <= 0 ? 'disabled' : ''}>保存</button>
        </div>
      </div>
    </div>`;
}

// 武将标签：数据里写 true 即显示在列传页「生平」标题右侧（悬停显示说明）。
const GENERAL_TAG_DEFS = [
  { key: 'immortal', label: '仙人', note: '进入战斗后全属性 +30%' },
  { key: 'barbarian', label: '蛮族', note: '蛮族统领类战法判定（如象兵：部队每多 1 名蛮族武将结算的伤害额外降低 10%）' },
];

function generalTagChips(general) {
  const tags = GENERAL_TAG_DEFS.filter((def) => general[def.key]);
  if (!tags.length) return '';
  return `<div class="general-tags">${tags.map((def) => `
      <span class="general-tag" title="${attr(def.label)}：${attr(def.note)}">${esc(def.label)}</span>`).join('')}</div>`;
}

function renderBioTab(general) {
  const text = String(general.description || '').trim();
  return `
    <div class="general-detail">
      <div class="detail-section">
        <div class="detail-title-row">
          <div class="detail-title-lead">
            <h3>生平</h3>
            ${generalTagChips(general)}
          </div>
        </div>
        ${text
          ? `<div class="bio-text">${esc(text)}</div>`
          : '<p class="empty-note">暂无列传。可在编辑武将时补充描述。</p>'}
      </div>
    </div>`;
}

function renderGeneralDetailModal() {
  const general = generalByUid.get(state.modal?.uid);
  if (!general) {
    return `
      <div class="modal-backdrop" data-modal-backdrop>
        <section class="modal-panel general-detail-panel" role="dialog" aria-modal="true" aria-label="武将详情">
          <header class="modal-head">
            <div><h2>武将详情</h2><p>未找到该武将。</p></div>
            <button type="button" class="modal-close general-detail-close" data-action="close-general-detail" aria-label="关闭武将详情">×</button>
          </header>
        </section>
      </div>`;
  }
  const tab = state.modal?.tab || 'detail';
  const tabs = [
    ['detail', '详情'],
    ['equipment', '装备'],
    ['points', '加点'],
    ['bio', '列传'],
  ];
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel general-detail-panel" role="dialog" aria-modal="true" aria-label="${attr(general.name)}详情">
        <header class="modal-head">
          <div class="detail-modal-title">
            <p class="eyebrow">GENERAL DOSSIER</p>
            <h2>武将</h2>
            <p>${esc(general.name)} · ${esc(general.source_title)}</p>
          </div>
          <button type="button" class="modal-close general-detail-close" data-action="close-general-detail" aria-label="关闭武将详情" title="关闭武将详情">×</button>
        </header>
        <div class="general-detail-layout">
          <aside class="detail-portrait-col">
            <div class="detail-portrait-frame"
              data-action="open-portrait-page" data-general-uid="${attr(general.uid)}"
              role="button" tabindex="0" title="点击进入立绘页，管理原皮 / 典藏 / 皮肤">
              ${portraitHtml(general, true)}
              <div class="detail-faction-badge" data-faction="${attr(general.faction || '未')}" aria-label="阵营 ${attr(general.faction || '未标注')}">${esc(general.faction ? general.faction.slice(0, 1) : '将')}</div>
              <div class="skin-flag-buttons">
                <button type="button" class="skin-flag-btn ${general.collection_skin ? 'is-active' : ''}"
                  data-action="activate-collection" data-general-uid="${attr(general.uid)}"
                  title="激活典藏皮肤：立绘切为典藏（无典藏则切原皮），并获得 10 点自由属性点"
                  ${general.collection_skin ? 'disabled' : ''}>典</button>
                <button type="button" class="skin-flag-btn ${general.dynamic_skin ? 'is-active' : ''}"
                  data-action="activate-dynamic" data-general-uid="${attr(general.uid)}"
                  title="激活动态皮肤：不改变立绘，获得 10 点自由属性点"
                  ${general.dynamic_skin ? 'disabled' : ''}>动</button>
              </div>
              <div class="detail-portrait-overlay">
                <div class="detail-portrait-shield" data-portrait-shield>
                  <strong class="detail-portrait-name">${esc(general.name)}</strong>
                  <div class="general-detail-stars">${renderStarCircles(general)}</div>
                </div>
              </div>
            </div>
          </aside>
          <div class="detail-cost-banner" aria-label="御值 ${general.command_cost == null ? '未标注' : attr(general.command_cost)}"><span>御</span><strong>${general.command_cost == null ? '—' : esc(general.command_cost)}</strong></div>
          <div class="detail-tab-panel ${tab === 'points' ? 'is-points-tab' : ''}">${renderGeneralDetail(general, tab)}</div>
          <nav class="detail-tab-rail" role="tablist" aria-label="武将信息页签">
            ${tabs.map(([value, label]) => `
              <button type="button" role="tab" aria-selected="${tab === value}"
                class="detail-tab ${tab === value ? 'is-active' : ''}"
                data-action="detail-tab" data-tab="${value}">${label}</button>`).join('')}
          </nav>
        </div>
      </section>
    </div>`;
}

function detailStat(label, value, allowHtml = false) {
  return `<div class="stat-item" data-stat="${attr(label)}"><span>${esc(label)}</span><strong>${allowHtml ? value : esc(value)}</strong></div>`;
}

function bindPortraitShield() {
  const shield = modalRoot.querySelector('[data-portrait-shield]');
  if (!shield) return;
  shield.addEventListener('click', (event) => {
    // 仅放行 shield 内部自带动作的元素（进阶星环）；其余姓名区域拦截冒泡，
    // 不让 closest 爬到立绘卡外层的 open-portrait-page。
    const actionNode = event.target.closest('[data-action]');
    if (actionNode && shield.contains(actionNode)) return;
    event.stopPropagation();
  });
}

async function openPortraitPage(uid) {
  state.modal = { kind: 'portrait-page', uid, portraits: null, error: '' };
  renderModal();
  try {
    const response = await fetch(
      `/api/portraits?uid=${encodeURIComponent(uid)}`
    );
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (state.modal?.kind === 'portrait-page' && state.modal.uid === uid) {
      state.modal.portraits = payload.portraits;
      renderModal();
    }
  } catch (error) {
    if (state.modal?.kind === 'portrait-page') {
      state.modal.error = error.message || '立绘读取失败';
      renderModal();
    }
  }
}

function choosePortraitKind(kind) {
  const modal = state.modal;
  if (!modal || modal.kind !== 'portrait-add') return;
  if (kind === '皮肤') {
    state.modal = {
      kind: 'portrait-skin-name',
      uid: modal.uid,
      returnTo: { kind: 'portrait-page', uid: modal.uid, portraits: modal.portraits },
      skinName: '',
    };
    renderModal();
    return;
  }
  pickPortraitFile(modal.uid, kind);
}

function pickPortraitFile(uid, kind, skinName = '') {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'image/png,image/jpeg,image/webp';
  input.onchange = async () => {
    const file = input.files && input.files[0];
    if (!file) return;
    if (file.size > 6 * 1024 * 1024) {
      showToast('图片不能超过 6MB。');
      return;
    }
    const previous = state.modal;
    const returnTo = previous && previous.returnTo
      ? previous.returnTo
      : { kind: 'portrait-page', uid, portraits: null };
    try {
      const dataUrl = await fileAsDataUrl(file);
      openPortraitCrop(uid, kind, skinName, dataUrl, file.type, returnTo);
    } catch (error) {
      showToast(error.message || '图片读取失败');
    }
  };
  input.click();
}

function openPortraitCrop(uid, portraitKind, skinName, dataUrl, fileType, returnTo) {
  state.modal = {
    kind: 'portrait-crop',
    uid,
    portraitKind,
    skinName,
    dataUrl,
    fileType: fileType || '',
    crop: null,
    busy: false,
    returnTo: returnTo || { kind: 'portrait-page', uid, portraits: null },
  };
  renderModal();
}

function defaultPortraitCrop(naturalWidth, naturalHeight) {
  // 4:3（高:宽）展示区域：取能放进原图的最大居中区域，归一化存储。
  let cropWidth = naturalWidth;
  let cropHeight = Math.round(naturalWidth * 4 / 3);
  if (cropHeight > naturalHeight) {
    cropHeight = naturalHeight;
    cropWidth = Math.round(naturalHeight * 3 / 4);
  }
  return {
    x: (naturalWidth - cropWidth) / 2 / naturalWidth,
    y: (naturalHeight - cropHeight) / 2 / naturalHeight,
    w: cropWidth / naturalWidth,
    h: cropHeight / naturalHeight,
  };
}

function bindPortraitCrop() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'portrait-crop') return;
  const image = modalRoot.querySelector('[data-crop-image]');
  const stage = modalRoot.querySelector('[data-crop-stage]');
  const frame = modalRoot.querySelector('[data-crop-frame]');
  if (!image || !stage || !frame) return;

  const layout = () => {
    if (!modal.crop || !stage.offsetWidth || !stage.offsetHeight) return;
    frame.style.display = 'block';
    frame.style.left = `${modal.crop.x * stage.offsetWidth}px`;
    frame.style.top = `${modal.crop.y * stage.offsetHeight}px`;
    frame.style.width = `${modal.crop.w * stage.offsetWidth}px`;
    frame.style.height = `${modal.crop.h * stage.offsetHeight}px`;
  };
  const ensureCrop = () => {
    if (!modal.crop && image.naturalWidth && image.naturalHeight) {
      modal.crop = defaultPortraitCrop(image.naturalWidth, image.naturalHeight);
    }
    layout();
  };

  image.addEventListener('load', ensureCrop);
  ensureCrop();

  let drag = null;
  stage.addEventListener('pointerdown', (event) => {
    if (!modal.crop || modal.busy) return;
    drag = { pointerId: event.pointerId, x: event.clientX, y: event.clientY };
    stage.setPointerCapture(event.pointerId);
    event.preventDefault();
  });
  stage.addEventListener('pointermove', (event) => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const scaleX = stage.offsetWidth || 1;
    const scaleY = stage.offsetHeight || 1;
    const deltaX = (event.clientX - drag.x) / scaleX;
    const deltaY = (event.clientY - drag.y) / scaleY;
    drag.x = event.clientX;
    drag.y = event.clientY;
    modal.crop.x = clamp(modal.crop.x + deltaX, 0, 1 - modal.crop.w);
    modal.crop.y = clamp(modal.crop.y + deltaY, 0, 1 - modal.crop.h);
    layout();
  });
  const endDrag = (event) => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    stage.releasePointerCapture(event.pointerId);
    drag = null;
  };
  stage.addEventListener('pointerup', endDrag);
  stage.addEventListener('pointercancel', endDrag);
}

async function confirmPortraitCrop() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'portrait-crop' || modal.busy) return;
  const image = modalRoot.querySelector('[data-crop-image]');
  if (!image || !image.complete || !image.naturalWidth) {
    showToast('图片尚未加载完成。');
    return;
  }
  const naturalWidth = image.naturalWidth;
  const naturalHeight = image.naturalHeight;
  const crop = modal.crop || defaultPortraitCrop(naturalWidth, naturalHeight);
  // 4:3（高:宽）：以宽为基准换算像素高度，避免取整破坏比例。
  const cropWidthPx = Math.max(1, Math.round(crop.w * naturalWidth));
  const cropHeightPx = Math.max(1, Math.round(cropWidthPx * 4 / 3));
  const sx = clamp(Math.round(crop.x * naturalWidth), 0, naturalWidth - 1);
  const sy = clamp(
    Math.round(crop.y * naturalHeight),
    0,
    Math.max(0, naturalHeight - cropHeightPx)
  );
  modal.busy = true;
  renderModal();
  try {
    const canvas = document.createElement('canvas');
    canvas.width = cropWidthPx;
    canvas.height = cropHeightPx;
    const context = canvas.getContext('2d');
    context.drawImage(
      image,
      sx,
      sy,
      Math.min(cropWidthPx, naturalWidth - sx),
      Math.min(cropHeightPx, naturalHeight - sy),
      0,
      0,
      cropWidthPx,
      cropHeightPx
    );
    // 全透明检测：alpha 全 0 的图导入后只会露出页面底色（看似纯蓝/纯黑）。
    const pixels = context.getImageData(0, 0, cropWidthPx, cropHeightPx).data;
    let hasVisiblePixel = false;
    for (let i = 3; i < pixels.length; i += 4) {
      if (pixels[i] !== 0) {
        hasVisiblePixel = true;
        break;
      }
    }
    if (!hasVisiblePixel) {
      throw new Error('图片内容完全透明，无法作为立绘导入。');
    }
    const mime = modal.fileType === 'image/jpeg' ? 'image/jpeg' : 'image/png';
    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob(
        (result) => (result
          ? resolve(result)
          : reject(new Error('图片裁切失败'))),
        mime,
        mime === 'image/jpeg' ? 0.92 : undefined
      );
    });
    if (blob.size > 6 * 1024 * 1024) {
      throw new Error('裁切后的图片超过 6MB，请换用更小的图片。');
    }
    const dataUrl = await blobAsDataUrl(blob);
    await uploadPortrait(
      modal.uid,
      modal.portraitKind,
      modal.skinName,
      String(dataUrl).split(',')[1] || ''
    );
  } catch (error) {
    showToast(error.message || '立绘裁切失败');
    modal.busy = false;
    renderModal();
  }
}

function cancelPortraitCrop() {
  const modal = state.modal;
  if (!modal || modal.kind !== 'portrait-crop') return;
  const returnTo = modal.returnTo;
  if (returnTo && returnTo.portraits) {
    state.modal = returnTo;
    renderModal();
    return;
  }
  openPortraitPage(modal.uid);
}

async function uploadPortrait(uid, kind, skinName, base64) {
  state.modal = { kind: 'portrait-page', uid, portraits: null, busy: true };
  renderModal();
  try {
    const response = await fetch('/api/general/portrait', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        uid,
        kind,
        skin_name: skinName,
        data_base64: base64,
      }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (payload.general) {
      applyUpdatedGeneral(payload.general);
    }
    state.modal = { kind: 'portrait-page', uid, portraits: payload.portraits };
    renderModal();
    render();
    showToast(`立绘已导入：${payload.saved}`, 'success');
  } catch (error) {
    showToast(error.message || '立绘导入失败');
    await openPortraitPage(uid);
  }
}

async function removePortrait(uid, file) {
  const modal = state.modal;
  if (!modal || !['portrait-page', 'portrait-delete-confirm'].includes(modal.kind)) return;
  try {
    const response = await fetch('/api/general/portrait/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ uid, file }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (payload.general) {
      applyUpdatedGeneral(payload.general);
    }
    state.modal = {
      kind: 'portrait-page',
      uid,
      portraits: payload.portraits,
      expandedFile: modal.expandedFile === file ? null : modal.expandedFile || null,
    };
    renderModal();
    render();
    showToast(`立绘已移除：${payload.deleted}`, 'success');
  } catch (error) {
    showToast(error.message || '立绘移除失败');
    await openPortraitPage(uid);
  }
}

function currentPortraitFile(general) {
  // image 形如 "/api/portrait?file=SP马超.png"；取文件名与立绘卡比对。
  const match = String(general?.image || '').match(/[?&]file=([^&]+)/);
  return match ? decodeURIComponent(match[1]) : '';
}

async function requestTroopTreasure(payload) {
  const response = await fetch('/api/general/troop-treasure', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const body = await response.json();
  if (!response.ok || !body.ok) {
    throw new Error(body.error || `HTTP ${response.status}`);
  }
  applyUpdatedGenerals(body.generals || []);
  return body;
}

function applyUpdatedGenerals(updatedList) {
  (updatedList || []).forEach((updated) => applyUpdatedGeneral(updated));
}

async function chooseTreasureGeneral(uid) {
  const modal = state.modal;
  if (!modal || modal.kind !== 'treasure-pick') return;
  const general = generalByUid.get(uid);
  if (!general) return;
  try {
    const payload = await requestTroopTreasure({
      uid,
      troop_type: modal.troop,
      slot: modal.slot,
    });
    // 装备成功：回到兵种宝物弹窗（选择器 × / Esc 同样只退回这一层）。
    state.modal = modal.returnTo || { kind: 'troop-treasure', troop: modal.troop };
    renderModal();
    showToast(
      `${general.name} ${troopLabel(modal.troop)}适性 ${payload.from} → ${payload.to}`,
      'success'
    );
  } catch (error) {
    showToast(error.message || '装备兵种宝物失败');
  }
}

async function removeTreasureGeneral(uid) {
  const general = generalByUid.get(uid);
  if (!general || !general.troop_treasure) return;
  const troop = general.troop_treasure;
  const before = (general.aptitudes || {})[troop] || '—';
  try {
    const payload = await requestTroopTreasure({ uid });
    renderModal();
    const updated = payload.generals?.find((item) => item.uid === uid);
    const after = (updated?.aptitudes || {})[troop] || '—';
    showToast(`${general.name} ${troopLabel(troop)}适性 ${before} → ${after}`);
  } catch (error) {
    showToast(error.message || '卸下兵种宝物失败');
  }
}

async function requestSkinFlag(uid, flag) {
  const response = await fetch('/api/general/skin-flag', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ uid, flag }),
  });
  const payload = await response.json();
  if (!response.ok || !payload.ok) {
    throw new Error(payload.error || `HTTP ${response.status}`);
  }
  if (payload.general) {
    applyUpdatedGeneral(payload.general);
  }
  return payload;
}

async function activateSkinFlag(uid, flag) {
  const general = generalByUid.get(uid);
  if (!general) return;
  if (flag === 'collection' && general.collection_skin) return;
  if (flag === 'dynamic' && general.dynamic_skin) return;
  const label = flag === 'collection' ? '典藏' : '动态';
  try {
    const payload = await requestSkinFlag(uid, flag);
    if (state.modal?.kind === 'general-detail' && state.modal.uid === uid) {
      renderModal();
    } else {
      render();
    }
    showToast(
      payload.changed === false
        ? `${label}皮肤已处于激活状态。`
        : `${label}皮肤已激活，自由属性点上限 +10。`,
      'success'
    );
  } catch (error) {
    showToast(error.message || `${label}皮肤激活失败`);
  }
}

async function selectPortraitFromPage(uid, file) {
  try {
    const response = await fetch('/api/general/portrait/select', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ uid, file }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) {
      throw new Error(payload.error || `HTTP ${response.status}`);
    }
    if (payload.general) {
      applyUpdatedGeneral(payload.general);
    }
    const modal = state.modal;
    if (modal?.kind === 'portrait-page' && modal.uid === uid) {
      state.modal = {
        kind: 'portrait-page',
        uid,
        portraits: payload.portraits || [],
        expandedFile: modal.expandedFile || null,
      };
      renderModal();
    }
    render();
    const item = (payload.portraits || []).find(
      (entry) => entry.file === file
    );
    showToast(`已切换为「${item?.label || file}」立绘。`, 'success');
  } catch (error) {
    showToast(error.message || '立绘切换失败');
  }
}

function renderPortraitPageModal() {
  const modal = state.modal;
  const general = generalByUid.get(modal.uid);
  if (!general) {
    return `
      <div class="modal-backdrop" data-modal-backdrop>
        <section class="modal-panel portrait-page-panel" role="dialog" aria-modal="true" aria-label="武将立绘">
          <header class="modal-head">
            <div><h2>武将立绘</h2><p>未找到该武将。</p></div>
            <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
          </header>
        </section>
      </div>`;
  }
  const portraits = modal.portraits;
  return `
    ${renderPortraitLightbox(modal)}
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel portrait-page-panel" role="dialog" aria-modal="true" aria-label="${attr(general.name)}立绘">
        <header class="modal-head">
          <div>
            <p class="eyebrow">GENERAL ART</p>
            <h2>立绘 · ${esc(general.name)}</h2>
            <p>原皮与典藏自动命名，皮肤手动命名；点击「＋」导入图片。</p>
          </div>
          <div class="modal-head-actions">
            <button type="button" class="back-btn" data-action="portrait-back" title="返回武将详情">← 返回</button>
            <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
          </div>
        </header>
        <div class="portrait-page-body">
          ${modal.error ? `<p class="empty-note">${esc(modal.error)}</p>` : ''}
          ${portraits === null ? '<p class="empty-note">立绘读取中……</p>' : `
            <div class="portrait-page-grid">
              ${portraits.map((item) => {
                const isCurrent = item.file === currentPortraitFile(general);
                const blockOriginal = item.kind === '原皮'
                  && (general.collection_skin || general.dynamic_skin);
                return `
                <figure class="portrait-card ${isCurrent ? 'is-current' : ''}"
                  data-action="portrait-expand" data-file="${attr(item.file)}"
                  tabindex="0" role="button" title="点击展开查看大图">
                  <button type="button" class="portrait-remove-btn" data-action="portrait-remove"
                    data-file="${attr(item.file)}" data-general-uid="${attr(modal.uid)}"
                    aria-label="移除外观：${attr(item.label)}" title="移除该外观">×</button>
                  <img src="${attr(item.url)}" alt="${attr(item.label)}">
                  <figcaption>
                    <span class="type-chip">${esc(item.kind)}</span>
                    <span>${esc(item.label)}</span>
                    ${isCurrent
                      ? '<span class="portrait-current-tag">当前</span>'
                      : `<button type="button" class="portrait-select-btn" data-action="portrait-select"
                          data-general-uid="${attr(modal.uid)}" data-file="${attr(item.file)}"
                          ${blockOriginal ? 'disabled title="典藏/动态已激活，不能切换回原皮"' : 'title="切换为当前展示立绘"'}>切换</button>`}
                  </figcaption>
                </figure>`;
              }).join('')}
              <button type="button" class="portrait-add-card" data-action="portrait-add" title="导入立绘">
                <span class="portrait-add-plus">＋</span>
                <small>导入立绘</small>
              </button>
            </div>`}
        </div>
      </section>
    </div>`;
}

function renderPortraitLightbox(modal) {
  if (!modal.expandedFile) return '';
  const item = (modal.portraits || []).find(
    (entry) => entry.file === modal.expandedFile
  );
  if (!item) return '';
  const general = generalByUid.get(modal.uid) || { name: '' };
  return `
    <div class="portrait-lightbox" data-action="portrait-collapse"
      role="button" tabindex="0" aria-label="关闭大图" title="点击空白处关闭">
      <figure class="portrait-lightbox-figure">
        <button type="button" class="modal-close portrait-lightbox-close"
          data-action="portrait-collapse" aria-label="关闭大图" title="关闭大图">×</button>
        <img src="${attr(item.url)}" alt="${attr(item.label)}">
        <figcaption>
          <span class="type-chip">${esc(item.kind)}</span>
          <span>${esc(item.label)}</span>
          <small>${esc(general.name)}</small>
        </figcaption>
      </figure>
    </div>`;
}

function renderPortraitCropModal() {
  const modal = state.modal;
  const general = generalByUid.get(modal.uid) || { name: '' };
  const kindLabel = modal.portraitKind === '皮肤' && modal.skinName
    ? `皮肤「${modal.skinName}」`
    : modal.portraitKind;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel portrait-crop-panel" role="dialog" aria-modal="true" aria-label="裁切立绘预览">
        <header class="modal-head">
          <div>
            <p class="eyebrow">PORTRAIT CROP</p>
            <h2>裁切立绘预览</h2>
            <p>为「${esc(general.name)}」导入${esc(kindLabel)}；拖动虚线框调整裁切区域。</p>
          </div>
          <button type="button" class="modal-close" data-action="portrait-crop-cancel" aria-label="取消导入" title="取消导入">×</button>
        </header>
        <div class="portrait-crop-body">
          <div class="portrait-crop-stage" data-crop-stage>
            <img data-crop-image src="${attr(modal.dataUrl)}" alt="立绘裁切预览" draggable="false">
            <div class="portrait-crop-frame" data-crop-frame aria-hidden="true"></div>
          </div>
          <p class="portrait-crop-hint">虚线框为网页端实际展示的 4:3（高:宽）区域，导入时裁掉框外部分。</p>
          <div class="portrait-crop-actions">
            <button type="button" class="btn primary" data-action="portrait-crop-confirm"
              ${modal.busy ? 'disabled' : ''}>${modal.busy ? '导入中……' : '确认导入'}</button>
            <button type="button" class="btn ghost" data-action="portrait-crop-repick"
              ${modal.busy ? 'disabled' : ''}>重新选择</button>
            <button type="button" class="btn ghost" data-action="portrait-crop-cancel"
              ${modal.busy ? 'disabled' : ''}>取消</button>
          </div>
        </div>
      </section>
    </div>`;
}

function renderPortraitDeleteConfirmModal() {
  const modal = state.modal;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel confirm-panel" role="dialog" aria-modal="true" aria-label="确认删除立绘">
        <header class="modal-head">
          <div><p class="eyebrow">PORTRAIT DELETE</p><h2>确认删除立绘</h2></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <p class="confirm-message">确认删除「${esc(modal.label || modal.file)}」吗？</p>
        <div class="confirm-actions">
          <button type="button" class="btn danger" data-action="portrait-delete-confirm">确认删除</button>
          <button type="button" class="btn ghost" data-action="close-modal">取消</button>
        </div>
      </section>
    </div>`;
}

function renderPortraitAddModal() {
  const modal = state.modal;
  const general = generalByUid.get(modal.uid) || { name: '' };
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel portrait-choice-panel" role="dialog" aria-modal="true" aria-label="选择立绘类型">
        <header class="modal-head">
          <div>
            <p class="eyebrow">NEW PORTRAIT</p>
            <h2>选择立绘类型</h2>
            <p>为「${esc(general.name)}」导入立绘，选择后打开文件选择器。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="portrait-choice-body">
          <button type="button" class="btn primary portrait-choice" data-action="portrait-choice" data-kind="原皮">
            <strong>原皮</strong>
            <small>自动命名为「${esc(general.name)}」</small>
          </button>
          <button type="button" class="btn ghost portrait-choice" data-action="portrait-choice" data-kind="典藏">
            <strong>典藏</strong>
            <small>自动命名为「${esc(general.name)}-典藏」</small>
          </button>
          <button type="button" class="btn ghost portrait-choice" data-action="portrait-choice" data-kind="皮肤">
            <strong>皮肤</strong>
            <small>手动命名皮肤名称</small>
          </button>
        </div>
      </section>
    </div>`;
}

function renderPortraitSkinNameModal() {
  const modal = state.modal;
  const general = generalByUid.get(modal.uid) || { name: '' };
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel portrait-choice-panel" role="dialog" aria-modal="true" aria-label="命名皮肤">
        <header class="modal-head">
          <div>
            <p class="eyebrow">SKIN NAME</p>
            <h2>皮肤命名</h2>
            <p>皮肤将保存为「${esc(general.name)}-皮肤名」。</p>
          </div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button>
        </header>
        <div class="portrait-choice-body">
          <input type="text" class="search-input" data-portrait-skin
            value="${attr(modal.skinName || '')}" placeholder="输入皮肤名称" maxlength="40">
          <button type="button" class="btn primary" data-action="portrait-skin-confirm">下一步：选择图片</button>
        </div>
      </section>
    </div>`;
}

function renderSkillDetail(skill, clickable = false) {
  const content = `
    <div class="skill-detail-head">
      <strong>${esc(skill.name)}</strong>
      <span class="type-chip type-${skill.type.toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
      <span class="rate">${percent(skill.activation_chance)}</span>
    </div>
    <p>${esc(skill.description || '无')}</p>
    ${skill.restriction_text ? `<small>${esc(skill.restriction_text)}</small>` : ''}`;
  if (!clickable) {
    return `<div class="skill-detail">${content}</div>`;
  }
  return `
    <button type="button" class="skill-detail is-clickable"
      data-action="show-skill-detail" data-skill-uid="${attr(skill.uid)}">
      ${content}
    </button>`;
}

function renderSkillLibrary() {
  const query = String(state.library.skillQuery || '').trim().toLowerCase();
  const type = state.library.skillType || 'ALL';
  const list = allSkills().filter((skill) => {
    // 默认隐藏测试分类（隐/显切换控制）。
    if (!state.library.showTest && skill.group === 'test') return false;
    if (type !== 'ALL' && skill.type !== type) return false;
    if (!query) return true;
    return [
      skill.name,
      skill.id,
      skill.description,
      skill.source_title,
      skill.type_label,
      skill.restriction_text,
      skillTagText(skill),
    ]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(query));
  });
  const groups = libraryGroups(list);
  const renderRow = (skill) => {
    const expanded = state.library.expandedSkill === skill.uid;
    return `
      <tr class="skill-row ${expanded ? 'is-expanded' : ''}"
        data-action="toggle-skill-detail" data-skill-uid="${attr(skill.uid)}"
        tabindex="0" role="button" aria-expanded="${expanded}">
        <td class="col-name">
          <strong>${esc(skill.name)}</strong>
          <small>${esc(skill.id)} · ${esc(skill.source_title)}</small>
        </td>
        <td class="col-type">
          <span class="type-chip type-${skill.type.toLowerCase()}">${esc(skillTypeLabel(skill))}</span>
          ${skill.restriction_text ? `<small>${esc(skill.restriction_text)}</small>` : ''}
        </td>
        <td class="col-rate">${percent(skill.activation_chance)}</td>
        <td class="col-desc">${renderSkillTags(skill)}</td>
      </tr>
      ${expanded ? `
        <tr class="skill-expanded-row">
          <td colspan="4">${renderSkillExpanded(skill)}</td>
        </tr>` : ''}`;
  };
  return `
    <section class="library-page">
      ${renderLibraryHead('skills', '战法库', 'SKILL ARCHIVE', `${list.length} / ${allSkills().length} 个战法`)}
      <p class="library-tip">未展开时显示战法标签；点击任意条目展开中文介绍。</p>
      ${groups.map((group) => `
        <section class="library-group">
          ${renderLibraryGroupHead('skills', group.id, group.label, `${group.items.length} 个战法`)}
          ${groupCollapsed('skills', group.id) ? '' : `
          <div class="skill-table-wrap">
            <table class="skill-table">
              <thead>
                <tr>
                  <th class="col-name">战法名称</th>
                  <th class="col-type">类型</th>
                  <th class="col-rate">发动概率</th>
                  <th class="col-desc">战法标签</th>
                </tr>
              </thead>
              <tbody>
                ${group.items.map(renderRow).join('')}
              </tbody>
            </table>
          </div>`}
        </section>`).join('')}
      ${list.length ? '' : '<p class="empty-note">没有匹配的战法。</p>'}
    </section>`;
}

function renderSkillExpanded(skill) {
  return `
    <div class="skill-expanded">
      <div class="skill-expanded-copy">
        <span class="eyebrow">WAR MANUAL</span>
        <h3>${esc(skill.name)}</h3>
        <p>${esc(skill.description || '无')}</p>
      </div>
      <div class="skill-expanded-meta">
        ${detailStat('类型', skillTypeLabel(skill))}
        ${detailStat('发动概率', percent(skill.activation_chance))}
        ${detailStat('来源', skill.source_title)}
        ${skill.restriction_text ? detailStat('使用条件', skill.restriction_text) : ''}
      </div>
    </div>`;
}

const REASON_LABELS = {
  COMMANDER_DEFEATED: '敌方主将阵亡',
  MAX_ROUNDS: '达到最大回合数',
  DRAW: '双方战平',
};

const REPORT_ROUND_LABELS = ['', '一', '二', '三', '四', '五', '六', '七', '八'];

function reportSourceText(result) {
  if (state.reportDetail === 'simple') {
    return result.report_text_simple || result.report_text || '';
  }
  return result.report_text || '';
}

function splitReportPages(text) {
  const pages = [];
  let current = { key: 'pre', label: '准', lines: [] };
  const lines = String(text || '').split('\n');
  for (const line of lines) {
    const match = line.match(/^—— 第 (\d+) 回合 ——$/);
    if (match) {
      pages.push(current);
      const round = parseInt(match[1], 10);
      current = {
        key: 'r' + round,
        label: REPORT_ROUND_LABELS[round] || String(round),
        lines: [line],
      };
      continue;
    }
    current.lines.push(line);
  }
  pages.push(current);
  return pages;
}

function renderReportLine(line, page) {
  const classes = [];
  let keyAttr = '';
  let text = line;
  if (/^—— 第 \d+ 回合 ——$/.test(line)) {
    // v4.89 §10.1：文字去掉两侧"——"，线由 CSS 画满整行、文字居中。
    classes.push('is-round-head');
    keyAttr = ` data-round-key="${page.key}"`;
    text = line.replace(/^——\s*/, '').replace(/\s*——$/, '');
  } else if (/^第 \d+ 回合结束/.test(line)) {
    classes.push('is-round-tail');
  } else if (/^(.+) 开始行动$/.test(line)) {
    // v4.89 §10.2：武将行动小节标题（上方虚线由 CSS 分隔）。
    classes.push('is-action-head');
    text = `${line.replace(/ 开始行动$/, '')}行动阶段开始`;
  }
  const cls = classes.length ? ` ${classes.join(' ')}` : '';
  return `<div class="report-line${cls}"${keyAttr}>${esc(text) || '&nbsp;'}</div>`;
}

function renderRoundPager(result) {
  const pages = splitReportPages(reportSourceText(result));
  if (!pages.length) return '';
  const index = Math.max(0, Math.min(state.reportPage, pages.length - 1));
  const current = pages[index];
  return `
    <div class="report-round-pager" role="group" aria-label="回合切换">
      <button type="button" class="report-round-arrow" data-action="report-page"
        data-page="${index - 1}" aria-label="上一回合" ${index <= 0 ? 'disabled' : ''}>▲</button>
      <span class="report-round-current" aria-label="当前回合">${esc(current.label)}</span>
      <button type="button" class="report-round-arrow" data-action="report-page"
        data-page="${index + 1}" aria-label="下一回合" ${index >= pages.length - 1 ? 'disabled' : ''}>▼</button>
    </div>`;
}

function renderReportSection(result) {
  const pages = splitReportPages(reportSourceText(result));
  if (!pages.length || (pages.length === 1 && !pages[0].lines.join('').trim())) {
    return '<div class="report-text">暂无战报</div>';
  }
  if (state.reportPage >= pages.length) state.reportPage = pages.length - 1;
  const shownPages = state.reportLayout === 'paged'
    ? [pages[Math.max(0, state.reportPage)]]
    : pages;
  const bodyHtml = shownPages
    .map((page) => page.lines.map((line) => renderReportLine(line, page)).join(''))
    .join('');
  return `
    <div class="report-wrap">
      <div class="report-text" data-report-scroll>${bodyHtml}</div>
      <div class="report-toolbar">
        <button type="button" class="report-toggle" data-action="report-layout" data-layout="${state.reportLayout === 'paged' ? 'continuous' : 'paged'}" aria-label="分页或连续">
          <span class="report-toggle-half${state.reportLayout === 'paged' ? ' is-active' : ''}">分页</span>
          <span class="report-toggle-half${state.reportLayout === 'continuous' ? ' is-active' : ''}">连续</span>
        </button>
        <button type="button" class="report-toggle" data-action="report-detail" data-detail="${state.reportDetail === 'full' ? 'simple' : 'full'}" aria-label="详或简">
          <span class="report-toggle-half${state.reportDetail === 'full' ? ' is-active' : ''}">详</span>
          <span class="report-toggle-half${state.reportDetail === 'simple' ? ' is-active' : ''}">简</span>
        </button>
        ${renderRoundPager(result)}
      </div>
    </div>`;
}

function renderReportJumpBar(result) {
  const pages = splitReportPages(reportSourceText(result));
  return `
    <div class="report-page-jump" role="group" aria-label="回合跳转">
      ${pages.map((page, index) => `
        <button type="button" class="report-jump-btn${state.reportLayout === 'paged' && state.reportPage === index ? ' is-active' : ''}" data-action="report-page" data-page="${index}">${esc(page.label)}</button>`).join('')}
    </div>`;
}

function focusReportPage(pageIndex) {
  const el = modalRoot.querySelector('[data-report-scroll]');
  if (!el) return;
  if (state.reportLayout === 'paged') {
    el.scrollTop = 0;
    return;
  }
  // 连续模式：同步 scrollTop 定位（内嵌浏览器上 rAF/scrollIntoView 组合
  // 不生效，同步几何计算可靠）。
  const key = pageIndex <= 0 ? 'pre' : 'r' + pageIndex;
  const target = modalRoot.querySelector(`[data-round-key="${key}"]`);
  if (target) {
    const delta = target.getBoundingClientRect().top
      - el.getBoundingClientRect().top;
    el.scrollTop = Math.max(0, el.scrollTop + delta);
  }
}

function gotoReportPage(page) {
  const result = state.result;
  if (!result) return;
  const pages = splitReportPages(reportSourceText(result));
  const clamped = Math.max(0, Math.min(pages.length - 1, page));
  if (clamped === state.reportPage) return;
  state.reportPage = clamped;
  renderModal();
  focusReportPage(clamped);
}

function handleReportWheel(delta) {
  if (state.resultTab !== 'report' || state.reportLayout !== 'paged') return;
  const el = modalRoot.querySelector('[data-report-scroll]');
  if (!el) return;
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 2;
  const atTop = el.scrollTop <= 0;
  if (delta > 0 && atBottom) {
    // 触底后再收到一次向下滚动才翻页（防惯性误触）
    if (state.reportBottomArmed) {
      state.reportBottomArmed = false;
      gotoReportPage(state.reportPage + 1);
    } else {
      state.reportBottomArmed = true;
    }
  } else if (delta < 0 && atTop) {
    if (state.reportTopArmed) {
      state.reportTopArmed = false;
      gotoReportPage(state.reportPage - 1);
    } else {
      state.reportTopArmed = true;
    }
  } else {
    state.reportBottomArmed = false;
    state.reportTopArmed = false;
  }
}

function bindReportScroll() {
  const el = modalRoot.querySelector('[data-report-scroll]');
  if (!el) return;
  el.addEventListener('wheel', (event) => {
    handleReportWheel(event.deltaY);
  }, { passive: true });
  let touchY = null;
  el.addEventListener('touchstart', (event) => {
    touchY = event.touches[0] ? event.touches[0].clientY : null;
  }, { passive: true });
  el.addEventListener('touchmove', (event) => {
    if (touchY == null || !event.touches[0]) return;
    const delta = touchY - event.touches[0].clientY;
    touchY = event.touches[0].clientY;
    if (delta) handleReportWheel(delta);
  }, { passive: true });
}

function renderResultModal() {
  const result = state.result;
  if (!result) return '';
  // v5.32：标题与视图胶囊整组居中；单场默认「详情」，多次默认「平均统计」；
  // resultTab 固定 'report' 供滚轮翻页逻辑判定（统计视图无滚动区自然不触发）。
  state.resultTab = 'report';
  const view = normalizeResultView();
  return `
    <div class="modal-backdrop result-backdrop" data-modal-backdrop>
      <section class="modal-panel result-panel is-unified-report" role="dialog" aria-modal="true" aria-label="战报">
        <header class="result-head is-unified">
          <div class="result-head-center">
            <h2>战报</h2>
            ${renderReportViewToggle(view)}
          </div>
          <button type="button" class="modal-close" data-action="close-result" aria-label="关闭">×</button>
        </header>
        ${view === 'report' ? `
        <div class="result-body is-report">
          ${renderReportSection(result)}
        </div>` : `
        <div class="result-body is-stats">
          ${renderBattleStats(view)}
        </div>`}
      </section>
    </div>`;
}

function reportViewOptions() {
  // v5.32：视图胶囊选项——有批次（多次对战）三态，否则单场两态。
  if (state.resultBatch) {
    return [
      { view: 'avg', label: '平均统计' },
      { view: 'last', label: '终局统计' },
      { view: 'report', label: '终局详情' },
    ];
  }
  return [
    { view: 'last', label: '统计' },
    { view: 'report', label: '详情' },
  ];
}

function normalizeResultView() {
  // 当前视图不在选项里（如批次数据失效后残留 'avg'）则回落战报详情。
  const options = reportViewOptions();
  return options.some((option) => option.view === state.resultView)
    ? state.resultView
    : 'report';
}

function renderReportViewToggle(view) {
  // 按钮级 data-view 指向当前视图的下一个（点按钮留白即轮换）；
  // 每半各自的 data-view 指向该半视图，当前半高亮。
  const options = reportViewOptions();
  const currentIndex = Math.max(0, options.findIndex((option) => option.view === view));
  const nextView = options[(currentIndex + 1) % options.length].view;
  return `
    <button type="button" class="report-view-toggle" data-action="report-view" data-view="${nextView}" aria-label="切换统计或详情">
      ${options.map((option) => `
        <span class="report-view-half${option.view === view ? ' is-active' : ''}" data-action="report-view" data-view="${option.view}">${esc(option.label)}</span>`).join('')}
    </button>`;
}

function renderBattleStats(view) {
  // v5.32：统计表——终局取最后一场 stats.units；平均取批次累计 ÷ 场数后
  // 四舍五入。行序按各队上阵顺序，单位编号 = 队标 + 上阵序号（A1/B2…）。
  const count = state.resultBatch
    ? Math.max(1, Number(state.resultBatch.count) || 1)
    : 1;
  const valuesFor = (unitId) => {
    if (view === 'avg') {
      const sums = state.resultBatch?.units?.[unitId];
      if (!sums) return null;
      return [
        Math.round(Number(sums.normal_attack_damage || 0) / count),
        Math.round(Number(sums.skill_damage || 0) / count),
        Math.round(Number(sums.recovery_dealt || 0) / count),
        Math.round(Number(sums.loss || 0) / count),
        Math.round(Number(sums.wounded || 0) / count),
      ];
    }
    const unit = state.result?.stats?.units?.[unitId];
    if (!unit) return null;
    return [
      Number(unit.normal_attack_damage || 0),
      Number(unit.skill_damage || 0),
      Number(unit.recovery_dealt || 0),
      Math.max(0, Number(unit.max_troops || 0) - Number(unit.final_troops || 0)),
      Number(unit.wounded_troops || 0),
    ];
  };
  const tally = state.resultBatch
    ? `<p class="stats-tally">共 ${state.resultBatch.count} 场：A 队胜 ${state.resultBatch.wins.A}、B 队胜 ${state.resultBatch.wins.B}、平局 ${state.resultBatch.draws}</p>`
    : '';
  const teamBlocks = ['A', 'B'].map((team) => {
    const rows = [];
    selectedSlots(team).forEach((slot, index) => {
      const values = valuesFor(`${team}${index + 1}`);
      if (values) rows.push({ slot, values });
    });
    return { team, rows };
  }).filter((block) => block.rows.length);
  return `
    ${tally}
    <table class="stats-table">
      <colgroup><col class="col-side"><col class="col-general"><col span="5"></colgroup>
      <thead><tr><th class="stats-side-head"></th><th>武将</th><th>普攻杀敌</th><th>战法杀敌</th><th>救援</th><th>损失</th><th>伤兵</th></tr></thead>
      <tbody>
        ${teamBlocks.map(({ team, rows }) => {
          // 标记契约：行与侧栏的队别类用小写（is-team-a/is-team-b），
          // 侧栏文字「A 队」保持大写队标。
          const side = String(team).toLowerCase();
          return rows.map(({ slot, values }, index) => `
        <tr class="is-team-${side}${index === 0 ? ' is-team-first' : ''}">${index === 0 ? `
          <th class="stats-side is-team-${side}" rowspan="${rows.length}" scope="rowgroup">${team} 队</th>` : ''}
          <td class="stats-general"><div class="stats-portrait">${portraitHtml(slot.general)}<span class="stats-portrait-name">${esc(slot.general.name)}</span></div></td>
          <td>${values[0]}</td><td>${values[1]}</td><td>${values[2]}</td><td>${values[3]}</td><td>${values[4]}</td>
        </tr>`).join('');
        }).join('')}
      </tbody>
    </table>`;
}

function handleViewClick(event) {
  if (event.target.closest('input, select, textarea')) {
    // 输入框/下拉框在武将详情里时，不应触发卡片展开/收起。
    return;
  }
  const navNode = event.target.closest('[data-nav]');
  if (navNode) {
    navigate(navNode.dataset.nav);
    return;
  }
  const actionNode = event.target.closest('[data-action]');
  if (!actionNode) {
    // v4.94：点空白处收起顶部兵力下拉 / 兵种菜单 / 携带战法小弹窗。
    // v5.32：对战次数快捷菜单同样点空白收起。
    // v5.33：库藏筛选菜单点空白收起。
    if (state.openForceMenu || state.openTeamActions || state.openTroopMenu
      || state.openSkillMenu || state.openCountMenu || state.arsenal.openFilter) {
      state.openForceMenu = null;
      state.openTeamActions = null;
      state.openTroopMenu = null;
      state.openSkillMenu = null;
      state.openCountMenu = false;
      state.arsenal.openFilter = null;
      render();
    }
    return;
  }
  const action = actionNode.dataset.action;
  if (handlePlaylistViewAction(actionNode)) return;
  const team = actionNode.dataset.team;
  const slotIndex = actionNode.dataset.slot;
  if (action === 'settings-section') {
    state.settings.section = actionNode.dataset.section === 'music' ? 'music' : 'version';
    render();
    return;
  }
  if (action === 'music-open') {
    openMusicDirectory();
    return;
  }
  if (action === 'music-import') {
    importMusic();
    return;
  }
  if (action === 'music-export') {
    openMusicExportPicker();
    return;
  }
  if (action === 'app-update-github') {
    startAppUpdateFromGithub();
    return;
  }
  if (action === 'remote-test') {
    startRemoteConnectivityTest();
    return;
  }
  if (action === 'github-test') {
    startGithubConnectivityTest();
    return;
  }
  if (action === 'gitee-test') {
    startGiteeConnectivityTest();
    return;
  }
  if (action === 'app-update-local') {
    startAppUpdateFromLocalFile();
    return;
  }
  if (action === 'open-treasure-modal') {
    // 武将库标题栏「兵种宝物」入口（view 层按钮，弹窗层动作见
    // handleModalClick）。
    state.modal = { kind: 'troop-treasure', troop: null };
    renderModal();
    return;
  }
  if (action === 'open-tuo-modal') {
    // 战法库标题栏「战法拓印」入口（v5.18，隐/显按钮下方）。
    tuoScrollTop = 0;
    state.modal = { kind: 'tuo', saving: false };
    renderModal();
    return;
  }
  if (action === 'arsenal-tab') {
    // v5.33：库藏页子页切换（装备库 / 装备铸造）；切换后清除锻造失败提示。
    abortForgeFx(false);
    dismissForgeResult('fail');
    state.arsenal.tab = actionNode.dataset.tab === 'forge' ? 'forge' : 'library';
    render();
    return;
  }
  if (action === 'equip-filter') {
    const filter = actionNode.dataset.filter;
    state.arsenal.openFilter = state.arsenal.openFilter === filter ? null : filter;
    render();
    return;
  }
  if (action === 'equip-filter-pick') {
    const filter = actionNode.dataset.filter;
    const value = actionNode.dataset.value;
    if (filter === 'sort') state.arsenal.sort = value;
    else if (filter === 'type') state.arsenal.type = value;
    else if (filter === 'quality') state.arsenal.quality = value;
    state.arsenal.openFilter = null;
    render();
    return;
  }
  if (action === 'equip-pick-general') {
    // 装备库行内「穿戴」：打开选将弹窗。
    openEquipPickModal(actionNode.dataset.itemId);
    return;
  }
  if (action === 'equip-to-forge') {
    const item = equipItemById(actionNode.dataset.itemId);
    if (!item) return;
    equipmentAction({ action: 'set-forge-slot', type: item.type, item_id: item.id });
    return;
  }
  if (action === 'equip-unequip') {
    equipmentAction({ action: 'unequip', item_id: actionNode.dataset.itemId });
    return;
  }
  if (action === 'equip-discard') {
    // 丢弃有二次确认。
    const item = equipItemById(actionNode.dataset.itemId);
    if (!item) return;
    state.modal = { kind: 'equip-discard-confirm', itemId: item.id };
    renderModal();
    return;
  }
  if (action === 'equip-reload') {
    equipmentLoadFailed = false;
    loadEquipment();
    return;
  }
  if (action === 'forge-type') {
    abortForgeFx(false);
    dismissForgeResult('fail');
    state.arsenal.forgeType = actionNode.dataset.type || 'weapon';
    render();
    return;
  }
  if (action === 'forge-run') {
    runForgeWithFx();
    return;
  }
  if (action === 'open-team-config') {
    teamConfigScrollTop = 0;
    state.modal = { kind: 'team-config', troopMenu: null };
    renderModal();
    return;
  }
  if (action === 'reload') {
    loadCatalog();
    return;
  }
  if (action === 'open-ai-settings') {
    openAiSettings();
    return;
  }
  if (action === 'ai-file-pick') {
    const input = document.querySelector('[data-ai-file]');
    if (input) input.click();
    return;
  }
  if (action === 'ai-general-template' || action === 'ai-skill-template') {
    applyAiTemplate(action === 'ai-general-template' ? AI_GENERAL_TEMPLATE : AI_SKILL_TEMPLATE);
    return;
  }
  if (action === 'ai-send') {
    sendAiMessage();
    return;
  }
  if (action === 'ai-import-confirm') {
    confirmAiImport();
    return;
  }
  if (action === 'ai-import-cancel') {
    cancelAiProposal();
    return;
  }
  if (action === 'ai-smoke') {
    runAiSmoke();
    return;
  }
  if (action === 'ai-test-run') {
    runAiTestRun();
    return;
  }
  if (action === 'pick-general') {
    openGeneralPicker(team, Number(slotIndex), false);
    return;
  }
  if (action === 'change-general') {
    openGeneralPicker(team, Number(slotIndex), true);
    return;
  }
  if (action === 'remove-general') {
    removeGeneral(team, Number(slotIndex));
    return;
  }
  if (action === 'toggle-force-menu') {
    // v4.94：顶部兵力条下拉（战后只读，按钮已 disabled 不会进来）。
    state.openForceMenu = state.openForceMenu === team ? null : team;
    state.openTeamActions = null;
    state.openTroopMenu = null;
    state.openSkillMenu = null;
    render();
    return;
  }
  if (action === 'toggle-team-actions') {
    state.openTeamActions = state.openTeamActions === team ? null : team;
    state.openForceMenu = null;
    state.openTroopMenu = null;
    state.openSkillMenu = null;
    render();
    return;
  }
  if (action === 'open-team-selector') {
    state.modal = { kind: 'team-select', team };
    state.openTeamActions = null;
    render();
    renderModal();
    return;
  }
  if (action === 'clear-team') {
    clearTeam(team);
    return;
  }
  if (action === 'toggle-card-troop-menu') {
    const key = `${team}:${slotIndex}`;
    state.openTroopMenu = state.openTroopMenu === key ? null : key;
    state.openForceMenu = null;
    state.openTeamActions = null;
    state.openSkillMenu = null;
    render();
    return;
  }
  if (action === 'set-card-troop') {
    // v4.94 用户口径 0：武将卡兵种菜单任一选择 = 全队统一。
    setTeamTroopType(team, actionNode.dataset.troop);
    return;
  }
  if (action === 'edit-troop-number') {
    beginTroopNumberEdit(team, Number(slotIndex));
    return;
  }
  if (action === 'pick-inherent') {
    openInherentPicker(actionNode.dataset.generalUid, actionNode.dataset.team, actionNode.dataset.slot);
    return;
  }
  if (action === 'open-skill-menu') {
    // v4.94：已装备携带框整框点击 = 小弹窗（详情/更换/卸下）。
    const key = `${team}:${slotIndex}:${actionNode.dataset.carried}`;
    state.openSkillMenu = state.openSkillMenu === key ? null : key;
    state.openForceMenu = null;
    state.openTeamActions = null;
    state.openTroopMenu = null;
    render();
    return;
  }
  if (action === 'pick-skill') {
    openSkillPicker(
      team, Number(slotIndex), Number(actionNode.dataset.carried)
    );
    return;
  }
  if (action === 'clear-skill') {
    const slot = state.teams[team][Number(slotIndex)];
    if (slot) {
      slot.carried[Number(actionNode.dataset.carried)] = null;
      state.openSkillMenu = null;
      render();
    }
    return;
  }
  if (action === 'toggle-count-menu') {
    // v5.32：对战次数输入框右侧下拉箭头，展开/收起快捷项菜单。
    state.openCountMenu = !state.openCountMenu;
    render();
    return;
  }
  if (action === 'pick-count') {
    // v5.32：选中快捷项即填入输入框并收起菜单。
    state.battleCount = String(actionNode.dataset.count);
    state.openCountMenu = false;
    render();
    return;
  }
  if (action === 'reopen-report') {
    // v4.94：战报按钮重开结果弹窗（result 保留至阵容指纹变化）。
    state.reportOpen = true;
    renderModal();
    return;
  }
  if (action === 'run-battle') {
    runBattle();
    return;
  }
  if (action === 'replace-carried-skill') {
    openReplaceCarriedSkill(
      actionNode.dataset.generalUid,
      Number(actionNode.dataset.carried),
    );
    return;
  }
  if (action === 'open-general-detail' || action === 'toggle-general-detail') {
    detailPointsScroll = { left: 0, top: 0 };
    state.modal = {
      kind: 'general-detail',
      uid: actionNode.dataset.generalUid,
      tab: 'detail',
      pending: {},
    };
    renderModal();
    return;
  }
  if (action === 'toggle-skill-detail') {
    const uid = actionNode.dataset.skillUid;
    state.library.expandedSkill = state.library.expandedSkill === uid
      ? null
      : uid;
    render();
    return;
  }
  if (action === 'show-skill-detail') {
          state.modal = {
            kind: 'skill-detail',
            skillUid: actionNode.dataset.skillUid,
            returnTo: skillDetailReturnTo(),
          };
    renderModal();
    return;
  }
  if (action === 'edit-general') {
    openGeneralEdit(actionNode.dataset.generalUid);
    return;
  }
  if (action === 'reset-general') {
    resetGeneral(actionNode.dataset.generalUid);
    return;
  }
  if (action === 'increase-level') {
    increaseGeneralLevel(actionNode.dataset.generalUid);
    return;
  }
  if (action === 'set-advancement') {
    setGeneralAdvancement(
      actionNode.dataset.generalUid,
      Number(actionNode.dataset.count)
    );
    return;
  }
  if (action === 'toggle-test-visibility') {
    state.library.showTest = !state.library.showTest;
    render();
    return;
  }
  if (action === 'toggle-library-group') {
    // 分组三角折叠（v4.64）：点三角或分类名区域切换，localStorage 记忆。
    toggleGroupCollapsed(actionNode.dataset.scope, actionNode.dataset.group);
    render();
    return;
  }
  if (action === 'library-type') {
    state.library.skillType = actionNode.dataset.type || 'ALL';
    render();
  }
}

function handleViewChange(event) {
  const target = event.target;
  if (target.matches('[data-ai-file]')) {
    handleAiFile(event);
    return;
  }
  if (target.matches('[data-general-level]')) {
    setGeneralLevel(target.dataset.generalUid, target.value);
    return;
  }
  if (target.matches('[data-general-troops-range], [data-general-troops-number]')) {
    setGeneralTroops(target.dataset.generalUid, target.value);
    return;
  }
  if (target.matches('[data-general-troop]')) {
    setGeneralTroopType(target.dataset.generalUid, target.value);
  }
}

function handleViewKeydown(event) {
  const target = event.target;
  if (target.matches('[data-troop-inline]')) {
    if (event.key === 'Enter') {
      event.preventDefault();
      finishTroopNumberEdit(target, true, true);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      finishTroopNumberEdit(target, false, true);
    }
    return;
  }
  if (target.matches('[data-ai-input]')) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendAiMessage();
    }
    return;
  }
  if (event.key !== 'Enter') return;
  if (target.matches('[data-general-troops-number]')) {
    event.preventDefault();
    setGeneralTroops(target.dataset.generalUid, target.value);
    return;
  }
  if (!target.matches('[data-general-level]')) return;
  event.preventDefault();
  setGeneralLevel(target.dataset.generalUid, target.value);
}

function handleViewFocusout(event) {
  const target = event.target;
  if (target.matches('[data-troop-inline]')) {
    finishTroopNumberEdit(target, true);
  }
}

function handleViewInput(event) {
  const target = event.target;
  if (target.matches('[data-ai-input]')) {
    state.ai.draft = target.value;
    return;
  }
  if (target.matches('[data-troop-range], [data-troop-number]')) {
    updateTroop(
      target.dataset.team, Number(target.dataset.slot), target.value
    );
    return;
  }
  if (target.matches('[data-general-troops-range]')) {
    const general = generalByUid.get(target.dataset.generalUid);
    if (!general) return;
    const maxTroops = Number(state.catalog.meta.max_troops || 10000);
    const value = clamp(Math.round(Number(target.value) || 1), 1, maxTroops);
    general.troops = value;
    generalTroopsDirtyUid = general.uid;
    const numberInput = Array.from(
      modalRoot.querySelectorAll('[data-general-troops-number]')
    ).find((node) => node.dataset.generalUid === general.uid);
    if (numberInput) numberInput.value = String(value);
    target.style.setProperty('--troop-percent', `${(value / maxTroops) * 100}%`);
    return;
  }
  if (target.matches('[data-seed-input]')) {
    state.battleSeed = target.value;
    return;
  }
  // v5.32：对战次数键入即存（不重绘，校验留到开战时）。
  if (target.matches('[data-count-input]')) {
    state.battleCount = target.value;
    return;
  }
  if (target.matches('[data-library-search="generals"]')) {
    state.library.generalQuery = target.value;
    if (libraryIme.scope !== 'generals' && !libraryIme.pending) {
      render();
      window.setTimeout(restoreLibrarySearchFocus, 0);
    }
    return;
  }
  if (target.matches('[data-library-search="skills"]')) {
    state.library.skillQuery = target.value;
    if (libraryIme.scope !== 'skills' && !libraryIme.pending) {
      render();
      window.setTimeout(restoreLibrarySearchFocus, 0);
    }
    return;
  }
  // v5.33：库藏装备名搜索（中文输入法期间延迟重绘）。
  if (target.matches('[data-equip-search]')) {
    state.arsenal.query = target.value;
    if (libraryIme.scope !== 'arsenal' && !libraryIme.pending) {
      render();
      window.setTimeout(restoreLibrarySearchFocus, 0);
    }
  }
}

function handleModalClick(event) {
  const actionNode = event.target.closest('[data-action]');
  const isBackdrop = event.target.matches('[data-modal-backdrop]');
  const isGeneralDetail = state.modal?.kind === 'general-detail';
  const isAiSettings = state.modal?.kind === 'ai-settings';
  // 兵种宝物弹窗：只允许点击右上角关闭，点击蒙版不退出（2026-11-27 用户口径）。
  const isTreasureModal = state.modal?.kind === 'troop-treasure';
  // 教程确认弹窗：必须明确选「是/否」，点蒙版不关闭。
  const isTutorialPrompt = state.modal?.kind === 'tutorial-prompt';
  if (isBackdrop && !actionNode) {
    // 战报弹窗只能通过右上角 × 关闭，点击蒙版不退出。
    if (state.result && state.reportOpen) return;
    // 武将详情与 AI 设置只允许点击右上角关闭，点击蒙版不退出。
    if (!isGeneralDetail && !isAiSettings && !isTreasureModal && !isTutorialPrompt) {
      if (state.modal?.kind === 'portrait-crop') {
        cancelPortraitCrop();
      } else {
        // 宝物选择器点蒙版 = 退回兵种宝物弹窗（closeModal 走 returnTo）。
        closeModal();
      }
    }
    return;
  }
  if (!actionNode) return;
  const action = actionNode.dataset.action;
  if (handlePlaylistModalAction(actionNode)) return;
  if (action === 'tutorial-start') {
    tutorialStart();
    return;
  }
  if (action === 'tutorial-decline') {
    // 仅当勾选「不再显示教程」才记忆（v5.00 用户口径：中途跳过/完成都不记忆）。
    if (state.modal && state.modal.checked) {
      try {
        window.localStorage.setItem(TUTORIAL_DISMISS_KEY, '1');
      } catch (_error) { /* 忽略存储异常 */ }
    }
    state.modal = null;
    renderModal();
    return;
  }
  if (action === 'open-treasure-modal') {
    state.modal = {
      kind: 'troop-treasure',
      troop: state.modal?.kind === 'troop-treasure'
        ? state.modal.troop
        : null,
    };
    renderModal();
    return;
  }
  if (action === 'music-export-file') {
    exportMusicFile(actionNode.dataset.musicName);
    return;
  }
  if (action === 'team-config-create') {
    openTeamNameModal();
    return;
  }
  if (action === 'team-config-rename') {
    openTeamNameModal(actionNode.dataset.teamId);
    return;
  }
  if (action === 'team-config-name-confirm') {
    confirmTeamName();
    return;
  }
  if (action === 'team-config-delete') {
    state.modal = {
      kind: 'team-delete',
      teamId: actionNode.dataset.teamId,
      returnTo: { kind: 'team-config', troopMenu: null },
    };
    renderModal();
    return;
  }
  if (action === 'team-config-delete-confirm') {
    deleteTeamEntry(state.modal?.teamId);
    return;
  }
  if (action === 'team-config-pick-general') {
    openTeamGeneralPicker(actionNode.dataset.teamId, actionNode.dataset.slot);
    return;
  }
  if (action === 'team-config-remove-general') {
    event.stopPropagation();
    const entry = cloneTeamValue(teamEntryById(actionNode.dataset.teamId));
    const slotIndex = Number(actionNode.dataset.slot);
    if (!entry || !entry.slots[slotIndex]) return;
    entry.slots[slotIndex] = null;
    persistTeamEntry(entry, '武将已下阵，配置已自动保存。');
    return;
  }
  if (action === 'team-config-pick-skill') {
    openTeamSkillPicker(
      actionNode.dataset.teamId, actionNode.dataset.slot, actionNode.dataset.carried
    );
    return;
  }
  if (action === 'team-config-pick-inherent') {
    openTeamInherentPicker(actionNode.dataset.teamId, actionNode.dataset.slot);
    return;
  }
  if (action === 'clear-team-config-skill') {
    clearTeamConfigSkill();
    return;
  }
  if (action === 'team-config-troop-menu') {
    if (state.modal?.kind !== 'team-config') return;
    state.modal.troopMenu = state.modal.troopMenu === actionNode.dataset.menuKey
      ? null : actionNode.dataset.menuKey;
    renderModal();
    return;
  }
  if (action === 'team-config-set-troop') {
    const entry = cloneTeamValue(teamEntryById(actionNode.dataset.teamId));
    if (!entry) return;
    const value = actionNode.dataset.troop;
    entry.team_troop_type = value === 'DEFAULT' ? null : value;
    entry.slots.forEach((slot) => {
      if (!slot) return;
      const general = generalForUid(slot.general_uid);
      slot.troop_type = value === 'DEFAULT' ? (general?.troop_type || null) : value;
    });
    persistTeamEntry(entry, '队伍兵种已保存。');
    return;
  }
  if (action === 'apply-saved-team') {
    applySavedTeam(actionNode.dataset.teamId);
    return;
  }
  if (action === 'toggle-library-group') {
    // 弹窗内分组折叠：只重渲染列表，不关闭弹窗。
    toggleGroupCollapsed(actionNode.dataset.scope, actionNode.dataset.group);
    updatePickerList();
    return;
  }
  if (action === 'select-treasure-troop') {
    if (state.modal?.kind !== 'troop-treasure') return;
    state.modal.troop = actionNode.dataset.treasureTroop || null;
    renderModal();
    return;
  }
  if (action === 'open-treasure-picker') {
    if (state.modal?.kind !== 'troop-treasure' || !state.modal.troop) return;
    const slot = Number(actionNode.dataset.treasureSlot) === 1 ? 1 : 0;
    state.modal = {
      kind: 'treasure-pick',
      troop: state.modal.troop,
      slot,
      query: '',
      returnTo: { kind: 'troop-treasure', troop: state.modal.troop },
    };
    renderModal();
    window.setTimeout(() => {
      const input = document.querySelector('[data-picker-search]');
      if (input) input.focus();
    }, 0);
    return;
  }
  if (action === 'pick-treasure-general') {
    chooseTreasureGeneral(actionNode.dataset.treasureUid);
    return;
  }
  if (action === 'remove-treasure') {
    removeTreasureGeneral(actionNode.dataset.treasureUid);
    return;
  }
  if (action === 'equip-slot-pick') {
    // v5.33：武将详情装备槽（弹窗层）——打开该类型的库藏装备选择。
    const uid = state.modal?.uid;
    if (!uid) return;
    openEquipItemPickModal(uid, actionNode.dataset.type);
    return;
  }
  if (action === 'equip-item-pick-apply') {
    const modal = state.modal;
    if (modal?.kind !== 'equip-item-pick') return;
    equipmentAction({
      action: 'equip',
      item_id: actionNode.dataset.itemId,
      uid: modal.uid,
    });
    return;
  }
  if (action === 'equip-wear') {
    // 详情页「持有装备」行内穿戴：穿到当前查看的武将身上。
    const uid = state.modal?.uid;
    if (!uid) return;
    equipmentAction({
      action: 'equip',
      item_id: actionNode.dataset.itemId,
      uid,
    });
    return;
  }
  if (action === 'equip-unequip') {
    equipmentAction({ action: 'unequip', item_id: actionNode.dataset.itemId });
    return;
  }
  if (action === 'equip-pick-apply') {
    const modal = state.modal;
    if (modal?.kind !== 'equip-pick') return;
    equipmentAction({
      action: 'equip',
      item_id: modal.itemId,
      uid: actionNode.dataset.uid,
    });
    return;
  }
  if (action === 'equip-discard-confirm') {
    equipmentAction({ action: 'discard', item_id: actionNode.dataset.itemId });
    return;
  }
  if (action === 'close-general-detail' || action === 'close-ai-settings') {
    closeModal();
    return;
  }
  if (action === 'save-ai-settings') {
    saveAiSettings();
    return;
  }
  if (action === 'ai-clear-keys') {
    clearAiKeys();
    return;
  }
  if (action === 'ai-test') {
    testAiConnection(actionNode.dataset.target || 'chat');
    return;
  }
  if (action === 'cancel-update-channel') {
    closeModal();
    return;
  }
  if (action === 'select-update-channel') {
    selectUpdateChannel(actionNode.dataset.channel);
    return;
  }
  if (action === 'close-modal') {
    closeModal();
    return;
  }
  if (isGeneralDetail && [
    'edit-general',
    'reset-general',
    'increase-level',
    'set-advancement',
    'show-skill-detail',
  ].includes(action)) {
    handleViewClick(event);
    return;
  }
  if (state.modal?.kind === 'tuo' && action === 'show-skill-detail') {
    // v5.22：拓印弹窗内点已拓框看详情（skillDetailReturnTo 捕获滚动）。
    handleViewClick(event);
    return;
  }
  if (action === 'detail-tab') {
    if (!state.modal || state.modal.kind !== 'general-detail') return;
    const nextTab = actionNode.dataset.tab || 'detail';
    if (state.modal.tab === 'points' && nextTab !== 'points') {
      detailPointsScroll = { left: 0, top: 0 };
    }
    state.modal.tab = nextTab;
    renderModal();
    return;
  }
  if (action === 'allocate-pending-point') {
    adjustPendingPoint(
      actionNode.dataset.generalUid,
      actionNode.dataset.attribute,
      Number(actionNode.dataset.delta) || 0,
    );
    return;
  }
  if (action === 'save-pending-points') {
    savePendingAllocation(actionNode.dataset.generalUid);
    return;
  }
  if (action === 'open-portrait-page') {
    openPortraitPage(actionNode.dataset.generalUid);
    return;
  }
  if (action === 'portrait-back') {
    if (state.modal?.returnTo) {
      state.modal = state.modal.returnTo;
    } else {
      closeModal();
    }
    renderModal();
    return;
  }
  if (action === 'portrait-add') {
    if (state.modal?.kind !== 'portrait-page') return;
    state.modal = {
      kind: 'portrait-add',
      uid: state.modal.uid,
      returnTo: {
        kind: 'portrait-page',
        uid: state.modal.uid,
        portraits: state.modal.portraits,
      },
    };
    renderModal();
    return;
  }
  if (action === 'portrait-choice') {
    choosePortraitKind(actionNode.dataset.kind);
    return;
  }
  if (action === 'portrait-remove') {
    event.stopPropagation();
    const item = (state.modal?.portraits || []).find(
      (entry) => entry.file === actionNode.dataset.file
    );
    if (!item) return;
    state.modal = {
      kind: 'portrait-delete-confirm',
      uid: actionNode.dataset.generalUid,
      file: actionNode.dataset.file,
      label: item.label,
      returnTo: {
        kind: 'portrait-page',
        uid: actionNode.dataset.generalUid,
        portraits: state.modal.portraits,
      },
    };
    renderModal();
    return;
  }
  if (action === 'portrait-delete-confirm') {
    removePortrait(actionNode.dataset.generalUid, actionNode.dataset.file);
    return;
  }
  if (action === 'portrait-select') {
    selectPortraitFromPage(
      actionNode.dataset.generalUid,
      actionNode.dataset.file
    );
    return;
  }
  if (action === 'activate-collection') {
    activateSkinFlag(actionNode.dataset.generalUid, 'collection');
    return;
  }
  if (action === 'activate-dynamic') {
    activateSkinFlag(actionNode.dataset.generalUid, 'dynamic');
    return;
  }
  if (action === 'portrait-expand') {
    if (state.modal?.kind !== 'portrait-page') return;
    state.modal.expandedFile = actionNode.dataset.file || null;
    renderModal();
    return;
  }
  if (action === 'portrait-collapse') {
    if (state.modal?.kind !== 'portrait-page') return;
    state.modal.expandedFile = null;
    renderModal();
    return;
  }
  if (action === 'portrait-crop-confirm') {
    confirmPortraitCrop();
    return;
  }
  if (action === 'portrait-crop-repick') {
    if (state.modal?.kind !== 'portrait-crop') return;
    pickPortraitFile(state.modal.uid, state.modal.portraitKind, state.modal.skinName);
    return;
  }
  if (action === 'portrait-crop-cancel') {
    cancelPortraitCrop();
    return;
  }
  if (action === 'portrait-skin-confirm') {
    if (state.modal?.kind !== 'portrait-skin-name') return;
    const skinName = String(state.modal.skinName || '').trim();
    if (!skinName) {
      showToast('请先输入皮肤名称。');
      return;
    }
    pickPortraitFile(state.modal.uid, '皮肤', skinName);
    return;
  }
  if (action === 'pick-general') {
    chooseGeneral(actionNode.dataset.pickGeneral);
    return;
  }
  if (action === 'pick-skill') {
    chooseSkill(actionNode.dataset.pickSkill);
    return;
  }
  if (action === 'replace-inherent-skill') {
    openInherentPicker(actionNode.dataset.generalUid, null, null);
    return;
  }
  if (action === 'choose-inherent') {
    applyInherentChoice(actionNode.dataset.chooseInherent);
    return;
  }
  if (action === 'tuo-open-picker') {
    if (state.modal?.kind !== 'tuo') return;
    // 空框 = 追加第一个空位（slot 传 null）；渲染后聚焦搜索框。
    captureTuoScroll();
    state.modal = { kind: 'tuo-picker', slot: null, query: '', returnTo: { kind: 'tuo' } };
    renderModal();
    return;
  }
  if (action === 'tuo-replace') {
    if (state.modal?.kind !== 'tuo') return;
    captureTuoScroll();
    state.modal = {
      kind: 'tuo-picker',
      slot: Number(actionNode.dataset.slot),
      query: '',
      returnTo: { kind: 'tuo' },
    };
    renderModal();
    return;
  }
  if (action === 'tuo-pick') {
    if (state.modal?.kind !== 'tuo-picker' || state.tuoSaving) return;
    inscribeTuoSkill(actionNode.dataset.sourceId, state.modal.slot ?? null);
    return;
  }
  if (action === 'replace-carried-skill') {
    openReplaceCarriedSkill(
      actionNode.dataset.generalUid,
      Number(actionNode.dataset.carried),
    );
    return;
  }
  if (action === 'confirm-troop-switch') {
    const pending = state.modal?.pending;
    state.modal = null;
    if (!pending) { renderModal(); return; }
    if (pending.type === 'add-general') {
      applyAddGeneral(pending.team, pending.slotIndex, pending.uid, pending.troop);
    } else if (pending.type === 'pick-skill') {
      applyPickSkill(
        pending.team, pending.slotIndex, pending.carriedIndex,
        pending.uid, pending.troop,
      );
    } else if (pending.type === 'replace-carried') {
      applyReplaceCarried(
        pending.generalUid, pending.carriedIndex,
        pending.skillId, pending.troop,
      );
    }
    return;
  }
  if (action === 'picker-type') {
    if (!state.modal) return;
    state.modal.type = actionNode.dataset.type || 'ALL';
    document.querySelectorAll('[data-action="picker-type"]').forEach((button) => {
      button.classList.toggle(
        'is-active', button.dataset.type === state.modal.type
      );
    });
    updatePickerList();
    return;
  }
  if (action === 'save-general') {
    saveGeneralEdit();
    return;
  }
  if (action === 'result-tab') {
    state.resultTab = actionNode.dataset.tab || 'summary';
    renderModal();
    return;
  }
  if (action === 'report-layout') {
    state.reportLayout = actionNode.dataset.layout || 'continuous';
    state.reportBottomArmed = false;
    state.reportTopArmed = false;
    if (state.reportLayout === 'continuous' && state.resultTab === 'report') {
      renderModal();
      focusReportPage(state.reportPage);
    } else {
      renderModal();
    }
    return;
  }
  if (action === 'report-detail') {
    state.reportDetail = actionNode.dataset.detail || 'full';
    renderModal();
    focusReportPage(state.reportPage);
    return;
  }
  if (action === 'report-page') {
    state.reportPage = Number(actionNode.dataset.page || 0);
    renderModal();
    focusReportPage(state.reportPage);
    return;
  }
  if (action === 'report-view') {
    // v5.32：统计/详情胶囊——点非当前半直接切到该半；点当前半或按钮
    // 留白（data-view 为空/非法/等于当前）则轮换到下一个视图。
    const options = reportViewOptions();
    const current = normalizeResultView();
    let nextView = actionNode.dataset.view;
    if (!nextView || nextView === current
      || !options.some((option) => option.view === nextView)) {
      const index = Math.max(0, options.findIndex((option) => option.view === current));
      nextView = options[(index + 1) % options.length].view;
    }
    state.resultView = nextView;
    state.reportBottomArmed = false;
    state.reportTopArmed = false;
    renderModal();
    if (nextView === 'report') focusReportPage(state.reportPage);
    return;
  }
  if (action === 'close-result') {
    // v4.94：关闭战报弹窗但保留结果（战报按钮可重开；指纹变化才失效）。
    state.reportOpen = false;
    renderModal();
  }
}

function handleModalInput(event) {
  if (handlePlaylistModalInput(event)) return;
  const target = event.target;
  if (state.modal?.kind === 'ai-settings'
    && target.matches('[data-ai-setting]')) {
    const [section, key] = target.dataset.aiSetting.split('.');
    if (state.modal.draft?.[section]) {
      state.modal.draft[section][key] = target.value;
    }
    return;
  }
  if (state.modal?.kind === 'portrait-skin-name'
    && target.matches('[data-portrait-skin]')) {
    state.modal.skinName = target.value;
    return;
  }
  if (state.modal?.kind === 'general-edit'
    && target.matches('[data-edit-field]')) {
    const [section, key] = target.dataset.editField.split('.');
    if (section === 'faction') {
      state.modal.draft.faction = target.value;
    } else if (state.modal.draft[section]) {
      state.modal.draft[section][key] = target.value;
    }
    return;
  }
  if (target.matches('[data-team-name-input]') && state.modal?.kind === 'team-name') {
    state.modal.name = target.value;
    return;
  }
  if (target.matches('[data-team-troop-range]') && state.modal?.kind === 'team-config') {
    const entry = teamEntryById(target.dataset.teamId);
    const slot = entry?.slots?.[Number(target.dataset.slot)];
    if (!slot) return;
    const maxTroops = Number(state.catalog.meta.max_troops || 10000);
    slot.troops = clamp(Math.round(Number(target.value)), 1, maxTroops);
    const label = document.querySelector(
      `[data-team-troop-value="${target.dataset.teamId}:${target.dataset.slot}"]`
    );
    if (label) label.textContent = formatNumber(slot.troops);
    return;
  }
  if (!target.matches('[data-picker-search]') || !state.modal) return;
  state.modal.query = target.value;
  updatePickerList();
}

function handleModalChange(event) {
  const target = event.target;
  if (target.matches('[data-team-troop-range]') && state.modal?.kind === 'team-config') {
    const entry = cloneTeamValue(teamEntryById(target.dataset.teamId));
    if (entry) persistTeamEntry(entry, '队伍兵力已保存。');
    return;
  }
  if (state.modal?.kind === 'ai-settings'
    && target.matches('[data-ai-setting]')) {
    const [section, key] = target.dataset.aiSetting.split('.');
    if (state.modal.draft?.[section]) {
      state.modal.draft[section][key] = (
        target.type === 'checkbox' ? target.checked : target.value
      );
    }
    return;
  }
  if (state.modal?.kind !== 'general-edit'
    || !target.matches('[data-edit-field]')) return;
  const [section, key] = target.dataset.editField.split('.');
  if (section === 'faction') {
    state.modal.draft.faction = target.value;
  } else if (state.modal.draft[section]) {
    state.modal.draft[section][key] = target.value;
  }
}

function handlePointHoldStart(event) {
  const addButton = event.target.closest('[data-action="allocate-pending-point"]');
  if (addButton) {
    if (addButton.disabled) return;
    if (Number(addButton.dataset.delta) <= 0) return;
    event.preventDefault();
    const uid = addButton.dataset.generalUid;
    const key = addButton.dataset.attribute;
    adjustPendingPoint(uid, key, 1);
    const repeat = () => {
      if (!pointHold) return;
      adjustPendingPoint(uid, key, 1);
      pointHold.timer = window.setTimeout(repeat, 120);
    };
    pointHold = {
      uid,
      key,
      timer: window.setTimeout(repeat, 360),
    };
  }
}

function handlePointHoldEnd() {
  if (!pointHold) return;
  window.clearTimeout(pointHold.timer);
  pointHold = null;
}

function initEvents() {
  document.addEventListener('click', (event) => {
    const actionNode = event.target.closest('[data-music-action]');
    if (actionNode) {
      const action = actionNode.dataset.musicAction;
      if (action === 'toggle-menu') toggleMusicMenu();
      else if (action === 'play') playMusic();
      else if (action === 'pause') pauseMusic();
      return;
    }
    if (state.musicMenu && !event.target.closest('.music-entry')) closeMusicMenu();
    if (state.music.menu && !event.target.closest('.playlist-menu-wrap')) {
      state.music.menu = null;
      if (state.route === 'settings') render();
    }
  });
  document.querySelectorAll('[data-nav]').forEach((button) => {
    button.addEventListener('click', () => navigate(button.dataset.nav));
  });
  // v5.00：竖屏下拉导航入口 = 左上角「演」字圆章（横屏保持返回布阵的原链接行为）
  const brandSeal = document.getElementById('brand-seal-node');
  if (brandSeal) {
    brandSeal.addEventListener('click', (event) => {
      if (!isPortraitMode()) return; // 横屏/桌面：走 brand 原生 href 返回布阵
      event.preventDefault();
      event.stopPropagation();
      toggleNavDrawer();
    });
    brandSeal.addEventListener('keydown', (event) => {
      if (event.key !== 'Enter' && event.key !== ' ') return;
      if (!isPortraitMode()) return;
      event.preventDefault();
      toggleNavDrawer();
    });
  }
  document.addEventListener('click', (event) => {
    const drawer = document.getElementById('nav-drawer');
    if (!drawer || drawer.hidden) return;
    if (event.target.closest('#nav-drawer, #brand-seal-node')) return;
    closeNavDrawer();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      closeNavDrawer();
      closeMusicMenu();
    }
  });
  // v5.00：本地更新文件选择（APP 内由 onShowFileChooser 拦截，Kotlin 处理）
  const localUpdateInput = document.getElementById('local-update-input');
  if (localUpdateInput) {
    localUpdateInput.addEventListener('change', () => {
      state.settings.picking = false;
      const file = localUpdateInput.files && localUpdateInput.files[0];
      if (!file || !isAppShell() || isGithubUpdateBusy()) return;
      state.settings.updateState = { phase: 'applying', percent: 100, message: '' };
      render();
      // PC 浏览器或桥不支持文件直传时提示不可用（APP 内正常路径不走到这——
      // onShowFileChooser 拦截后不产生 change）。
      try {
        window.SanArenaBridge.updateFromZip('', '__onLocalUpdateResult');
      } catch (error) {
        state.settings.updateState = { phase: 'failed', percent: 0, message: '' };
        render();
        showToast('本地更新仅 APP 内可用', 'is-error');
      }
    });
  }
  const musicImportInput = document.getElementById('music-import-input');
  if (musicImportInput) {
    musicImportInput.addEventListener('change', () => {
      const file = musicImportInput.files && musicImportInput.files[0];
      musicImportInput.value = '';
      if (file) importMusicFile(file);
    });
  }
  initTutorialEvents();
  view.addEventListener('click', handleViewClick);
  view.addEventListener('input', handleViewInput);
  view.addEventListener('change', handleViewChange);
  view.addEventListener('keydown', handleViewKeydown);
  view.addEventListener('compositionstart', handleLibraryCompositionStart);
  view.addEventListener('compositionend', handleLibraryCompositionEnd);
  view.addEventListener('focusout', handleLibraryCompositionFocusOut);
  view.addEventListener('focusout', handleViewFocusout);
  view.addEventListener('pointerdown', handlePointHoldStart);
  window.addEventListener('pointerup', handlePointHoldEnd);
  window.addEventListener('pointercancel', handlePointHoldEnd);
  modalRoot.addEventListener('click', handleModalClick);
  // v5.19：版本更新弹窗（独立挂载点；蒙版与 Esc 不关闭，只有按钮动作）。
  if (updatePromptRoot) {
    updatePromptRoot.addEventListener('click', (event) => {
      const node = event.target.closest('[data-update-prompt-action]');
      if (!node) return;
      const action = node.dataset.updatePromptAction;
      if (action === 'now') {
        startGithubUpdateFlow('prompt');
      } else if (action === 'later') {
        const sha = (state.updatePrompt && state.updatePrompt.remote
          && state.updatePrompt.remote.sha) || '';
        if (sha) {
          try { window.sessionStorage.setItem(UPDATE_DISMISS_KEY, sha); } catch (_error) { /* 忽略 */ }
        }
        closeUpdatePrompt();
      } else if (action === 'close') {
        closeUpdatePrompt();
      }
    });
  }
  modalRoot.addEventListener('input', (event) => {
    const dismissCheck = event.target.closest('[data-tutorial-dismiss]');
    if (dismissCheck && state.modal?.kind === 'tutorial-prompt') {
      state.modal.checked = dismissCheck.checked;
    }
    handleModalInput(event);
    if (state.modal?.kind === 'general-detail') handleViewInput(event);
  });
  modalRoot.addEventListener('change', (event) => {
    handleModalChange(event);
    if (state.modal?.kind === 'general-detail') handleViewChange(event);
  });
  modalRoot.addEventListener('focusout', handlePlaylistFocusOut);
  modalRoot.addEventListener('keydown', (event) => {
    if (handlePlaylistKeydown(event)) return;
    if (state.modal?.kind === 'team-name'
      && event.key === 'Enter' && event.target.matches('[data-team-name-input]')) {
      event.preventDefault();
      confirmTeamName();
      return;
    }
    if (state.modal?.kind === 'general-detail') handleViewKeydown(event);
  });
  modalRoot.addEventListener('pointerdown', (event) => {
    if (state.modal?.kind === 'general-detail') handlePointHoldStart(event);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    if (state.result && state.reportOpen) {
      // 战报弹窗只能通过右上角 × 关闭，Esc 不退出。
      return;
    } else if (state.modal) {
      if (
        state.modal.kind === 'general-detail'
        || state.modal.kind === 'ai-settings'
        || state.modal.kind === 'troop-treasure'
      ) {
        // 兵种宝物弹窗同样不响应 Esc，只能点右上角关闭。
        return;
      }
      if (state.modal.kind === 'portrait-page' && state.modal.expandedFile) {
        // 先收起大图，再退出立绘页。
        state.modal.expandedFile = null;
        renderModal();
        return;
      }
      if (state.modal.kind === 'portrait-crop') {
        cancelPortraitCrop();
        return;
      }
      closeModal();
    } else if (state.openTroopMenu || state.openForceMenu || state.openTeamActions) {
      state.openTroopMenu = null;
      state.openForceMenu = null;
      state.openTeamActions = null;
      render();
    }
  });
  window.addEventListener('hashchange', () => {
    abortForgeFx(false);
    dismissForgeResult('fail');
    state.route = routeFromHash();
    state.openTroopMenu = null;
    state.openForceMenu = null;
    state.openTeamActions = null;
    state.editingTroopNumber = null;
    state.arsenal.openFilter = null;
    render();
  });
}

// ---------------------------------------------------------------------------
// v5.00：竖屏下拉导航（入口 = 左上角「演」圆章）
// ---------------------------------------------------------------------------

function closeNavDrawer() {
  const drawer = document.getElementById('nav-drawer');
  const seal = document.getElementById('brand-seal-node');
  if (drawer) drawer.hidden = true;
  if (seal) seal.setAttribute('aria-expanded', 'false');
}

function toggleNavDrawer() {
  const drawer = document.getElementById('nav-drawer');
  if (!drawer) return;
  drawer.hidden = !drawer.hidden;
  const seal = document.getElementById('brand-seal-node');
  if (seal) seal.setAttribute('aria-expanded', String(!drawer.hidden));
}

// ---------------------------------------------------------------------------
// v5.00：设置页（版本号 / 在线更新 / 本地更新；APP 内经 SanArenaBridge）
// ---------------------------------------------------------------------------

function isAppShell() {
  return typeof window.SanArenaBridge === 'object' && window.SanArenaBridge !== null;
}

// ---------- 背景音乐与本地音乐文件 ----------

function updateMusicButton() {
  const button = document.getElementById('music-toggle');
  if (!button) return;
  button.classList.toggle('is-playing', state.music.playing);
  button.setAttribute('aria-label', state.music.playing ? '背景音乐（播放中）' : '背景音乐');
}

function closeMusicMenu() {
  state.musicMenu = false;
  const menu = document.getElementById('music-menu');
  const button = document.getElementById('music-toggle');
  if (menu) menu.hidden = true;
  if (button) button.setAttribute('aria-expanded', 'false');
}

function toggleMusicMenu() {
  const menu = document.getElementById('music-menu');
  const button = document.getElementById('music-toggle');
  if (!menu || !button) return;
  state.musicMenu = !state.musicMenu;
  menu.hidden = !state.musicMenu;
  button.setAttribute('aria-expanded', String(state.musicMenu));
}

async function loadMusicLibrary(force = false) {
  if (state.music.loading || (state.music.loaded && !force)) return;
  state.music.loading = true;
  try {
    const response = await fetch('/api/music');
    const payload = await response.json();
    if (!response.ok || !payload.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    const currentName = musicAudio?._musicName || '';
    state.music.directory = payload.directory || '';
    state.music.files = Array.isArray(payload.files) ? payload.files : [];
    const currentIndex = state.music.files.findIndex((file) => file.name === currentName);
    if (currentIndex >= 0) state.music.index = currentIndex;
    else state.music.index = Math.min(state.music.index, Math.max(0, state.music.files.length - 1));
    state.music.loaded = true;
  } catch (error) {
    state.music.loaded = true;
    if (!state.music.directory) state.music.directory = `读取失败：${error.message || error}`;
    throw error;
  } finally {
    state.music.loading = false;
  }
}

function playlistById(id) {
  return state.music.playlists.find((item) => item.id === id) || null;
}

function shuffleMusicNames(names, avoidFirst = '') {
  const result = [...names];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const other = Math.floor(Math.random() * (index + 1));
    [result[index], result[other]] = [result[other], result[index]];
  }
  if (result.length > 1 && result[0] === avoidFirst) {
    [result[0], result[1]] = [result[1], result[0]];
  }
  return result;
}

function rebuildMusicShuffle(startIndex = 0) {
  const queue = state.music.queue;
  if (!queue.length) {
    state.music.shuffleQueue = [];
    state.music.index = 0;
    return;
  }
  const safeIndex = clamp(startIndex, 0, queue.length - 1);
  const first = queue[safeIndex];
  const rest = queue.filter((_name, index) => index !== safeIndex);
  state.music.shuffleQueue = [first, ...shuffleMusicNames(rest)];
  state.music.index = 0;
}

function currentMusicOrder() {
  return state.music.mode === 'shuffle' ? state.music.shuffleQueue : state.music.queue;
}

function syncMusicQueue(reset = false) {
  const available = new Set(state.music.files.map((file) => file.name));
  if (musicAudio?._musicName && !available.has(musicAudio._musicName)) {
    stopMusicAudio();
  }
  const playlist = state.music.activePlaylistId
    ? playlistById(state.music.activePlaylistId) : null;
  if (state.music.activePlaylistId && !playlist) {
    stopMusicAudio();
    state.music.activePlaylistId = null;
  }
  state.music.mode = playlist ? playlist.mode : 'loop';
  const names = playlist ? playlist.songs : state.music.files.map((file) => file.name);
  state.music.queue = names.filter((name) => available.has(name));
  if (reset) state.music.index = 0;
  if (state.music.mode === 'shuffle') {
    const validShuffle = state.music.shuffleQueue.length === state.music.queue.length
      && state.music.shuffleQueue.every((name) => state.music.queue.includes(name));
    if (reset || !validShuffle) rebuildMusicShuffle(state.music.index);
  } else {
    state.music.shuffleQueue = [];
  }
  const order = currentMusicOrder();
  const currentName = musicAudio?._musicName || '';
  const currentIndex = order.indexOf(currentName);
  if (currentIndex >= 0) state.music.index = currentIndex;
  else state.music.index = clamp(state.music.index, 0, Math.max(0, order.length - 1));
}

function stopMusicAudio() {
  if (musicAudio) musicAudio.pause();
  musicAudio = null;
  state.music.playing = false;
  updateMusicButton();
}

async function playMusic() {
  closeMusicMenu();
  if (state.music.playing || state.music.loading) return;
  try {
    await loadMusicLibrary(true);
    syncMusicQueue();
    const order = currentMusicOrder();
    const file = order[state.music.index];
    if (!file) {
      showToast(state.music.activePlaylistId
        ? '该播放列表暂无可播放歌曲。' : '音乐目录为空，请先在设置页导入音乐。');
      return;
    }
    if (!musicAudio || musicAudio._musicName !== file) {
      if (musicAudio) musicAudio.pause();
      musicAudio = new Audio();
      musicAudio.preload = 'auto';
      musicAudio._musicName = file;
      musicAudio.src = `/api/music/file?name=${encodeURIComponent(file)}`;
    }
    musicAudio.onended = () => {
      state.music.playing = false;
      musicAudio = null;
      syncMusicQueue();
      const latestOrder = currentMusicOrder();
      if (!latestOrder.length) return;
      if (state.music.mode === 'single') {
        // 保持当前索引，重新播放同一首。
      } else if (state.music.mode === 'shuffle') {
        state.music.index += 1;
        if (state.music.index >= latestOrder.length) {
          const previous = latestOrder[latestOrder.length - 1];
          const nextStart = state.music.queue.length > 1 && state.music.queue[0] === previous ? 1 : 0;
          rebuildMusicShuffle(nextStart);
        }
      } else {
        state.music.index = (state.music.index + 1) % latestOrder.length;
      }
      playMusic();
    };
    await musicAudio.play();
    state.music.playing = true;
    updateMusicButton();
    if (state.route === 'settings') render();
  } catch (error) {
    state.music.playing = false;
    updateMusicButton();
    showToast(`音乐播放失败：${error.message || error}`);
  }
}

async function playPlaylist(id, songIndex = null) {
  await loadMusicLibrary();
  await loadPlaylists();
  const playlist = playlistById(id);
  if (!playlist) return;
  const samePlaylist = state.music.activePlaylistId === id;
  if (samePlaylist && songIndex === null && state.music.playing) {
    pauseMusic();
    if (state.route === 'settings') render();
    return;
  }
  const currentName = musicAudio?._musicName || '';
  const requestedName = songIndex === null ? '' : playlist.songs[songIndex] || '';
  if (samePlaylist && songIndex === null || (requestedName && requestedName === currentName)) {
    syncMusicQueue();
    await playMusic();
    return;
  }
  stopMusicAudio();
  state.music.activePlaylistId = id;
  state.music.index = 0;
  syncMusicQueue(true);
  if (songIndex !== null) {
    if (state.music.mode === 'shuffle') rebuildMusicShuffle(songIndex);
    else state.music.index = clamp(songIndex, 0, Math.max(0, state.music.queue.length - 1));
  }
  await playMusic();
}

function pauseMusic() {
  closeMusicMenu();
  if (musicAudio) musicAudio.pause();
  state.music.playing = false;
  updateMusicButton();
  if (state.route === 'settings') render();
}

function normalizeMusicResult(payload) {
  if (typeof payload === 'string') {
    try { return JSON.parse(payload); } catch (_error) { return { ok: false, message: payload }; }
  }
  return payload || { ok: false, message: '未知错误' };
}

async function finishMusicOperation(rawPayload, successMessage = '') {
  const payload = normalizeMusicResult(rawPayload);
  state.music.busy = false;
  if (payload.ok && !payload.cancelled) {
    try { await loadMusicLibrary(true); } catch (_error) { /* 保留成功结果，刷新可重试 */ }
    if (state.route === 'settings') render();
    showToast(successMessage || payload.message || '音乐操作已完成。', 'is-success');
    return;
  }
  if (state.route === 'settings') render();
  if (!payload.cancelled) showToast(payload.message || '音乐操作失败');
}

window.__onMusicFileResult = finishMusicOperation;

function beginMusicOperation() {
  if (state.music.busy) return false;
  state.music.busy = true;
  if (state.route === 'settings') render();
  return true;
}

async function openMusicDirectory() {
  if (!beginMusicOperation()) return;
  if (isAppShell() && typeof window.SanArenaBridge.openMusicFolder === 'function') {
    try { window.SanArenaBridge.openMusicFolder('__onMusicFileResult'); }
    catch (error) { finishMusicOperation({ ok: false, message: String(error.message || error) }); }
    return;
  }
  try {
    const response = await fetch('/api/music/open-folder', { method: 'POST' });
    const payload = await response.json();
    await finishMusicOperation(payload, payload.ok ? '已打开音乐文件夹。' : '');
  } catch (error) {
    await finishMusicOperation({ ok: false, message: String(error.message || error) });
  }
}

function importMusic() {
  if (state.music.busy) return;
  if (isAppShell() && typeof window.SanArenaBridge.importMusic === 'function') {
    if (!beginMusicOperation()) return;
    try { window.SanArenaBridge.importMusic('__onMusicFileResult'); }
    catch (error) { finishMusicOperation({ ok: false, message: String(error.message || error) }); }
    return;
  }
  const input = document.getElementById('music-import-input');
  if (!input) return;
  input.value = '';
  input.click();
}

async function importMusicFile(file) {
  if (!file || !beginMusicOperation()) return;
  try {
    const response = await fetch(
      `/api/music/import?filename=${encodeURIComponent(file.name)}`,
      { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file },
    );
    const payload = await response.json();
    await finishMusicOperation(payload, payload.ok ? `已导入 ${file.name}。` : '');
  } catch (error) {
    await finishMusicOperation({ ok: false, message: String(error.message || error) });
  }
}

function openMusicExportPicker() {
  if (state.music.busy) return;
  if (!state.music.files.length) {
    showToast('暂无可导出的音乐，请先导入。');
    return;
  }
  state.modal = { kind: 'music-export' };
  renderModal();
}

async function exportMusicFile(name) {
  closeModal();
  if (!beginMusicOperation()) return;
  if (isAppShell() && typeof window.SanArenaBridge.exportMusic === 'function') {
    try { window.SanArenaBridge.exportMusic(name, '__onMusicFileResult'); }
    catch (error) { finishMusicOperation({ ok: false, message: String(error.message || error) }); }
    return;
  }
  const url = `/api/music/file?name=${encodeURIComponent(name)}`;
  if (typeof window.showSaveFilePicker !== 'function') {
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    await finishMusicOperation({ ok: true }, '浏览器不支持选择目标文件夹，已改为下载音乐文件。');
    return;
  }
  try {
    const extension = name.includes('.') ? `.${name.split('.').pop().toLowerCase()}` : '';
    const handle = await window.showSaveFilePicker({
      suggestedName: name,
      types: [{ description: '音乐文件', accept: { 'audio/*': [extension] } }],
    });
    const response = await fetch(url);
    if (!response.ok) throw new Error(`读取音乐失败（HTTP ${response.status}）`);
    const writable = await handle.createWritable();
    await writable.write(await response.blob());
    await writable.close();
    await finishMusicOperation({ ok: true }, `已导出 ${name}。`);
  } catch (error) {
    if (error.name === 'AbortError') {
      await finishMusicOperation({ ok: true, cancelled: true });
    } else {
      await finishMusicOperation({ ok: false, message: String(error.message || error) });
    }
  }
}

function renderMusicExportModal() {
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel music-export-panel" role="dialog" aria-modal="true" aria-label="导出音乐">
        <header class="modal-head"><div><h2>导出音乐</h2><p>选择项目音乐目录中的文件；导出不会删除源文件。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></header>
        <div class="music-export-list">
          ${state.music.files.map((file) => `
            <button type="button" class="music-export-file" data-action="music-export-file" data-music-name="${attr(file.name)}">
              <span>${esc(file.name)}</span><small>${formatNumber(file.size)} 字节</small>
            </button>`).join('')}
        </div>
      </section>
    </div>`;
}

const PLAYLIST_MODES = {
  loop: '循环播放',
  shuffle: '随机播放',
  single: '单曲循环',
};

async function loadPlaylists(force = false) {
  if (state.music.playlistsLoading || (state.music.playlistsLoaded && !force)) return;
  state.music.playlistsLoading = true;
  try {
    const response = await fetch('/api/playlists');
    const payload = await response.json();
    if (!response.ok || !payload.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    applyPlaylistPayload(payload);
  } finally {
    state.music.playlistsLoading = false;
  }
}

function applyPlaylistPayload(payload) {
  state.music.playlists = Array.isArray(payload.playlists) ? payload.playlists : [];
  state.music.playlistsLoaded = true;
  const activeId = state.music.activePlaylistId;
  const active = activeId ? playlistById(activeId) : null;
  if (activeId && !active) {
    stopMusicAudio();
    state.music.activePlaylistId = null;
    state.music.index = 0;
    state.music.shuffleQueue = [];
  } else if (active) {
    const currentName = musicAudio?._musicName || '';
    if (currentName && !active.songs.includes(currentName)) {
      stopMusicAudio();
      state.music.index = 0;
      syncMusicQueue(true);
    }
  }
  syncMusicQueue();
}

async function playlistAction(action, data = {}) {
  if (state.music.playlistBusy) return null;
  state.music.playlistBusy = true;
  try {
    const response = await fetch('/api/playlists', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, ...data }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    applyPlaylistPayload(payload);
    if (Array.isArray(payload.duplicates) && payload.duplicates.length) {
      showToast('歌曲已存在');
    }
    return payload;
  } catch (error) {
    showToast(error.message || '播放列表操作失败');
    return null;
  } finally {
    state.music.playlistBusy = false;
    if (state.route === 'settings') render();
  }
}

function renderPlaylistMenu(playlist, kind) {
  const menu = state.music.menu;
  if (!menu || menu.id !== playlist.id || menu.kind !== kind) return '';
  if (kind === 'mode') {
    return `<div class="playlist-dropdown playlist-mode-dropdown">
      ${Object.entries(PLAYLIST_MODES).map(([mode, label]) => `
        <button type="button" data-action="playlist-mode-select" data-playlist-id="${attr(playlist.id)}" data-mode="${mode}"
          class="${playlist.mode === mode ? 'is-active' : ''}">${label}</button>`).join('')}
    </div>`;
  }
  return `<div class="playlist-dropdown playlist-row-dropdown">
    <button type="button" data-action="playlist-pin" data-playlist-id="${attr(playlist.id)}">置顶</button>
    <button type="button" class="is-danger" data-action="playlist-delete" data-playlist-id="${attr(playlist.id)}">删除</button>
  </div>`;
}

function renderPlaylistSection() {
  const playlists = state.music.playlists;
  return `
    <section class="settings-section playlist-section">
      <header class="settings-section-head"><h2>播放列表</h2></header>
      <div class="settings-section-body">
        <div class="playlist-table" role="table" aria-label="播放列表">
          <div class="playlist-table-row playlist-table-head" role="row">
            <span role="columnheader">播放</span><span role="columnheader">列表标题</span>
            <span role="columnheader">曲目数量</span><span role="columnheader">列表简介</span>
            <span role="columnheader">播放模式</span><span role="columnheader" aria-label="展开按钮">⋮</span>
          </div>
          ${playlists.length ? playlists.map((playlist) => {
            const active = state.music.activePlaylistId === playlist.id;
            const playing = active && state.music.playing;
            return `<div class="playlist-table-row ${playlist.pinned ? 'is-pinned' : ''}" role="row">
              <span class="playlist-play-cell" role="cell">
                <button type="button" class="playlist-icon-btn" data-action="playlist-play" data-playlist-id="${attr(playlist.id)}"
                  aria-label="${playing ? '暂停' : '播放'}${attr(playlist.title)}" ${!playlist.songs.length ? 'disabled' : ''}>${playing ? '⏸' : '▶'}</button>
              </span>
              <button type="button" class="playlist-cell-button playlist-title-cell" role="cell"
                data-action="playlist-open" data-playlist-id="${attr(playlist.id)}">
                ${playlist.pinned ? '<small class="playlist-pin-mark">置顶</small>' : ''}<strong>${esc(playlist.title)}</strong>
              </button>
              <button type="button" class="playlist-cell-button" role="cell"
                data-action="playlist-open" data-playlist-id="${attr(playlist.id)}">${playlist.songs.length} 首</button>
              <button type="button" class="playlist-cell-button playlist-description-cell" role="cell"
                data-action="playlist-open" data-playlist-id="${attr(playlist.id)}">${esc(playlist.description || '—')}</button>
              <span class="playlist-menu-wrap" role="cell">
                <button type="button" class="playlist-cell-button playlist-mode-button" data-action="playlist-mode-menu" data-playlist-id="${attr(playlist.id)}">${esc(PLAYLIST_MODES[playlist.mode] || PLAYLIST_MODES.loop)}</button>
                ${renderPlaylistMenu(playlist, 'mode')}
              </span>
              <span class="playlist-menu-wrap" role="cell">
                <button type="button" class="playlist-icon-btn" data-action="playlist-menu" data-playlist-id="${attr(playlist.id)}" aria-label="展开${attr(playlist.title)}菜单">⋮</button>
                ${renderPlaylistMenu(playlist, 'row')}
              </span>
            </div>`;
          }).join('') : `<button type="button" class="playlist-empty-row" data-action="playlist-create">＋ 新建播放列表</button>`}
        </div>
        ${playlists.length ? '<button type="button" class="btn ghost playlist-create-button" data-action="playlist-create">新建播放列表</button>' : ''}
      </div>
    </section>`;
}

function playlistSongTitle(name) {
  return String(name || '').replace(/\.[^.]+$/, '');
}

function formatMusicDuration(name) {
  const value = state.music.durations[name];
  if (!Number.isFinite(value)) return '—';
  const seconds = Math.max(0, Math.round(value));
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function loadMusicDuration(name) {
  if (Object.prototype.hasOwnProperty.call(state.music.durations, name)) return;
  state.music.durations[name] = null;
  const audio = new Audio();
  audio.preload = 'metadata';
  audio.src = `/api/music/file?name=${encodeURIComponent(name)}`;
  audio.onloadedmetadata = () => {
    state.music.durations[name] = Number(audio.duration) || null;
    if (state.modal?.kind === 'playlist-detail') renderModal();
  };
  audio.onerror = () => {
    state.music.durations[name] = null;
  };
}

function openPlaylistDetail(id) {
  if (!playlistById(id)) return;
  state.music.menu = null;
  state.modal = {
    kind: 'playlist-detail', id, editing: null, menu: false,
    deleteMode: false, selectedSongs: [], busy: false, error: '',
  };
  renderModal();
}

function openPlaylistCreate() {
  state.music.menu = null;
  state.modal = {
    kind: 'playlist-create',
    draft: { title: '', description: '', songs: [] },
    busy: false,
    error: '',
  };
  renderModal();
}

function openPlaylistPicker() {
  if (!state.music.files.length) {
    showToast('音乐目录为空，请先导入音乐。');
    return;
  }
  state.modal = {
    kind: 'playlist-picker',
    returnTo: state.modal,
    query: '',
    selected: [],
  };
  renderModal();
}

function renderPlaylistSongRows(playlist, modal) {
  const available = new Set(state.music.files.map((file) => file.name));
  return playlist.songs.map((name, index) => {
    const selected = modal.selectedSongs.includes(name);
    const active = state.music.activePlaylistId === playlist.id
      && musicAudio?._musicName === name;
    const missing = !available.has(name);
    return `<div class="playlist-song-row ${selected ? 'is-selected' : ''} ${missing ? 'is-missing' : ''}">
      <span class="playlist-song-index">
        ${modal.deleteMode
          ? `<button type="button" class="playlist-song-check" data-action="playlist-song-toggle" data-music-name="${attr(name)}" aria-label="选择${attr(name)}">${selected ? '☑' : '☐'}</button>`
          : `<span>${index + 1}</span>
            <button type="button" class="playlist-icon-btn" data-action="playlist-song-play" data-playlist-id="${attr(playlist.id)}"
              data-song-index="${index}" aria-label="播放${attr(name)}" ${missing ? 'disabled' : ''}>${active && state.music.playing ? '⏸' : '▶'}</button>`}
      </span>
      <span class="playlist-song-title" title="${attr(name)}">${esc(playlistSongTitle(name))}${missing ? '<small>（文件缺失）</small>' : ''}</span>
      <span class="playlist-song-duration">${formatMusicDuration(name)}</span>
      <span class="playlist-song-meta">—</span><span class="playlist-song-meta">—</span>
    </div>`;
  }).join('');
}

function renderPlaylistDetailModal() {
  const modal = state.modal;
  const playlist = playlistById(modal.id);
  if (!playlist) return '';
  const editing = modal.editing;
  const title = editing === 'title'
    ? `<input class="playlist-inline-title" data-playlist-edit-field="title" data-playlist-id="${attr(playlist.id)}"
        value="${attr(playlist.title)}" maxlength="80" ${modal.busy ? 'disabled' : ''}>`
    : `<button type="button" class="playlist-title-edit" data-action="playlist-edit-title" title="点击编辑列表名称"><h2>歌曲列表：${esc(playlist.title)}</h2></button>`;
  const description = editing === 'description'
    ? `<textarea class="playlist-inline-description" data-playlist-edit-field="description" data-playlist-id="${attr(playlist.id)}"
        rows="3" maxlength="500" ${modal.busy ? 'disabled' : ''}>${esc(playlist.description)}</textarea>`
    : `<button type="button" class="playlist-description-edit" data-action="playlist-edit-description" title="点击编辑列表简介">${esc(playlist.description || '点击填写列表简介')}</button>`;
  window.setTimeout(() => {
    playlist.songs.forEach(loadMusicDuration);
    const input = modalRoot.querySelector('[data-playlist-edit-field]');
    if (input) {
      input.focus();
      if (input.setSelectionRange) input.setSelectionRange(input.value.length, input.value.length);
    }
  }, 0);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel playlist-detail-panel" role="dialog" aria-modal="true" aria-label="歌曲列表：${attr(playlist.title)}">
        <header class="modal-head playlist-detail-head">
          <div class="playlist-detail-title">${title}</div>
          <span class="playlist-menu-wrap">
            <button type="button" class="btn ghost playlist-manage-button" data-action="playlist-manage-menu" ${modal.busy ? 'disabled' : ''}>歌曲管理</button>
            ${modal.menu ? `<div class="playlist-dropdown playlist-manage-dropdown">
              <button type="button" data-action="playlist-add-songs">新增歌曲</button>
              <button type="button" class="is-danger" data-action="playlist-remove-mode">删除歌曲</button>
            </div>` : ''}
          </span>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭" ${modal.busy ? 'disabled' : ''}>×</button>
        </header>
        <div class="playlist-detail-body">
          <div class="playlist-detail-description"><span>简介：</span>${description}</div>
          ${modal.error ? `<p class="playlist-error">${esc(modal.error)}</p>` : ''}
          <div class="playlist-song-table">
            <div class="playlist-song-row playlist-song-head"><span>序号</span><span>歌曲标题</span><span>时长</span><span>歌手</span><span>专辑</span></div>
            ${playlist.songs.length ? renderPlaylistSongRows(playlist, modal)
              : '<p class="playlist-song-empty">暂无歌曲，请通过“歌曲管理 → 新增歌曲”添加。</p>'}
          </div>
          ${modal.deleteMode ? `<footer class="playlist-delete-song-actions">
            <button type="button" class="btn danger" data-action="playlist-remove-confirm" ${!modal.selectedSongs.length || modal.busy ? 'disabled' : ''}>确定</button>
            <button type="button" class="btn ghost" data-action="playlist-remove-cancel" ${modal.busy ? 'disabled' : ''}>取消</button>
          </footer>` : ''}
        </div>
      </section>
    </div>`;
}

function renderPlaylistCreateModal() {
  const modal = state.modal;
  const draft = modal.draft;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel playlist-create-panel" role="dialog" aria-modal="true" aria-label="新建播放列表">
        <header class="modal-head"><div><h2>新建播放列表</h2></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭" ${modal.busy ? 'disabled' : ''}>×</button></header>
        <div class="playlist-create-body">
          <label>列表标题：<input type="text" data-playlist-draft="title" value="${attr(draft.title)}" maxlength="80" ${modal.busy ? 'disabled' : ''}></label>
          <label>列表简介：<textarea data-playlist-draft="description" rows="3" maxlength="500" ${modal.busy ? 'disabled' : ''}>${esc(draft.description)}</textarea></label>
          <div class="playlist-create-songs"><h3>歌曲列表</h3>
            ${draft.songs.length ? draft.songs.map((name) => `<p>${esc(playlistSongTitle(name))}</p>`).join('') : ''}
            <button type="button" class="playlist-create-song-empty" data-action="playlist-create-add-songs" ${modal.busy ? 'disabled' : ''}>＋ 添加歌曲</button>
          </div>
          ${modal.error ? `<p class="playlist-error">${esc(modal.error)}</p>` : ''}
          <footer class="playlist-create-actions">
            <button type="button" class="btn primary" data-action="playlist-create-confirm" ${modal.busy ? 'disabled' : ''}>创建</button>
            <button type="button" class="btn ghost" data-action="close-modal" ${modal.busy ? 'disabled' : ''}>取消</button>
          </footer>
        </div>
      </section>
    </div>`;
}

function renderPlaylistDeleteModal() {
  const playlist = playlistById(state.modal.id);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel confirm-panel" role="dialog" aria-modal="true" aria-label="删除播放列表">
        <header class="modal-head"><div><h2>删除播放列表</h2></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></header>
        <p class="confirm-message">确定删除「${esc(playlist?.title || '')}」吗？仅删除列表，不删除其中的音乐文件。</p>
        <div class="confirm-actions">
          <button type="button" class="btn danger" data-action="playlist-delete-confirm" data-playlist-id="${attr(state.modal.id)}">确认删除</button>
          <button type="button" class="btn ghost" data-action="close-modal">取消</button>
        </div>
      </section>
    </div>`;
}

function playlistPickerFiles() {
  const query = String(state.modal?.query || '').trim().toLowerCase();
  return state.music.files.filter((file) => !query || file.name.toLowerCase().includes(query));
}

function renderPlaylistPickerList() {
  const files = playlistPickerFiles();
  return files.length ? files.map((file) => {
    const selected = state.modal.selected.includes(file.name);
    return `<button type="button" class="playlist-picker-row ${selected ? 'is-selected' : ''}"
      data-action="playlist-pick-toggle" data-music-name="${attr(file.name)}">
      <span>${selected ? '☑' : '☐'}</span><strong>${esc(playlistSongTitle(file.name))}</strong><small>${esc(file.name)}</small>
    </button>`;
  }).join('') : '<p class="empty-note">没有匹配的音乐文件。</p>';
}

function renderPlaylistPickerModal() {
  window.setTimeout(() => {
    const list = document.getElementById('playlist-picker-list');
    if (list) list.innerHTML = renderPlaylistPickerList();
  }, 0);
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel playlist-picker-panel" role="dialog" aria-modal="true" aria-label="选择歌曲">
        <header class="modal-head"><div><h2>选择歌曲</h2><p>从当前音乐目录选择，支持单选和多选，不复制文件。</p></div>
          <button type="button" class="modal-close" data-action="close-modal" aria-label="关闭">×</button></header>
        <div class="playlist-picker-body">
          <input type="search" class="search-input" data-playlist-picker-search placeholder="搜索歌曲文件名" value="${attr(state.modal.query)}">
          <button type="button" class="btn ghost" data-action="playlist-pick-all">全选 / 取消全选</button>
          <div class="playlist-picker-list" id="playlist-picker-list">${renderPlaylistPickerList()}</div>
          <footer class="playlist-create-actions">
            <button type="button" class="btn primary" data-action="playlist-pick-confirm" ${!state.modal.selected.length ? 'disabled' : ''}>确定（${state.modal.selected.length}）</button>
            <button type="button" class="btn ghost" data-action="close-modal">取消</button>
          </footer>
        </div>
      </section>
    </div>`;
}

function beginPlaylistEdit(field) {
  if (state.modal?.kind !== 'playlist-detail' || state.modal.busy) return;
  state.modal.editing = field;
  state.modal.menu = false;
  renderModal();
}

async function savePlaylistField(id, field, value) {
  const modal = state.modal;
  const playlist = playlistById(id);
  if (modal?.kind !== 'playlist-detail' || !playlist || modal.busy) return;
  const nextValue = field === 'title' ? String(value || '').trim() : String(value || '');
  if (field === 'title' && !nextValue) {
    modal.error = '列表标题不能为空。';
    renderModal();
    return;
  }
  modal.busy = true;
  modal.error = '';
  const updated = { ...playlist, [field]: nextValue };
  const result = await playlistAction('update', {
    id, playlist_id: id, playlist: updated, [field]: nextValue,
  });
  if (state.modal?.kind === 'playlist-detail' && state.modal.id === id) {
    state.modal.busy = false;
    state.modal.editing = null;
    if (!result) state.modal.error = '保存失败，已恢复原值。';
    renderModal();
  }
}

async function createPlaylist() {
  const modal = state.modal;
  if (modal?.kind !== 'playlist-create' || modal.busy) return;
  const title = String(modal.draft.title || '').trim();
  if (!title) {
    modal.error = '请输入列表标题。';
    renderModal();
    return;
  }
  modal.busy = true;
  modal.error = '';
  renderModal();
  const result = await playlistAction('create', {
    title,
    description: String(modal.draft.description || ''),
    songs: [...modal.draft.songs],
  });
  if (!result) {
    if (state.modal?.kind === 'playlist-create') {
      state.modal.busy = false;
      state.modal.error = '创建失败，请重试。';
      renderModal();
    }
    return;
  }
  const id = result.playlist?.id || result.playlist_id || result.id;
  state.modal = null;
  if (id) openPlaylistDetail(id);
  else renderModal();
}

async function confirmPlaylistPicker() {
  const picker = state.modal;
  if (picker?.kind !== 'playlist-picker' || !picker.selected.length) return;
  const returnTo = picker.returnTo;
  const selected = [...picker.selected];
  if (returnTo?.kind === 'playlist-create') {
    const duplicates = selected.filter((name) => returnTo.draft.songs.includes(name));
    returnTo.draft.songs = [...new Set([...returnTo.draft.songs, ...selected])];
    state.modal = returnTo;
    renderModal();
    if (duplicates.length) showToast('歌曲已存在');
    return;
  }
  if (returnTo?.kind === 'playlist-detail') {
    state.modal = returnTo;
    await playlistAction('add-songs', {
      id: returnTo.id, playlist_id: returnTo.id, names: selected, songs: selected,
    });
    if (state.modal?.kind === 'playlist-detail') renderModal();
  }
}

function handlePlaylistViewAction(actionNode) {
  const action = actionNode.dataset.action || '';
  if (!action.startsWith('playlist-')) return false;
  const id = actionNode.dataset.playlistId;
  if (action === 'playlist-create') openPlaylistCreate();
  else if (action === 'playlist-open') openPlaylistDetail(id);
  else if (action === 'playlist-play') playPlaylist(id);
  else if (action === 'playlist-mode-menu' || action === 'playlist-menu') {
    const kind = action === 'playlist-mode-menu' ? 'mode' : 'row';
    state.music.menu = state.music.menu?.id === id && state.music.menu.kind === kind
      ? null : { id, kind };
    render();
  } else if (action === 'playlist-mode-select') {
    const playlist = playlistById(id);
    state.music.menu = null;
    if (playlist) playlistAction('update', {
      id, playlist_id: id, mode: actionNode.dataset.mode,
      playlist: { ...playlist, mode: actionNode.dataset.mode },
    });
  } else if (action === 'playlist-pin') {
    state.music.menu = null;
    playlistAction('pin', { id, playlist_id: id });
  } else if (action === 'playlist-delete') {
    state.music.menu = null;
    state.modal = { kind: 'playlist-delete', id };
    renderModal();
  } else return false;
  return true;
}

function handlePlaylistModalAction(actionNode) {
  const action = actionNode.dataset.action || '';
  if (!action.startsWith('playlist-')) return false;
  const modal = state.modal;
  const id = actionNode.dataset.playlistId || modal?.id;
  if (action === 'playlist-edit-title') beginPlaylistEdit('title');
  else if (action === 'playlist-edit-description') beginPlaylistEdit('description');
  else if (action === 'playlist-manage-menu') {
    modal.menu = !modal.menu;
    renderModal();
  } else if (action === 'playlist-add-songs' || action === 'playlist-create-add-songs') {
    openPlaylistPicker();
  } else if (action === 'playlist-remove-mode') {
    modal.deleteMode = true;
    modal.selectedSongs = [];
    modal.menu = false;
    renderModal();
  } else if (action === 'playlist-song-toggle' && modal?.deleteMode) {
    const name = actionNode.dataset.musicName;
    modal.selectedSongs = modal.selectedSongs.includes(name)
      ? modal.selectedSongs.filter((item) => item !== name)
      : [...modal.selectedSongs, name];
    renderModal();
  } else if (action === 'playlist-remove-cancel') {
    modal.deleteMode = false;
    modal.selectedSongs = [];
    renderModal();
  } else if (action === 'playlist-remove-confirm') {
    const selected = [...modal.selectedSongs];
    playlistAction('remove-songs', {
      id, playlist_id: id, names: selected, songs: selected,
    }).then((result) => {
      if (result && state.modal?.kind === 'playlist-detail') {
        state.modal.deleteMode = false;
        state.modal.selectedSongs = [];
        renderModal();
      }
    });
  } else if (action === 'playlist-song-play') {
    playPlaylist(id, Number(actionNode.dataset.songIndex));
  } else if (action === 'playlist-create-confirm') {
    createPlaylist();
  } else if (action === 'playlist-pick-toggle') {
    const name = actionNode.dataset.musicName;
    modal.selected = modal.selected.includes(name)
      ? modal.selected.filter((item) => item !== name)
      : [...modal.selected, name];
    renderModal();
  } else if (action === 'playlist-pick-all') {
    const names = playlistPickerFiles().map((file) => file.name);
    const allSelected = names.length && names.every((name) => modal.selected.includes(name));
    modal.selected = allSelected
      ? modal.selected.filter((name) => !names.includes(name))
      : [...new Set([...modal.selected, ...names])];
    renderModal();
  } else if (action === 'playlist-pick-confirm') {
    confirmPlaylistPicker();
  } else if (action === 'playlist-delete-confirm') {
    playlistAction('delete', { id, playlist_id: id }).then((result) => {
      if (result) {
        state.modal = null;
        renderModal();
      }
    });
  } else return false;
  return true;
}

function handlePlaylistModalInput(event) {
  const target = event.target;
  if (state.modal?.kind === 'playlist-create' && target.matches('[data-playlist-draft]')) {
    state.modal.draft[target.dataset.playlistDraft] = target.value;
    return true;
  }
  if (state.modal?.kind === 'playlist-picker' && target.matches('[data-playlist-picker-search]')) {
    state.modal.query = target.value;
    const list = document.getElementById('playlist-picker-list');
    if (list) list.innerHTML = renderPlaylistPickerList();
    return true;
  }
  return false;
}

function handlePlaylistFocusOut(event) {
  const target = event.target;
  if (!target.matches('[data-playlist-edit-field]')) return false;
  savePlaylistField(
    target.dataset.playlistId,
    target.dataset.playlistEditField,
    target.value,
  );
  return true;
}

function handlePlaylistKeydown(event) {
  if (event.key === 'Enter' && event.target.matches('[data-playlist-edit-field="title"]')) {
    event.preventDefault();
    event.target.blur();
    return true;
  }
  return false;
}

function loadSettingsVersion() {
  if (!isAppShell()) return;
  try {
    const raw = window.SanArenaBridge.getVersion();
    state.settings.version = JSON.parse(raw);
  } catch (error) {
    state.settings.version = { error: String(error && error.message || error) };
  }
  state.settings.versionLoaded = true;
}

function formatVersionInfo(version) {
  if (!version) return '未知版本';
  if (version.error) return `读取失败：${version.error}`;
  // v5.19：显示版本号 + 时间（已安装副本取 applied_at，开发树取版本化
  // 提交时间——ISO 格式转成 YYYY-MM-DD HH:MM:SS）；无版本号（旧数据且
  // git 推导不可用）回退旧的来源文本。
  const label = version.version ? String(version.version) : '';
  const rawTime = version.applied_at || version.version_time || '';
  const time = rawTime ? rawTime.replace('T', ' ').replace(/\+.*$/, '').replace(/Z$/, '') : '';
  if (label) return time ? `${label} · ${time}` : label;
  if (version.source === 'initial') {
    return `首发版本${version.commit ? `（${version.commit}）` : ''}${time ? ` · ${time}` : ''}`;
  }
  const source = version.source && String(version.source).startsWith('github:')
    ? `GitHub ${String(version.source).slice(7, 19)}`
    : (version.source || '更新包');
  return `${source}${time ? ` · ${time}` : ''}`;
}

function renderSettingsTabs() {
  const section = state.settings.section || 'version';
  return `
    <nav class="settings-tabs" role="tablist" aria-label="设置模块">
      <button type="button" class="settings-tab ${section === 'version' ? 'is-active' : ''}"
        data-action="settings-section" data-section="version" role="tab" aria-selected="${section === 'version'}">版本</button>
      <button type="button" class="settings-tab ${section === 'music' ? 'is-active' : ''}"
        data-action="settings-section" data-section="music" role="tab" aria-selected="${section === 'music'}">音乐</button>
    </nav>`;
}

function renderVersionSettings(versionText, versionHasError, notesLine) {
  const appMode = isAppShell();
  return `
    <div class="settings-module" role="tabpanel" aria-label="版本设置">
      <section class="settings-section">
        <header class="settings-section-head"><h2>当前版本</h2></header>
        <div class="settings-section-body">
          <p class="settings-version ${versionHasError ? 'is-error' : ''}">${esc(versionText)}</p>
          ${notesLine}
        </div>
      </section>
      <section class="settings-section">
        <header class="settings-section-head"><h2>版本更新</h2></header>
        <div class="settings-section-body">
          <div class="setting-row setting-update-row">
            <div class="setting-copy"><h3>在线更新</h3><p>从 GitHub 仓库下载最新文件，更新完成后自动重启。注意，本地武将养成数据与已配置队伍数据不受影响。</p></div>
            <div class="setting-actions setting-actions-update">${renderGithubUpdateControls()}</div>
          </div>
          <div class="setting-row">
            <div class="setting-copy"><h3>本地更新</h3><p>选择本地 zip 更新包（在线更新不可用时的兜底；更新包由 PC 端 android/tools/make_zip.py 生成）。</p></div>
            <div class="setting-actions">
              <button type="button" class="btn ghost settings-action" data-action="app-update-local"
                ${(!appMode || isGithubUpdateBusy()) ? 'disabled' : ''}>
                ${state.settings.picking ? '请在弹窗中选择文件……' : '选择 zip 文件更新'}
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>`;
}

function renderMusicSettings() {
  const music = state.music;
  const directory = music.loading && !music.directory
    ? '正在读取音乐目录……'
    : (music.directory || '尚未读取音乐目录');
  return `
    <div class="settings-module" role="tabpanel" aria-label="音乐设置">
      <section class="settings-section">
        <header class="settings-section-head"><h2>音乐</h2></header>
        <div class="settings-section-body">
          <div class="setting-row">
            <div class="setting-copy"><h3>音乐存储位置</h3><p class="music-directory">${esc(directory)}</p></div>
            <div class="setting-actions"><button type="button" class="btn ghost settings-action" data-action="music-open" ${music.busy ? 'disabled' : ''}>打开</button></div>
          </div>
          <div class="setting-row">
            <div class="setting-copy"><h3>音乐文件</h3><p>按文件名顺序循环播放目录内全部音乐。当前 ${music.files.length} 首；导入与导出不会删除源文件。</p></div>
            <div class="setting-actions">
              <button type="button" class="btn ghost settings-action" data-action="music-import" ${music.busy ? 'disabled' : ''}>${music.busy ? '请稍候…' : '导入'}</button>
              <button type="button" class="btn ghost settings-action" data-action="music-export" ${music.busy || !music.files.length ? 'disabled' : ''}>导出</button>
            </div>
          </div>
        </div>
      </section>
      ${renderPlaylistSection()}
    </div>`;
}

function syncMobileBottomInset() {
  let inset = null;
  if (isAppShell() && typeof window.SanArenaBridge.getInsetsDebug === 'function') {
    try {
      const debug = JSON.parse(window.SanArenaBridge.getInsetsDebug());
      const value = Number(debug.sbBottom);
      if (Number.isFinite(value)) inset = Math.max(0, value);
    } catch (_error) { /* 无桥/旧桥回退 safe-area */
    }
  }
  if (inset === null) {
    document.documentElement.style.removeProperty('--mobile-nav-bottom');
  } else {
    document.documentElement.style.setProperty('--mobile-nav-bottom', `${inset}px`);
  }
}

function renderSettingsPage() {
  syncMobileBottomInset();
  if (isAppShell() && !state.settings.versionLoaded) {
    window.setTimeout(() => {
      loadSettingsVersion();
      if (state.route === 'settings') render();
    }, 0);
  }
  const appMode = isAppShell();
  // v5.19：版本统一走 /api/version（手机端同源本地服务，旧 APK 也可用；
  // fetch 失败的手机壳回退桥 getVersion）。
  if (!state.settings.webVersion.loaded) {
    state.settings.webVersion.loaded = true;
    window.setTimeout(async () => {
      try {
        const resp = await fetch('/api/version');
        const data = await resp.json();
        state.settings.webVersion.data = data.version || null;
      } catch (_error) {
        state.settings.webVersion.data = null;
        if (appMode) loadSettingsVersion();
      }
      if (state.route === 'settings') render();
    }, 0);
  }
  if (state.settings.section === 'music' && !state.music.loaded && !state.music.loading) {
    window.setTimeout(() => {
      loadMusicLibrary().catch((error) => {
        showToast(`音乐目录读取失败：${error.message || error}`);
      }).finally(() => {
        if (state.route === 'settings') render();
      });
    }, 0);
  }
  if (state.settings.section === 'music' && !state.music.playlistsLoaded && !state.music.playlistsLoading) {
    window.setTimeout(() => {
      loadPlaylists().catch((error) => {
        showToast(`播放列表读取失败：${error.message || error}`);
      }).finally(() => {
        if (state.route === 'settings') render();
      });
    }, 0);
  }
  const versionData = state.settings.webVersion.data;
  const versionText = versionData
    ? (Object.keys(versionData).length
      ? formatVersionInfo(versionData)
      : (appMode ? '首发版本（尚未更新）' : '工作区版本（未打包）'))
    : (appMode && state.settings.version
      ? formatVersionInfo(state.settings.version)
      : '读取版本中……');
  const versionHasError = appMode && state.settings.version && state.settings.version.error;
  // v5.19：当前版本下方小字改为「当前版本更新说明」（手机与网页都显示；
  // 单行省略，悬停看全文）。
  const notesSource = versionData || (appMode ? state.settings.version : null);
  const versionNotes = (notesSource && notesSource.notes) || '';
  const notesLine = `<p class="settings-hint settings-notes-line" title="${attr(versionNotes || '暂无说明')}">当前版本更新说明：${esc(versionNotes || '暂无说明')}</p>`;
  return `
    <section class="settings-page">
      <div class="settings-layout">
        ${renderSettingsTabs()}
        <div class="settings-content">
          ${state.settings.section === 'music'
            ? renderMusicSettings()
            : renderVersionSettings(versionText, versionHasError, notesLine)}
        </div>
      </div>
    </section>`;
}

/** v5.05：在线更新是否进行中（本地更新按钮与重复触发共用）。 */
function isGithubUpdateBusy() {
  const phase = (state.settings.updateState || {}).phase;
  return phase !== 'idle' && phase !== 'success' && phase !== 'failed';
}

function renderRemoteTestLine(channel, entries, phase, error) {
  if (phase === 'idle') return '';
  if (phase === 'running') {
    return `<p class="remote-test-row"><span>${esc(channel)} 正在测试连通性……</span><span></span></p>`;
  }
  if (error) {
    return `<p class="remote-test-row is-fail"><span>${esc(channel)} 测试失败：${esc(error)}</span><span></span></p>`;
  }
  const allOk = entries.every(([, point]) => point && point.ok);
  return `<p class="remote-test-row ${allOk ? '' : 'is-fail'}">
    ${entries.map(([name, point]) => {
      const text = point
        ? `${name} ${point.ok ? `可达（${point.latency_ms}ms）` : `不可达：${point.error || '失败'}`}`
        : `${name} 未测`;
      return `<span>${esc(text)}</span>`;
    }).join('')}
  </p>`;
}

/** v5.05：连通性测试按钮 + 主按钮「符号 + 进度条」状态控件（在线更新卡）。 */
function renderGithubUpdateControls() {
  const test = state.settings.githubTest || {};
  const giteeTest = state.settings.giteeTest || {};
  const update = state.settings.updateState || { phase: 'idle', percent: 0 };
  const busy = isGithubUpdateBusy();
  const testLines = [
    renderRemoteTestLine('GitHub', [
      ['GitHub · api.github.com', test.api],
      ['codeload.github.com', test.codeload],
    ], test.phase || 'idle', test.error || ''),
    renderRemoteTestLine('Gitee', [
      ['Gitee · 仓库 API', giteeTest.api],
      ['标签归档', giteeTest.archive],
    ], giteeTest.phase || 'idle', giteeTest.error || ''),
  ].join('');
  let control;
  if (update.phase === 'idle') {
    control = `
      <button type="button" class="btn settings-update-btn" data-action="app-update-github">
        检查并更新
      </button>`;
  } else {
    const spinning = update.phase === 'connecting';
    const ok = update.phase === 'success';
    const fail = update.phase === 'failed';
    // v5.06：连接成功（含下载/应用中）即绿勾——旋转圈仅连接阶段；失败红叉
    const glyph = spinning
      ? '<span class="update-glyph is-spinning" aria-hidden="true"></span>'
      : `<span class="update-glyph ${fail ? 'is-fail' : 'is-ok'}" aria-hidden="true">${fail ? '✕' : '✓'}</span>`;
    const noTotal = !update.total;
    const percent = ok ? 100 : (update.percent || 0);
    // 下载/更新文字统一放在进度条左下；未知大小时只显示真实字节数。
    const progressCaption = update.phase === 'downloading'
      ? updateDownloadCaption(update, noTotal, percent)
      : update.phase === 'applying' ? `更新中 · ${percent}%` : '';
    const stageText = {
      connecting: '连接更新源……',
      downloading: '',
      applying: '',
      success: update.alreadyLatest
        ? '本地已是最新版本，无需更新'
        : '更新成功，正在重启……',
      failed: '更新失败',
    }[update.phase] || '';
    const barClass = (spinning || (update.phase === 'downloading' && noTotal))
      ? ' is-indeterminate'
      : '';
    control = `
      <div class="update-status" data-update-phase="${esc(update.phase)}">
        <div class="update-status-row">
          ${glyph}
          <div class="update-progress-stack">
            <div class="update-progress${barClass}"><span style="width:${percent}%"></span></div>
            ${progressCaption ? `<p class="update-progress-caption">${esc(progressCaption)}</p>` : ''}
          </div>
        </div>
        ${stageText ? `<p class="update-stage">${esc(stageText)}</p>` : ''}
        ${fail && update.message ? `<p class="update-error">${esc(update.message)}</p>` : ''}
      </div>`;
  }
  return `
    <button type="button" class="btn ghost github-test-btn" data-action="remote-test"
      ${(busy || test.phase === 'running' || giteeTest.phase === 'running') ? 'disabled' : ''}>测试远端仓库连通性</button>
    <div class="remote-test-results">${testLines}</div>
    ${control}
    ${update.phase === 'failed'
      ? '<button type="button" class="btn ghost update-channel-retry" data-action="app-update-github">重新选择渠道</button>'
      : ''}`;
}

function handleAppUpdateResult(payload) {
  state.settings.picking = false;
  const ok = Boolean(payload && payload.ok);
  // v5.07：已是最新版本（Python 侧比对 commit 后不下载）。显式 flag 优先；
  // 旧 Kotlin 桥不转发 already_latest，但 ok 且无需重启只会在「没换码」时
  // 出现，据此兜底判定——手机端无需换 APK 即可获得该提示。
  const alreadyLatest = Boolean(payload && payload.already_latest)
    || (ok && payload.restart_required === false);
  const source = state.settings.updateState?.source || 'settings';
  state.settings.updateState = {
    phase: ok ? 'success' : 'failed',
    percent: ok ? 100 : 0,
    done: 0,
    total: 0,
    alreadyLatest,
    source,
    message: ok ? '' : String((payload && payload.message) || '未知错误'),
  };
  stopWebUpdatePolling();
  if (state.route === 'settings') render();
  if (alreadyLatest) {
    closeUpdatePrompt();
    showToast('本地已是最新版本，无需更新', 'is-success');
  } else if (ok) {
    // v5.19：成功即自动重启（弹窗进入「正在重启」，设置页 stageText 同步）。
    announceUpdateSuccess();
  } else {
    const message = String((payload && payload.message) || '未知错误');
    if (state.updatePrompt || source === 'prompt') {
      state.updatePrompt = { phase: 'failed', remote: {}, message };
      renderUpdatePrompt();
      if (state.route === 'settings') render();
    } else {
      showToast(`更新失败：${message}`, 'is-error');
    }
  }
}

window.__onAppUpdate = handleAppUpdateResult;
window.__onLocalUpdateResult = handleAppUpdateResult;

/** v5.06：字节数可读格式（codeload 无 Content-Length 时的进度显示）。 */
function fmtUpdateBytes(bytes) {
  const value = Number(bytes) || 0;
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  if (value >= 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${value} B`;
}

/** v5.06：进度应用（桥回调与网页轮询共用）；返回是否终态。 */
function applyUpdateProgressPayload(payload) {
  const update = state.settings.updateState;
  if (!update || update.phase === 'success' || update.phase === 'failed') return true;
  const stage = String((payload && payload.stage) || '');
  const total = Number((payload && payload.total) || 0);
  const done = Number((payload && payload.done) || 0);
  // v5.22：下载源标注（服务端择优后写入 status；手机桥经 __onAppUpdateState）。
  if (payload && payload.source) update.downloadSource = String(payload.source);
  const part = total > 0 ? Math.max(0, Math.min(100, Math.round(done * 100 / total))) : 0;
  // 总进度映射：download 0-80%，extract/apply 80-100%
  let percent = update.percent || 0;
  if (stage === 'download') percent = Math.round(part * 0.8);
  else if (stage === 'extract') percent = 80 + Math.round(part * 0.15);
  else if (stage === 'apply') percent = 95;
  if (stage === 'extract' || stage === 'apply') update.phase = 'applying';
  else if (stage === 'download') update.phase = 'downloading';
  update.percent = Math.max(percent, update.percent || 0);
  update.done = done;
  update.total = total;
  // v5.19：弹窗开着（进度态）时同步重渲染。
  if (state.updatePrompt && state.updatePrompt.phase === 'progress') renderUpdatePrompt();
  if (state.route === 'settings') render();
  return false;
}

window.__onAppUpdateProgress = function (payload) {
  applyUpdateProgressPayload(payload);
};

/** v5.05：连通性测试回调（APP 桥）。 */
window.__onGithubTest = function (payload) {
  applyGithubTestPayload(payload);
};

/** v5.06：连通性结果统一应用（桥回调与网页 fetch 共用）。 */
function applyGithubTestPayload(payload) {
  const test = { phase: 'done', api: null, codeload: null, error: '' };
  if (payload && payload.error) {
    test.error = String(payload.error);
  } else {
    test.api = payload && payload.api;
    test.codeload = payload && payload.codeload;
  }
  state.settings.githubTest = test;
  if (state.route === 'settings') render();
}

let webUpdatePollTimer = null;

function stopWebUpdatePolling() {
  if (webUpdatePollTimer) {
    window.clearInterval(webUpdatePollTimer);
    webUpdatePollTimer = null;
  }
}

function startGithubConnectivityTest() {
  if (isGithubUpdateBusy()) return;
  state.settings.githubTest = { phase: 'running', api: null, codeload: null, error: '' };
  render();
  if (isAppShell() && typeof window.SanArenaBridge.testGithub === 'function') {
    try {
      window.SanArenaBridge.testGithub('__onGithubTest');
    } catch (error) {
      applyGithubTestPayload({ error: String(error && error.message || error) });
    }
    return;
  }
  // v5.06：网页模式走 /api/update/ping
  fetch('/api/update/ping')
    .then((resp) => resp.json())
    .then((data) => applyGithubTestPayload(data))
    .catch((error) => applyGithubTestPayload({ error: String(error && error.message || error) }));
}

/** v5.22：Gitee 下载通道连通性测试——手机与网页统一走 /api/update/ping
 * （WebView 同源 fetch，无需桥与重建 APK）。 */
function startGiteeConnectivityTest() {
  if (isGithubUpdateBusy()) return;
  state.settings.giteeTest = { phase: 'running', api: null, archive: null, error: '' };
  render();
  fetch('/api/update/ping?target=gitee')
    .then((resp) => resp.json())
    .then((data) => {
      state.settings.giteeTest = {
        phase: 'done',
        api: (data && data.api) || null,
        archive: (data && data.archive) || null,
        error: (data && data.error) || '',
      };
      if (state.route === 'settings') render();
    })
    .catch((error) => {
      state.settings.giteeTest = {
        phase: 'done', api: null, archive: null,
        error: String(error && error.message || error),
      };
      if (state.route === 'settings') render();
    });
}

function startRemoteConnectivityTest() {
  if (isGithubUpdateBusy()) return;
  // 两条通道独立并行，各自完成即更新对应行。
  startGithubConnectivityTest();
  startGiteeConnectivityTest();
}

let updateChannelSource = 'settings';

function openUpdateChannelPicker(source = 'settings') {
  if (isGithubUpdateBusy()) return;
  updateChannelSource = source;
  state.modal = { kind: 'update-channel', saving: false, error: '' };
  renderModal();
}

function renderUpdateChannelModal() {
  const selected = state.settings.updateChannel || 'github';
  const saving = Boolean(state.modal?.saving);
  const option = (channel, label) => `
    <button type="button" class="btn update-channel-option ${selected === channel ? 'is-selected' : ''}"
      data-action="select-update-channel" data-channel="${channel}"
      aria-pressed="${selected === channel}" ${saving ? 'disabled' : ''}>${label}</button>`;
  return `
    <div class="modal-backdrop" data-modal-backdrop>
      <section class="modal-panel update-channel-panel" role="dialog" aria-modal="true" aria-label="选择更新渠道">
        <header class="modal-head">
          <div><p class="eyebrow">UPDATE CHANNEL</p><h2>选择更新渠道</h2></div>
          <button type="button" class="modal-close" data-action="cancel-update-channel" aria-label="关闭" ${saving ? 'disabled' : ''}>×</button>
        </header>
        <div class="update-channel-body">
          <div class="update-channel-choice github">
            <h3>Github</h3>
            <p>主仓库与 Release 信息完整，版本和更新说明优先；国内直连可能不稳定。</p>
          </div>
          <div class="update-channel-choice gitee">
            <h3>Gitee</h3>
            <p>国内访问通常更快、更稳定；依赖镜像同步，最新提交或标签可能稍晚，未同步时请稍后重试。</p>
          </div>
          ${state.modal?.error ? `<p class="update-channel-error">${esc(state.modal.error)}</p>` : ''}
          <div class="update-channel-actions">
            ${option('github', 'Github')}
            ${option('gitee', 'Gitee')}
            <button type="button" class="btn ghost" data-action="cancel-update-channel" ${saving ? 'disabled' : ''}>取消</button>
          </div>
          ${saving ? '<p class="update-channel-saving">正在保存渠道选择……</p>' : ''}
        </div>
      </section>
    </div>`;
}

async function selectUpdateChannel(channel) {
  if (!['github', 'gitee'].includes(channel) || state.modal?.kind !== 'update-channel'
      || state.modal.saving) return;
  state.settings.updateChannel = channel;
  try { window.localStorage.setItem(UPDATE_CHANNEL_STORAGE_KEY, channel); } catch (_error) { /* 忽略 */ }
  state.modal.saving = true;
  state.modal.error = '';
  renderModal();
  try {
    const response = await fetch('/api/update/channel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channel }),
    });
    const payload = await response.json();
    if (!response.ok || !payload.ok) throw new Error(payload.error || `HTTP ${response.status}`);
    const source = updateChannelSource;
    state.modal = null;
    renderModal();
    startGithubUpdateFlow(source);
  } catch (error) {
    if (state.modal?.kind !== 'update-channel') return;
    state.modal.saving = false;
    state.modal.error = error.message || '渠道保存失败，请重试。';
    renderModal();
  }
}

function startAppUpdateFromGithub() {
  openUpdateChannelPicker('settings');
}

function startAppUpdateFromLocalFile() {
  if (!isAppShell() || isGithubUpdateBusy()) return;
  const input = document.getElementById('local-update-input');
  if (!input) return;
  state.settings.picking = true;
  render();
  input.value = '';
  input.click();
  // 兜底：用户取消选择器后（WebView 不触发 change）延迟复位提示。
  window.setTimeout(() => {
    if (state.settings.picking) {
      state.settings.picking = false;
      if (state.route === 'settings') render();
    }
  }, 60_000);
}

// ---------------------------------------------------------------------------
// v5.00：竖屏新手教程（关键操作等待式）
// ---------------------------------------------------------------------------

const TUTORIAL_DISMISS_KEY = 'arena_tutorial_dismissed';
const TUTORIAL_ROOT = document.getElementById('tutorial-root');
const TUTORIAL_MEDIA = '(orientation: portrait), (max-width: 699px)';

function tutorialDismissed() {
  try {
    return window.localStorage.getItem(TUTORIAL_DISMISS_KEY) === '1';
  } catch (_error) {
    return false;
  }
}

function isPortraitMode() {
  return window.matchMedia(TUTORIAL_MEDIA).matches;
}

function maybeStartTutorialPrompt() {
  if (tutorialDismissed() || !isPortraitMode()) return;
  if (!state.catalog) return;
  state.modal = {
    kind: 'tutorial-prompt',
    checked: false,
  };
  renderModal();
}

function renderTutorialPromptModal() {
  const modal = state.modal;
  return `
    <div class="modal-backdrop tutorial-prompt-backdrop" data-modal-backdrop>
      <section class="modal-panel tutorial-prompt-panel" role="dialog" aria-modal="true" aria-label="新手教程">
        <header class="modal-head">
          <div>
            <p class="eyebrow">TUTORIAL</p>
            <h2>新手教程</h2>
          </div>
        </header>
        <p class="confirm-message">是否展示新手教程？</p>
        <label class="tutorial-dismiss-check">
          <input type="checkbox" data-tutorial-dismiss ${modal.checked ? 'checked' : ''}>
          <span>不再显示教程</span>
        </label>
        <footer class="modal-actions">
          <button type="button" class="btn" data-action="tutorial-start">是</button>
          <button type="button" class="btn ghost" data-action="tutorial-decline">否</button>
        </footer>
      </section>
    </div>`;
}

function generalInSlot(team, slotIndex, uidPart) {
  const slot = state.teams[team] && state.teams[team][slotIndex];
  // 槽位结构：{ general, troops, level, ... }——uid 在 general 上。
  const uid = String(
    (slot && slot.general && slot.general.uid) || (slot && slot.uid) || '',
  );
  return uid.includes(uidPart);
}

function tutorialGeneralDetailOpen(uidPart) {
  const modal = state.modal;
  return Boolean(
    modal
      && modal.kind === 'general-detail'
      && String(modal.generalUid || modal.uid || '').includes(uidPart),
  );
}

/**
 * v5.01：槽位变化检测工厂（第 4 步「武将框说明」混合等待用）。
 * 快照 A/B 两队全部槽位的 兵种/兵力/携带战法/自带选择，任一变化（换兵种、
 * 调兵力、换战法、换自带）即认为用户完成了文案所述操作。快照惰性建立；
 * reset 在每次（重）进入该步骤挂轮询前调用，防二次运行教程时旧快照误判。
 */
function makeSlotChangeCheck() {
  let snapshot = null;
  const take = () => ['A', 'B'].map((team) =>
    (state.teams[team] || []).map((slot) => {
      if (!slot || !slot.general) return '~';
      return [
        slot.general.uid,
        slot.troopType,
        slot.troops,
        (slot.carried || []).join('|'),
        slot.general.inherentSkillUid || '',
      ].join('#');
    }).join(';')).join('||');
  return {
    check: () => {
      if (snapshot === null) {
        snapshot = take();
        return false;
      }
      return take() !== snapshot;
    },
    reset: () => { snapshot = null; },
  };
}

/** 步骤表：wait ∈ next / click-target / check；route 步自动导航后进入。 */
const TUTORIAL_STEP_IDS = [
  'welcome', 'select-a', 'select-sp', 'card', 'select-b', 'seed', 'battle',
  'close-report', 'view-report', 'team-actions', 'open-menu', 'library',
  'detail', 'portrait', 'advance', 'level', 'troop', 'skill', 'points-tab',
  'points', 'close-detail', 'team-config', 'skill-library', 'ai', 'settings',
  'update', 'done',
];

// v5.32：教程「关闭战报」步的闩锁——对战需要时间，必须先等到战报真正
// 打开，再等用户关闭；否则 check 会在战报弹出前就成立而提前跳步。
let tutorialReportSeen = false;

const TUTORIAL_STEPS = [
  {
    title: '欢迎来到三战模拟器',
    text: '这里是布阵页。中间的空白武将框可以选择武将并上阵，A、B 两队各可上阵三名武将。',
    target: () => document.querySelector('.battle-main'),
    wait: 'next',
  },
  {
    title: '选择 A 队主将',
    text: '请点击 A 队最左侧的空白武将框，打开选将界面。',
    target: () => document.querySelector('.general-card.empty-card[data-team="A"][data-slot="0"]')
      || document.querySelector('.general-card[data-team="A"][data-slot="0"]'),
    wait: 'click-target',
  },
  {
    title: '上阵 SP马超',
    text: '在选将列表中找到并点击 SP马超，把他选为 A 队主将。',
    target: () => document.querySelector('#modal-root .modal-panel'),
    wait: { check: () => generalInSlot('A', 0, 'sp_ma_chao') },
  },
  {
    title: '武将框说明',
    text: '上阵后：点击「兵种」按钮可以更换兵种；兵力条可以拉动或直接改数值来调整兵力；点击战法框可以查看、更改或卸下战法。完成其中任意一项操作后会自动继续，也可以直接点「下一步」跳过练习。',
    target: () => document.querySelector('.general-card.has-general[data-team="A"][data-slot="0"]'),
    wait: { ...makeSlotChangeCheck(), allowNext: true },
  },
  {
    title: '选择 B 队主将',
    text: '请给 B 队主将框也选择 SP马超（两队是敌对双方，可以用同一名武将）。',
    target: () => document.querySelector('.general-card.empty-card[data-team="B"][data-slot="0"]')
      || document.querySelector('.general-card[data-team="B"][data-slot="0"]'),
    wait: { check: () => generalInSlot('B', 0, 'sp_ma_chao') },
  },
  {
    title: '对战与种子',
    text: '点击「对战」按钮可以模拟对战；使用下方的种子选择器输入不同种子，可以进行不同的模拟。',
    target: () => document.querySelector('.battle-btn'),
    wait: 'next',
  },
  {
    title: '开始对战',
    text: '请点击「对战」按钮，等待战报打开。',
    target: () => document.querySelector('.battle-btn'),
    wait: 'click-target',
  },
  {
    title: '关闭战报',
    text: '战报打开后，可以看到逐行战报。请点击右上角 × 关闭战报界面。',
    target: () => document.querySelector('#modal-root .modal-close'),
    wait: {
      // 本步（重新）渲染时调用：战报尚未打开才清零；战报已打开后的重渲染
      // 必须保留标记，否则会每 400ms 重渲染一次。
      reset: () => { if (!state.reportOpen) tutorialReportSeen = false; },
      check: () => {
        if (state.reportOpen && !tutorialReportSeen) {
          tutorialReportSeen = true;
          renderTutorialStep();  // 战报刚打开：让气泡锚定并高亮右上角 ×
          return false;
        }
        return tutorialReportSeen && !state.reportOpen;
      },
    },
  },
  {
    title: '查看战报',
    text: '关闭后，点击「战报」按钮可以随时查看刚才的战报；注意阵容变更后原战报将无法查看。',
    target: () => document.querySelector('.report-reopen-btn'),
    wait: 'next',
  },
  {
    id: 'team-actions',
    title: '一键上阵与一键下阵',
    text: '点击兵力条中的“A队”按钮。点击一键上阵后可以选择一队已经配置好的队伍快速上阵，点击一键下阵后会移除当前队伍已配置的所有武将。点击“B队”按钮也会展示相同的菜单。关于配置队伍的操作会在后续说明。',
    target: () => document.querySelector('.force-tag[data-team="A"]'),
    wait: { check: () => state.openTeamActions === 'A' },
  },
  {
    title: '打开菜单',
    text: '请点击左上角「三国演武场」旁的「演」字圆章，展开下拉菜单。',
    target: () => document.getElementById('brand-seal-node'),
    wait: 'click-target',
  },
  {
    title: '前往武将库',
    text: '请在菜单中点击「武将库」。',
    target: () => document.querySelector('.nav-drawer-item[data-nav="generals"]'),
    wait: { check: () => state.route === 'generals' },
  },
  {
    title: '查看武将详情',
    text: '请点击 SP马超的武将框，查看武将详情。',
    target: () => document.querySelector('.library-general-card[data-general-uid="sp_ma_chao"]')
      || (() => [...document.querySelectorAll('.library-general-card')]
        .find((card) => String(card.dataset.generalUid || '').includes('sp_ma_chao')) || null),
    wait: { check: () => tutorialGeneralDetailOpen('sp_ma_chao') },
  },
  {
    title: '武将立绘',
    text: '点击武将立绘可以更换、添加武将立绘。',
    target: () => document.querySelector('.detail-portrait-frame'),
    wait: 'next',
  },
  {
    title: '进阶与典藏/动态',
    text: '点击立绘底部的圆圈可以使武将进阶；点击立绘右上角的「典」「动」圆圈可以激活武将的典藏、动态。',
    target: () => document.querySelector('.detail-portrait-frame'),
    wait: 'next',
  },
  {
    title: '调整等级',
    text: '武将详情页的等级框及旁边的箭头可以调整武将等级（等级只能升不能降）。',
    target: () => document.querySelector('.level-input-wrap'),
    wait: 'next',
  },
  {
    title: '默认兵种',
    text: '「选用兵种」模块可以更换武将的默认兵种。',
    target: () => document.querySelector('[data-general-troop]'),
    wait: 'next',
  },
  {
    title: '携带战法',
    text: '点击下方的携带战法框，可以更换武将的默认携带战法。',
    target: () => document.querySelector('.carried-skill-row, .carried-skill-empty'),
    wait: 'next',
  },
  {
    title: '加点页',
    text: '请点击底部「加点」页签，切换到加点页面。',
    target: () => document.querySelector('.detail-tab[data-tab="points"]'),
    wait: 'click-target',
  },
  {
    title: '给武将加点',
    text: '在这个页面可以给武将加点：升级、进阶与典藏/动态都会提供自由属性点。',
    target: () => document.querySelector('.detail-tab-panel'),
    wait: 'next',
  },
  {
    title: '关闭详情',
    text: '请点击右上角 × 关闭武将详情页，然后继续查看其他页面。',
    target: () => document.querySelector('#modal-root .modal-close'),
    wait: { check: () => !(state.modal && state.modal.kind === 'general-detail') },
  },
  {
    id: 'team-config',
    title: '队伍配置',
    text: '点击“队伍配置”后，需要先给即将配置的队伍命名，随后可以随意的上阵武将、更换战法、设置兵种，队伍配置会被自动保存。',
    target: () => document.querySelector('.team-config-entry'),
    wait: { check: () => state.modal?.kind === 'team-config' },
  },
  {
    title: '战法库',
    text: '请点击「演」→「战法库」。战法库中：点击战法可以查看详情；点击顶栏的分类可以按分类查看战法。',
    target: () => document.getElementById('brand-seal-node'),
    wait: { check: () => state.route === 'skills' },
  },
  {
    title: 'AI 导入',
    text: '请点击「演」→「AI导入」。AI 对话需要先在本页右上角「设置」里配置 API Key 才能使用。',
    target: () => document.getElementById('brand-seal-node'),
    wait: { check: () => state.route === 'ai' },
  },
  {
    title: '设置页',
    text: '请点击「演」→「设置」。',
    target: () => document.getElementById('brand-seal-node'),
    wait: { check: () => state.route === 'settings' },
  },
  {
    title: '在线与本地更新',
    text: '设置页中：在线更新 = 从 GitHub 仓库下载最新文件，更新后需重启才能生效。注意，本地武将养成数据与已配置队伍数据不受影响。本地更新 = 选择本地 zip 文件进行更新。',
    target: () => document.querySelector('.settings-page'),
    wait: 'next',
  },
  {
    title: '教程完成',
    text: '教程到此结束。祝演武顺利！之后可以随时回到「设置」查看版本或更新。',
    target: () => document.querySelector('.settings-page'),
    wait: 'next',
    last: true,
  },
];

let tutorialWaitTimer = null;
let tutorialHighlightedNode = null;
let tutorialAdvanceTarget = null;
let tutorialAdvanceHandler = null;
let tutorialDrag = null;
const TUTORIAL_POSITIONS_KEY = 'arena_tutorial_bubble_positions';

function loadTutorialBubblePositions() {
  try {
    const parsed = JSON.parse(
      window.localStorage.getItem(TUTORIAL_POSITIONS_KEY) || '{}'
    );
    return {
      landscape: parsed?.landscape || {},
      portrait: parsed?.portrait || {},
    };
  } catch (_error) {
    return { landscape: {}, portrait: {} };
  }
}

let tutorialBubblePositions = loadTutorialBubblePositions();

function tutorialStepId() {
  const step = TUTORIAL_STEPS[state.tutorial.stepIndex];
  return step?.id || TUTORIAL_STEP_IDS[state.tutorial.stepIndex]
    || String(state.tutorial.stepIndex + 1);
}

function tutorialOrientation() {
  return isPortraitMode() ? 'portrait' : 'landscape';
}

function tutorialBubbleBounds(node) {
  const width = node?.getBoundingClientRect().width || (isPortraitMode() ? 200 : 240);
  const height = node?.getBoundingClientRect().height || (isPortraitMode() ? 150 : 168);
  return {
    minX: 10,
    minY: 10,
    maxX: Math.max(10, window.innerWidth - width - 10),
    maxY: Math.max(10, window.innerHeight - height - 10),
  };
}

function clampTutorialPosition(x, y, node) {
  const bounds = tutorialBubbleBounds(node);
  return {
    x: clamp(Number(x) || bounds.minX, bounds.minX, bounds.maxX),
    y: clamp(Number(y) || bounds.minY, bounds.minY, bounds.maxY),
  };
}

function tutorialSavedPosition() {
  const saved = tutorialBubblePositions[tutorialOrientation()]?.[tutorialStepId()];
  if (!saved || !Number.isFinite(saved.x) || !Number.isFinite(saved.y)) return null;
  return clampTutorialPosition(saved.x, saved.y);
}

function saveTutorialBubblePosition(x, y) {
  const point = clampTutorialPosition(x, y);
  tutorialBubblePositions[tutorialOrientation()][tutorialStepId()] = point;
  try {
    window.localStorage.setItem(
      TUTORIAL_POSITIONS_KEY,
      JSON.stringify(tutorialBubblePositions)
    );
  } catch (_error) { /* 本地存储不可用时仅保留内存态 */ }
}

function finishTutorialDrag(save = true) {
  if (!tutorialDrag) return;
  const drag = tutorialDrag;
  tutorialDrag = null;
  if (save) saveTutorialBubblePosition(drag.x, drag.y);
  drag.node.classList.remove('is-dragging');
  try { drag.node.releasePointerCapture(drag.pointerId); } catch (_error) { /* 忽略 */ }
  document.removeEventListener('pointermove', drag.move);
  document.removeEventListener('pointerup', drag.up);
  document.removeEventListener('pointercancel', drag.up);
}

function clearTutorialArtifacts() {
  if (tutorialWaitTimer) {
    window.clearInterval(tutorialWaitTimer);
    tutorialWaitTimer = null;
  }
  if (tutorialAdvanceTarget && tutorialAdvanceHandler) {
    tutorialAdvanceTarget.removeEventListener('click', tutorialAdvanceHandler);
  }
  tutorialAdvanceTarget = null;
  tutorialAdvanceHandler = null;
  finishTutorialDrag(true);
  if (tutorialHighlightedNode?.classList) {
    tutorialHighlightedNode.classList.remove('tutorial-highlight');
  }
  tutorialHighlightedNode = null;
  document.querySelectorAll('.tutorial-highlight').forEach((node) => {
    node.classList.remove('tutorial-highlight');
  });
  document.querySelectorAll('.tutorial-bubble.is-selected, .tutorial-bubble.is-dragging')
    .forEach((node) => node.classList.remove('is-selected', 'is-dragging'));
}

function tutorialStart() {
  clearTutorialArtifacts();
  state.modal = null;
  state.tutorial.active = true;
  state.tutorial.stepIndex = 0;
  renderModal();
  navigate('builder');
  renderTutorialStep();
}

function tutorialStop() {
  clearTutorialArtifacts();
  state.tutorial.active = false;
  state.tutorial.waiting = false;
  // v5.32：清「关闭战报」步闩锁，防止下次教程沿用旧标记（该步进入时
  // reportOpen 为 false 本也会清，这里兜底跳过/中断路径）。
  tutorialReportSeen = false;
  // 关闭教程期间打开的弹窗和菜单，但不重置任何已保存业务数据。
  state.modal = null;
  state.openTeamActions = null;
  state.openTroopMenu = null;
  state.openSkillMenu = null;
  state.openForceMenu = null;
  render();
  renderModal();
  if (TUTORIAL_ROOT) {
    TUTORIAL_ROOT.innerHTML = '';
    TUTORIAL_ROOT.hidden = true;
  }
}

function tutorialCloseTransientState() {
  const id = tutorialStepId();
  if (id === 'team-actions') {
    state.openTeamActions = null;
    render();
  } else if (id === 'team-config') {
    state.modal = null;
    renderModal();
  }
}

function tutorialGoTo(index) {
  if (index < 0 || index >= TUTORIAL_STEPS.length) {
    tutorialStop();
    return;
  }
  tutorialCloseTransientState();
  state.tutorial.stepIndex = index;
  // v5.32：进入任意步都重置战报闩锁，保证「关闭战报」步每次都重新等
  // 战报打开（覆盖上一步/跳步回到本步且战报仍开着的情形）。
  tutorialReportSeen = false;
  renderTutorialStep();
}

function renderTutorialStep() {
  if (!state.tutorial.active || !TUTORIAL_ROOT) return;
  clearTutorialArtifacts();
  const step = TUTORIAL_STEPS[state.tutorial.stepIndex];
  if (!step) {
    tutorialStop();
    return;
  }
  const target = typeof step.target === 'function' ? step.target() : document.querySelector(step.target);
  const waitMode = typeof step.wait === 'string' ? step.wait : 'check';
  const allowNext = waitMode === 'next' || Boolean(step.wait && step.wait.allowNext);
  const saved = tutorialSavedPosition();

  TUTORIAL_ROOT.hidden = false;
  TUTORIAL_ROOT.innerHTML = `
    <div class="tutorial-layer">
      <div class="tutorial-bubble ${!target && !saved ? 'is-floating' : ''}"
        style="${saved ? `left:${saved.x}px;top:${saved.y}px;` : tutorialBubbleStyle(target)}">
        <p class="tutorial-step-no">第 ${state.tutorial.stepIndex + 1} / ${TUTORIAL_STEPS.length} 步</p>
        <h3>${esc(step.title)}</h3>
        <p class="tutorial-text">${esc(step.text)}</p>
        <footer class="tutorial-actions">
          <button type="button" class="btn ghost" data-tutorial-action="skip">跳过教程</button>
          ${state.tutorial.stepIndex > 0
            ? '<button type="button" class="btn ghost" data-tutorial-action="prev">上一步</button>'
            : ''}
          ${allowNext
            ? `<button type="button" class="btn" data-tutorial-action="next">${step.last ? '完成' : '下一步'}</button>`
            : '<span class="tutorial-waiting">请在页面上完成操作……</span>'}
        </footer>
      </div>
    </div>`;

  const bubble = TUTORIAL_ROOT.querySelector('.tutorial-bubble');
  if (bubble) bindTutorialBubble(bubble);
  if (target && target.classList) {
    tutorialHighlightedNode = target;
    target.classList.add('tutorial-highlight');
    try { target.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (_error) { /* 忽略 */ }
  }

  if (waitMode === 'click-target' && target) {
    tutorialAdvanceTarget = target;
    tutorialAdvanceHandler = () => {
      target.removeEventListener('click', tutorialAdvanceHandler);
      tutorialAdvanceTarget = null;
      tutorialAdvanceHandler = null;
      window.setTimeout(() => tutorialGoTo(state.tutorial.stepIndex + 1), 350);
    };
    target.addEventListener('click', tutorialAdvanceHandler);
  } else if (waitMode === 'check' && step.wait && step.wait.check) {
    if (typeof step.wait.reset === 'function') step.wait.reset();
    tutorialWaitTimer = window.setInterval(() => {
      if (!state.tutorial.active) {
        tutorialStop();
        return;
      }
      if (step.wait.check()) {
        window.setTimeout(() => tutorialGoTo(state.tutorial.stepIndex + 1), 350);
      }
    }, 400);
  }
}

function tutorialBubbleStyle(target) {
  if (!target || !target.getBoundingClientRect) return '';
  const rect = target.getBoundingClientRect();
  const portrait = isPortraitMode();
  const halfWidth = portrait ? 100 : 120;
  const bubbleHeight = portrait ? 150 : 168;
  const below = window.innerHeight - rect.bottom > rect.top;
  const top = below
    ? Math.min(rect.bottom + 10, window.innerHeight - bubbleHeight - 18)
    : Math.max(rect.top - bubbleHeight - 24, 10);
  const left = Math.min(
    Math.max(rect.left + rect.width / 2 - halfWidth, 10),
    Math.max(window.innerWidth - halfWidth * 2 - 12, 10),
  );
  return `top:${Math.round(top)}px;left:${Math.round(left)}px;`;
}

function bindTutorialBubble(bubble) {
  bubble.addEventListener('pointerdown', (event) => {
    if (event.target.closest('button, a, input, select, textarea, [data-tutorial-action]')) return;
    event.preventDefault();
    clearTutorialArtifacts();
    const rect = bubble.getBoundingClientRect();
    bubble.classList.add('is-selected', 'is-dragging');
    try { bubble.setPointerCapture(event.pointerId); } catch (_error) { /* 忽略 */ }
    const drag = {
      node: bubble,
      pointerId: event.pointerId,
      offsetX: event.clientX - rect.left,
      offsetY: event.clientY - rect.top,
      x: rect.left,
      y: rect.top,
    };
    drag.move = (moveEvent) => {
      if (moveEvent.pointerId !== drag.pointerId) return;
      moveEvent.preventDefault();
      const point = clampTutorialPosition(
        moveEvent.clientX - drag.offsetX,
        moveEvent.clientY - drag.offsetY,
        bubble,
      );
      drag.x = point.x;
      drag.y = point.y;
      bubble.style.left = `${point.x}px`;
      bubble.style.top = `${point.y}px`;
    };
    drag.up = () => finishTutorialDrag(true);
    tutorialDrag = drag;
    document.addEventListener('pointermove', drag.move, { passive: false });
    document.addEventListener('pointerup', drag.up);
    document.addEventListener('pointercancel', drag.up);
  });
}

function initTutorialEvents() {
  if (!TUTORIAL_ROOT) return;
  TUTORIAL_ROOT.addEventListener('click', (event) => {
    const actionNode = event.target.closest('[data-tutorial-action]');
    if (!actionNode) return;
    const action = actionNode.dataset.tutorialAction;
    if (action === 'skip') {
      tutorialStop();
    } else if (action === 'prev') {
      tutorialGoTo(state.tutorial.stepIndex - 1);
    } else if (action === 'next') {
      tutorialGoTo(state.tutorial.stepIndex + 1);
    }
  });
  window.addEventListener('hashchange', () => {
    if (state.tutorial.active) window.setTimeout(renderTutorialStep, 60);
  });
  window.addEventListener('resize', () => {
    if (state.tutorial.active) renderTutorialStep();
  });
}

initEvents();
loadCatalog().then(afterFirstCatalog);
initDaemonReloadWatch();

