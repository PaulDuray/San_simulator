/*
 * 《三国演武场》水墨玄铁古风锻造电影级特效与状态机模块 (ForgeFX)
 * 纯原生 ES6 · 零外部依赖 · 三画布协同（16:9 像素锁定：FBM 炉火 + 降世圣光锥 + 物理粒子光效）
 * 依赖：window.ForgeArt、window.ForgeAudio（均做安全可选调用）
 * 暴露全局接口：window.ForgeFX
 */
(function (global) {
  'use strict';

  /* ==========================================================================
   * 1. 常量、配色、16:9 归一化场景坐标与偏好持久化
   * ========================================================================== */

  const PREF_KEY_MUTED = 'arena_forge_muted';
  const PREF_KEY_FAST = 'arena_forge_fast';

  const QUALITY_COLORS = {
    common: '#b9c0c8',
    refined: '#5aa7e6',
    superior: '#b07cf0',
    legendary: '#e8a13a',
  };

  const QUALITY_RANKS = {
    common: 0,
    refined: 1,
    superior: 2,
    legendary: 3,
  };

  const TYPE_LABELS = {
    weapon: '武器',
    armor: '防具',
    mount: '坐骑',
    treasure: '宝物',
  };

  const STAGE_STATE_CLASSES = [
    'is-idle',
    'is-holding',
    'is-heat-0',
    'is-heat-1',
    'is-heat-2',
    'is-heat-3',
    'is-quality-common',
    'is-quality-refined',
    'is-quality-superior',
    'is-quality-legendary',
    'is-animating',
    'is-igniting',
    'is-hammering',
    'is-charging-3',
    'is-hit-1',
    'is-hit-2',
    'is-hit-3',
    'is-reveal-ok',
    'is-reveal-upgrade',
    'is-reveal-legendary',
    'is-reveal-reroll',
    'is-reveal-fail',
  ];

  const HAMMER_SWING_CLASSES = ['hammer-swing-1', 'hammer-swing-2', 'hammer-swing-3'];
  const BILLET_STAGE_CLASSES = ['is-billet-0', 'is-billet-1', 'is-billet-2'];

  // 持有装备待机时的温和炭火强度（随 heatLevel 0..3 递增）
  const HEAT_FIRE_TARGETS = [0, 0.38, 0.52, 0.65];

  // 与 /forge_stage_bg.jpg (1280×720) 严格像素锁定的归一化坐标
  const SCENE_NORM = Object.freeze({
    archCx: 0.500,
    archCy: 0.5444,
    archRx: 0.0805,
    archRy: 0.1472,
    coalFloorY: 0.625,
    lightCy: 0.555,
    anvilCx: 0.500,
    anvilTopY: 0.728,
    anvilLeftX: 0.425,
    anvilRightX: 0.585,
    floorY: 0.900,
    silX: 0.500,
    silY: 0.640,
    strikeX: 0.500,
    strikeY: 0.712,
    beamDeckY: 0.730,
  });

  const FIRE_PALETTES = {
    normal: {
      base: [188, 34, 12],
      mid: [255, 134, 28],
      core: [255, 246, 206],
      spark: [255, 214, 118],
      glow: [255, 142, 42],
    },
    charge: {
      base: [132, 48, 214],
      mid: [236, 166, 86],
      core: [255, 248, 232],
      spark: [234, 194, 255],
      glow: [198, 132, 248],
    },
    legendary: {
      base: [218, 118, 18],
      mid: [255, 204, 68],
      core: [255, 253, 234],
      spark: [255, 238, 152],
      glow: [255, 202, 74],
    },
    fail: {
      base: [214, 24, 18],
      mid: [255, 68, 30],
      core: [255, 198, 138],
      spark: [255, 118, 72],
      glow: [242, 54, 34],
    },
  };

  // 降世天光聚光光束配色（品质驱动）
  const BEAM_PALETTES = {
    common: {
      main: [188, 198, 212],
      core: [242, 246, 252],
      intensity: 0.44,
      fanHalfFrac: 0.145,
    },
    refined: {
      main: [78, 168, 252],
      core: [212, 242, 255],
      intensity: 0.88,
      fanHalfFrac: 0.195,
    },
    superior: {
      main: [182, 108, 250],
      core: [244, 220, 255],
      intensity: 0.98,
      fanHalfFrac: 0.215,
    },
    legendary: {
      main: [242, 174, 58],
      core: [255, 244, 202],
      intensity: 1.08,
      fanHalfFrac: 0.232,
    },
  };

  // 离屏 FBM 火焰缓冲尺寸（44×36 轻量化，由 GPU 双线性放大保持自然柔和，大幅降低 CPU 开销）
  const FIRE_BUF_W = 44;
  const FIRE_BUF_H = 36;
  // 炉火与圣光画布最大物理像素宽（软体积光无需 Retina 像素，~8x 降填像素）
  const SOFT_CANVAS_MAX_W = 480;

  // 预计算确定性 64×64 值噪声查找表（零帧内分配）
  const NOISE_LUT = (function buildNoiseLut() {
    const lut = new Float32Array(64 * 64);
    let seed = 0x51a7b3c9;
    for (let i = 0; i < lut.length; i += 1) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      lut[i] = seed / 4294967296;
    }
    return lut;
  })();

  function valNoise2D(x, y) {
    const xi = Math.floor(x);
    const yi = Math.floor(y);
    const xf = x - xi;
    const yf = y - yi;
    const u = xf * xf * (3 - 2 * xf);
    const v = yf * yf * (3 - 2 * yf);
    const x0 = xi & 63;
    const x1 = (x0 + 1) & 63;
    const y0 = (yi & 63) << 6;
    const y1 = ((yi + 1) & 63) << 6;
    const n00 = NOISE_LUT[y0 + x0];
    const n10 = NOISE_LUT[y0 + x1];
    const n01 = NOISE_LUT[y1 + x0];
    const n11 = NOISE_LUT[y1 + x1];
    const nx0 = n00 + (n10 - n00) * u;
    const nx1 = n01 + (n11 - n01) * u;
    return nx0 + (nx1 - nx0) * v;
  }

  function readBoolPref(storageKey) {
    try {
      const raw = global.localStorage && global.localStorage.getItem(storageKey);
      return raw === '1' || raw === 'true';
    } catch (_) {
      return false;
    }
  }

  function writeBoolPref(storageKey, value) {
    try {
      if (global.localStorage) {
        global.localStorage.setItem(storageKey, value ? '1' : '0');
      }
    } catch (_) {
      // 忽略隐私模式或配额异常
    }
  }

  function getPrefs() {
    return {
      muted: readBoolPref(PREF_KEY_MUTED),
      fast: readBoolPref(PREF_KEY_FAST),
    };
  }

  function prefersReducedMotion() {
    try {
      return !!(global.matchMedia && global.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (_) {
      return false;
    }
  }

  function clamp(value, min, max) {
    return value < min ? min : (value > max ? max : value);
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function lerpRgb(c1, c2, t) {
    return [
      Math.round(lerp(c1[0], c2[0], t)),
      Math.round(lerp(c1[1], c2[1], t)),
      Math.round(lerp(c1[2], c2[2], t)),
    ];
  }

  function hexToRgb(hex) {
    const clean = String(hex || '').replace('#', '').trim();
    if (clean.length === 3) {
      const r = parseInt(clean[0] + clean[0], 16);
      const g = parseInt(clean[1] + clean[1], 16);
      const b = parseInt(clean[2] + clean[2], 16);
      if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) return [r, g, b];
    }
    if (clean.length === 6) {
      const r = parseInt(clean.slice(0, 2), 16);
      const g = parseInt(clean.slice(2, 4), 16);
      const b = parseInt(clean.slice(4, 6), 16);
      if (Number.isFinite(r) && Number.isFinite(g) && Number.isFinite(b)) return [r, g, b];
    }
    return [245, 198, 92];
  }

  function qualityRank(quality) {
    return Object.prototype.hasOwnProperty.call(QUALITY_RANKS, quality) ? QUALITY_RANKS[quality] : -1;
  }

  function qualityColorOf(quality, fallback) {
    if (fallback && typeof fallback === 'string') return fallback;
    return QUALITY_COLORS[quality] || '#d5b46b';
  }

  function typeLabelOf(type) {
    const k = String(type || '').toLowerCase();
    return TYPE_LABELS[k] || '装备';
  }

  function heatLevelOf(item, failChance) {
    if (!item) return 0;
    const fc = Number(failChance);
    if (!Number.isFinite(fc) || fc <= 0.04) return 1;
    if (fc <= 0.16) return 2;
    return 3;
  }

  function computeFailChance(forgeCount) {
    const count = Math.max(0, Number(forgeCount) || 0);
    if (!count) return 0;
    return Math.min(0.5, 0.01 * Math.pow(2, count - 1));
  }

  /* ==========================================================================
   * 2. ForgeArt & ForgeAudio 安全桥接层
   * ========================================================================== */

  function getArt() {
    return (global.ForgeArt && typeof global.ForgeArt === 'object') ? global.ForgeArt : {};
  }

  function artSvg(key) {
    const art = getArt();
    return typeof art[key] === 'string' ? art[key] : '';
  }

  function artIcon(key) {
    const art = getArt();
    if (art.ICONS && typeof art.ICONS[key] === 'string') {
      return art.ICONS[key];
    }
    if (key === 'fast') return '⚡';
    if (key === 'muteOff') return '🔇';
    return '🔊';
  }

  function getSilhouetteKey(type, name) {
    const art = getArt();
    if (typeof art.getSilhouetteKey === 'function') {
      try {
        return art.getSilhouetteKey(type, name);
      } catch (_) {
        // 降级兜底
      }
    }
    const t = String(type || '').toLowerCase();
    if (t === 'armor') return 'armor_plate';
    if (t === 'mount') return 'mount_horse';
    if (t === 'treasure') return 'treasure_talisman';
    return 'weapon_sword';
  }

  function getSilhouetteMarkup(type, name) {
    const art = getArt();
    if (typeof art.getSilhouetteMarkup === 'function') {
      try {
        return art.getSilhouetteMarkup(type, name) || '';
      } catch (_) {
        return '';
      }
    }
    return '';
  }

  function callAudio(methodName) {
    const audio = global.ForgeAudio;
    if (!audio || typeof audio[methodName] !== 'function') return undefined;
    try {
      const args = Array.prototype.slice.call(arguments, 1);
      return audio[methodName].apply(audio, args);
    } catch (_) {
      return undefined;
    }
  }

  function unlockAudio() {
    const res = callAudio('unlock');
    callAudio('syncMute', getPrefs().muted);
    return res !== undefined ? res : false;
  }

  /* ==========================================================================
   * 3. 舞台 DOM 构建（严格对齐 16:9 .forge-scene 与 /forge_stage_bg.jpg 契约）
   * ========================================================================== */

  function buildStageHTML() {
    return (
      '<div class="forge-scene">' +
        '<img class="forge-bg-img" src="/forge_stage_bg.jpg" alt="" draggable="false" aria-hidden="true">' +
        '<div class="forge-backdrop"></div>' +
        '<div class="forge-furnace">' +
          '<div class="furnace-glow"></div>' +
          '<canvas class="forge-fire-canvas" aria-hidden="true"></canvas>' +
        '</div>' +
        '<canvas class="forge-beam-canvas" aria-hidden="true"></canvas>' +
        '<div class="forge-beam"></div>' +
        '<div class="forge-magic-ring" aria-hidden="true"></div>' +
        '<div class="forge-shockwave"></div>' +
        '<div class="forge-anvil-wrap">' +
          '<div class="anvil-top-glow"></div>' +
          '<div class="forge-billet is-billet-0">' + artSvg('BILLET_SVG') + '</div>' +
          '<div class="forge-silhouette" data-forge-take>' +
            '<svg class="silhouette-svg" viewBox="0 0 120 120" preserveAspectRatio="xMidYMid meet" aria-hidden="true"></svg>' +
            '<div class="silhouette-sheen"></div>' +
            artSvg('RUNES_SVG') +
            artSvg('CRACKS_SVG') +
          '</div>' +
          '<div class="forge-impact-flash"></div>' +
        '</div>' +
        '<div class="forge-hammer-wrap">' + (artSvg('HAMMER_HTML') || artSvg('HAMMER_SVG')) + '</div>' +
        '<canvas class="forge-particles" aria-hidden="true"></canvas>' +
        '<div class="forge-stamp" aria-hidden="true"></div>' +
        '<div class="forge-callouts" aria-hidden="true"></div>' +
      '</div>' +
      '<div class="forge-controls">' +
        '<button type="button" class="forge-ctrl-btn" data-forge-ctrl="fast" title="疾速模式" aria-label="疾速模式" aria-pressed="false">' +
          artIcon('fast') +
        '</button>' +
        '<button type="button" class="forge-ctrl-btn" data-forge-ctrl="mute" title="音效开关" aria-label="音效开关" aria-pressed="false">' +
          artIcon('muteOn') +
        '</button>' +
      '</div>' +
      '<div class="forge-skip-hint">点击舞台跳过</div>'
    );
  }

  /* ==========================================================================
   * 4. 三画布电影级特效引擎（FBM 炉火 + 降世扇形光束 + 前景粒子与光效）
   * ========================================================================== */

  let activeStage = null;
  let activeSceneEl = null;
  let activeSnapshot = null;
  let activeOnTakeItem = null;

  // 三画布共用 .forge-scene 16:9 尺寸
  let sceneW = 0;
  let sceneH = 0;
  let sceneDpr = 1;

  // 1) 后景炉火 + 墙面环境火光画布
  let fireCanvas = null;
  let fireCtx = null;

  // 离屏 FBM 火焰像素缓冲 + 预烘焙环境火光 / 烟雾精灵缓存
  let fireBufCanvas = null;
  let fireBufCtx = null;
  let fireImgData = null;
  let fireBufAccum = 99;
  let fireGlowCache = null;
  let fireGlowCacheTint = '';
  let smokeSpriteLight = null;
  let smokeSpriteHeavy = null;

  // 2) 中景降世天光聚光束画布 + 稳态离屏整帧缓存
  let beamCanvas = null;
  let beamCtx = null;
  let beamCacheCanvas = null;
  let beamCacheKey = '';

  // 3) 前景全舞台粒子与光效画布
  let fxCanvas = null;
  let fxCtx = null;
  let fxHasDrawn = false;

  // 缓存光晕 DOM 引用
  let furnaceGlowEl = null;
  let anvilTopGlowEl = null;

  let resizeObserver = null;
  let windowResizeHandler = null;

  // 动画时钟与状态
  let rafId = 0;
  let lastFrameTs = 0;
  let lastIdleDrawTs = 0;
  let elapsedSec = 0;

  // 炉火控制参数
  let fireIntensity = 0;
  let targetFireIntensity = 0;
  let fireBurst = 0;
  let fireTint = 'normal';
  let firePaletteCur = {
    base: FIRE_PALETTES.normal.base.slice(),
    mid: FIRE_PALETTES.normal.mid.slice(),
    core: FIRE_PALETTES.normal.core.slice(),
    spark: FIRE_PALETTES.normal.spark.slice(),
    glow: FIRE_PALETTES.normal.glow.slice(),
  };
  let fireSparkAcc = 0;
  let fireChimneyAcc = 0;

  // 炉内上升火星与烟囱轻烟池
  const fireSparks = [];
  const fireSmoke = [];

  // 降世扇形聚光束状态
  let beamAlpha = 0;
  let beamTarget = 0;
  let beamQuality = 'common';
  let beamAnimPhase = 'off'; // 'off' | 'appearing' | 'steady' | 'fading'
  let beamAnimTime = 0;
  let beamPalCur = {
    main: BEAM_PALETTES.common.main.slice(),
    core: BEAM_PALETTES.common.core.slice(),
    intensity: BEAM_PALETTES.common.intensity,
    fanHalfFrac: BEAM_PALETTES.common.fanHalfFrac,
  };
  const beamMotes = [];

  // 前景舞台粒子与光效池
  const hammerArcs = [];
  const starFlares = [];
  const shockwaves = [];
  const sparks = [];
  const goldFoils = [];
  const smokePuffs = [];
  const fragments = [];
  const embers = [];
  const takeMotes = [];

  let ambientHeat = 0;
  let ambientEmberAcc = 0;
  let goldStreamLeft = 0;

  // 流程控制
  let runToken = 0;
  let isPlaying = false;
  let isTakingOut = false;
  let skipRequested = false;
  let activeSkipCallback = null;
  const activeTimers = new Set();
  const fadeTimers = new Set();

  // 事件解绑引用
  let stageClickHandler = null;
  let silClickHandler = null;
  let silKeyHandler = null;
  let silBoundEl = null;
  let ctrlClickHandlers = [];

  function clearTimerSet(set) {
    for (const id of set) {
      clearTimeout(id);
    }
    set.clear();
  }

  function schedule(fn, delayMs, token) {
    const id = setTimeout(() => {
      activeTimers.delete(id);
      if (token !== runToken) return;
      fn();
    }, delayMs);
    activeTimers.add(id);
    return id;
  }

  function scheduleFade(fn, delayMs, token) {
    const id = setTimeout(() => {
      fadeTimers.delete(id);
      if (token !== runToken) return;
      fn();
    }, delayMs);
    fadeTimers.add(id);
    return id;
  }

  function hasLiveParticles() {
    return (
      sparks.length > 0 ||
      hammerArcs.length > 0 ||
      starFlares.length > 0 ||
      shockwaves.length > 0 ||
      goldFoils.length > 0 ||
      smokePuffs.length > 0 ||
      fragments.length > 0 ||
      embers.length > 0 ||
      takeMotes.length > 0 ||
      fireSparks.length > 0 ||
      fireSmoke.length > 0 ||
      goldStreamLeft > 0
    );
  }

  function clearInlineGlows() {
    if (furnaceGlowEl) {
      furnaceGlowEl.style.opacity = '';
      furnaceGlowEl.style.filter = '';
    }
    if (anvilTopGlowEl) {
      anvilTopGlowEl.style.opacity = '';
      anvilTopGlowEl.style.filter = '';
    }
  }

  function clearAllParticles() {
    fireSparks.length = 0;
    fireSmoke.length = 0;
    hammerArcs.length = 0;
    starFlares.length = 0;
    shockwaves.length = 0;
    sparks.length = 0;
    goldFoils.length = 0;
    smokePuffs.length = 0;
    fragments.length = 0;
    embers.length = 0;
    takeMotes.length = 0;
    goldStreamLeft = 0;
    fireBurst = 0;
    fireBufAccum = 99;
    fxHasDrawn = false;
    if (fxCtx && sceneW > 0 && sceneH > 0) {
      fxCtx.clearRect(0, 0, sceneW, sceneH);
    }
    if (fireCtx && sceneW > 0 && sceneH > 0) {
      fireCtx.clearRect(0, 0, sceneW, sceneH);
    }
  }

  function ensureFireBuffer() {
    if (fireBufCanvas && fireBufCtx && fireImgData) return true;
    try {
      fireBufCanvas = global.document.createElement('canvas');
      fireBufCanvas.width = FIRE_BUF_W;
      fireBufCanvas.height = FIRE_BUF_H;
      fireBufCtx = fireBufCanvas.getContext('2d');
      if (!fireBufCtx) return false;
      fireImgData = fireBufCtx.createImageData(FIRE_BUF_W, FIRE_BUF_H);
      return true;
    } catch (_) {
      return false;
    }
  }

  function syncCanvasResolution(canvas, w, h, dpr, maxPhysW) {
    if (!canvas) return null;
    let pw = Math.max(1, Math.round(w * dpr));
    let ph = Math.max(1, Math.round(h * dpr));
    if (maxPhysW && pw > maxPhysW) {
      const ratio = maxPhysW / pw;
      pw = maxPhysW;
      ph = Math.max(1, Math.round(ph * ratio));
    }
    if (canvas.width !== pw || canvas.height !== ph) {
      canvas.width = pw;
      canvas.height = ph;
    }
    const ctx = canvas.getContext('2d');
    if (ctx) ctx.setTransform(pw / Math.max(1, w), 0, 0, ph / Math.max(1, h), 0, 0);
    return ctx;
  }

  function resizeCanvases() {
    if (!activeStage) return;
    const rawDpr = clamp(global.devicePixelRatio || 1, 1, 2);
    const fxDpr = Math.min(rawDpr, 1.25);

    let rect = activeSceneEl ? activeSceneEl.getBoundingClientRect() : null;
    if (!rect || rect.width < 2 || rect.height < 2) {
      rect = activeStage.getBoundingClientRect();
    }
    const w = Math.max(1, Math.round((rect && rect.width) || 640));
    const h = Math.max(1, Math.round((rect && rect.height) || 360));

    if (w !== sceneW || h !== sceneH || rawDpr !== sceneDpr) {
      sceneW = w;
      sceneH = h;
      sceneDpr = rawDpr;
      fireCtx = syncCanvasResolution(fireCanvas, w, h, 1, SOFT_CANVAS_MAX_W);
      beamCtx = syncCanvasResolution(beamCanvas, w, h, 1, SOFT_CANVAS_MAX_W);
      fxCtx = syncCanvasResolution(fxCanvas, w, h, fxDpr, 0);
      beamCacheKey = '';
      fireBufAccum = 99;

      // 减少动态偏好下，尺寸变化后补绘一帧静态光火
      if (prefersReducedMotion() && !rafId) {
        renderStaticReducedFrame();
      }
    }
  }

  /* 严格基于 .forge-scene (16:9) 归一化坐标，全分辨率 100% 像素锁定 */
  function getStageGeometry() {
    const w = sceneW || 640;
    const h = sceneH || 360;
    const scale = clamp(h / 320, 0.52, 1.45);
    const archCx = SCENE_NORM.archCx * w;
    const archCy = SCENE_NORM.archCy * h;
    const archRx = SCENE_NORM.archRx * w;
    const archRy = SCENE_NORM.archRy * h;
    const coalFloorY = SCENE_NORM.coalFloorY * h;

    return {
      w,
      h,
      scale,
      // 铁砧与落点坐标
      cx: SCENE_NORM.anvilCx * w,
      anvilTopY: SCENE_NORM.anvilTopY * h,
      anvilLeftX: SCENE_NORM.anvilLeftX * w,
      anvilRightX: SCENE_NORM.anvilRightX * w,
      floorY: SCENE_NORM.floorY * h,
      strikeX: SCENE_NORM.strikeX * w,
      strikeY: SCENE_NORM.strikeY * h,
      beamDeckY: SCENE_NORM.beamDeckY * h,
      // 悬浮器物中心坐标
      silX: SCENE_NORM.silX * w,
      silY: SCENE_NORM.silY * h,
      silW: 0.16 * w,
      silH: 0.24 * h,
      // 炉膛拱口坐标
      furnaceCx: archCx,
      furnaceCy: archCy,
      furnaceY: SCENE_NORM.lightCy * h,
      furnaceW: archRx * 2,
      archRx,
      archRy,
      coalFloorY,
    };
  }

  /* ---------- A. 炉膛 FBM 流体火焰 + 环境火光反照驱动器 ---------- */

  function setFireState(intensity, tint, immediate) {
    const wasOff = fireIntensity < 0.02;
    targetFireIntensity = clamp(Number(intensity) || 0, 0, 1.6);
    if (tint && FIRE_PALETTES[tint]) {
      if (tint !== fireTint) fireBufAccum = 99;
      fireTint = tint;
    }
    if (wasOff && targetFireIntensity >= 0.02) {
      fireBufAccum = 99;
    }
    if (immediate) {
      fireIntensity = targetFireIntensity;
      const pal = FIRE_PALETTES[fireTint] || FIRE_PALETTES.normal;
      firePaletteCur.base = pal.base.slice();
      firePaletteCur.mid = pal.mid.slice();
      firePaletteCur.core = pal.core.slice();
      firePaletteCur.spark = pal.spark.slice();
      firePaletteCur.glow = pal.glow.slice();
      if (fireIntensity <= 0.015 && fireSmoke.length === 0) {
        if (fireCtx && sceneW > 0 && sceneH > 0) {
          fireCtx.clearRect(0, 0, sceneW, sceneH);
        }
        clearInlineGlows();
      }
    }
    if (targetFireIntensity >= 0.01 || fireIntensity >= 0.01) {
      ensureLoop();
    }
  }

  function pulseFire(amount, tint) {
    fireBurst = Math.min(0.65, fireBurst + (Number(amount) || 0.2));
    if (tint && FIRE_PALETTES[tint]) {
      fireTint = tint;
    }
    ensureLoop();
  }

  function spawnFurnaceSmoke(count, isHeavy) {
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const span = geo.archRx * (isHeavy ? 1.55 : 1.05);
    const baseY = isHeavy ? (geo.coalFloorY - geo.archRy * 0.25) : (geo.furnaceCy - geo.archRy * 0.78);
    for (let i = 0; i < count; i += 1) {
      if (fireSmoke.length >= 42) fireSmoke.shift();
      fireSmoke.push({
        x: geo.furnaceCx + (Math.random() - 0.5) * span,
        y: baseY - Math.random() * geo.archRy * (isHeavy ? 0.55 : 0.22),
        vx: (Math.random() - 0.5) * (isHeavy ? 28 : 12) * geo.scale,
        vy: -(isHeavy ? (32 + Math.random() * 58) : (18 + Math.random() * 26)) * geo.scale,
        r: (isHeavy ? (11 + Math.random() * 14) : (7 + Math.random() * 10)) * geo.scale,
        grow: (isHeavy ? (22 + Math.random() * 24) : (14 + Math.random() * 16)) * geo.scale,
        life: 0,
        maxLife: (isHeavy ? 1.05 : 1.15) + Math.random() * 0.75,
        alpha: isHeavy ? 0.56 : 0.14,
        phase: Math.random() * Math.PI * 2,
        heavy: !!isHeavy,
      });
    }
    ensureLoop();
  }

  // 3 组有机火舌锚点参数（轻量 3 舌 + 2 倍频 FBM，既保真实跳动火舌又省 70% CPU）
  const FLAME_PLUMES = [
    { u: 0.27, w: 0.21, h: 0.76, f1: 5.8, f2: 12.1, ph: 0.9 },
    { u: 0.50, w: 0.25, h: 0.98, f1: 4.9, f2: 10.6, ph: 3.1 },
    { u: 0.73, w: 0.21, h: 0.74, f1: 6.3, f2: 13.4, ph: 4.7 },
  ];

  function ensureSmokeSprites() {
    if (smokeSpriteLight && smokeSpriteHeavy) return true;
    try {
      const makeSprite = (heavy) => {
        const c = global.document.createElement('canvas');
        c.width = 32;
        c.height = 32;
        const gctx = c.getContext('2d');
        if (!gctx) return null;
        const g = gctx.createRadialGradient(16, 16, 0, 16, 16, 16);
        if (heavy) {
          g.addColorStop(0, 'rgba(42, 34, 32, 1)');
          g.addColorStop(0.55, 'rgba(24, 20, 19, 0.65)');
          g.addColorStop(1, 'rgba(16, 13, 12, 0)');
        } else {
          g.addColorStop(0, 'rgba(74, 58, 48, 1)');
          g.addColorStop(0.55, 'rgba(46, 38, 34, 0.55)');
          g.addColorStop(1, 'rgba(28, 22, 20, 0)');
        }
        gctx.fillStyle = g;
        gctx.fillRect(0, 0, 32, 32);
        return c;
      };
      smokeSpriteLight = makeSprite(false);
      smokeSpriteHeavy = makeSprite(true);
      return !!(smokeSpriteLight && smokeSpriteHeavy);
    } catch (_) {
      return false;
    }
  }

  function ensureFireGlowCache(tintKey) {
    if (fireGlowCache && fireGlowCacheTint === tintKey) return fireGlowCache;
    try {
      if (!fireGlowCache) {
        fireGlowCache = global.document.createElement('canvas');
        fireGlowCache.width = 240;
        fireGlowCache.height = 135;
      }
      const gctx = fireGlowCache.getContext('2d');
      if (!gctx) return null;
      const w = fireGlowCache.width;
      const h = fireGlowCache.height;
      const pal = FIRE_PALETTES[tintKey] || FIRE_PALETTES.normal;
      const [br, bg, bb] = pal.base;
      const [mr, mg, mb] = pal.mid;
      const [cr, cg, cb] = pal.core;
      const [gr, gg, gb] = pal.glow;

      gctx.clearRect(0, 0, w, h);
      gctx.globalCompositeOperation = 'screen';

      const lx = SCENE_NORM.archCx * w;
      const ly = SCENE_NORM.lightCy * h;

      // 主炉口石拱漫反射
      gctx.save();
      gctx.translate(lx, ly);
      gctx.scale(1.0, 0.84);
      const mainR = 0.28 * w;
      const mainGrad = gctx.createRadialGradient(0, 0, mainR * 0.06, 0, 0, mainR);
      mainGrad.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, 0.16)`);
      mainGrad.addColorStop(0.30, `rgba(${mr}, ${mg}, ${mb}, 0.21)`);
      mainGrad.addColorStop(0.64, `rgba(${gr}, ${gg}, ${gb}, 0.095)`);
      mainGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      gctx.fillStyle = mainGrad;
      gctx.beginPath();
      gctx.arc(0, 0, mainR, 0, Math.PI * 2);
      gctx.fill();
      gctx.restore();

      // 炉穹暖橙上照 + 铁砧台面反光
      gctx.save();
      gctx.translate(SCENE_NORM.anvilCx * w, SCENE_NORM.anvilTopY * h);
      gctx.scale(1.0, 0.36);
      const anvilR = 0.14 * w;
      const anvilGrad = gctx.createRadialGradient(0, 0, 1, 0, 0, anvilR);
      anvilGrad.addColorStop(0, `rgba(${mr}, ${mg}, ${mb}, 0.18)`);
      anvilGrad.addColorStop(0.6, `rgba(${gr}, ${gg}, ${gb}, 0.08)`);
      anvilGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      gctx.fillStyle = anvilGrad;
      gctx.beginPath();
      gctx.arc(0, 0, anvilR, 0, Math.PI * 2);
      gctx.fill();
      gctx.restore();

      // 左右石墙柔和火光余韵
      const sideSpecs = [0.24, 0.78];
      for (let i = 0; i < sideSpecs.length; i += 1) {
        gctx.save();
        gctx.translate(sideSpecs[i] * w, 0.53 * h);
        gctx.scale(0.82, 1.12);
        const sR = 0.165 * w;
        const sg = gctx.createRadialGradient(0, 0, 2, 0, 0, sR);
        sg.addColorStop(0, `rgba(${gr}, ${gg}, ${gb}, 0.08)`);
        sg.addColorStop(0.6, `rgba(${br}, ${bg}, ${bb}, 0.032)`);
        sg.addColorStop(1, 'rgba(0, 0, 0, 0)');
        gctx.fillStyle = sg;
        gctx.beginPath();
        gctx.arc(0, 0, sR, 0, Math.PI * 2);
        gctx.fill();
        gctx.restore();
      }

      fireGlowCacheTint = tintKey;
      return fireGlowCache;
    } catch (_) {
      return null;
    }
  }

  function updateFbmFireBuffer(eff, flicker, reduced) {
    if (!ensureFireBuffer()) return false;
    const data = fireImgData.data;
    const palBase = firePaletteCur.base;
    const palMid = firePaletteCur.mid;
    const palCore = firePaletteCur.core;

    const effNorm = clamp(eff, 0, 1.45);
    const litFade = clamp((eff - 0.015) / 0.12, 0, 1);
    const heightScale = clamp(0.46 + effNorm * 0.52, 0.38, 1.12) * (0.93 + 0.07 * flicker);
    const t = reduced ? 1.35 : elapsedSec;
    const advSpeed = 2.35 + effNorm * 2.1;
    const tAdv = t * advSpeed;
    const tSlow = t * 0.42;

    const pU = [0, 0, 0];
    const pSway = [0, 0, 0];
    const pH = [0, 0, 0];
    const pInvW = [0, 0, 0];
    for (let k = 0; k < 3; k += 1) {
      const pl = FLAME_PLUMES[k];
      pU[k] = pl.u;
      pSway[k] = reduced
        ? 0
        : (Math.sin(t * pl.f1 + pl.ph) * 0.055 + Math.sin(t * pl.f2 + pl.ph * 1.7) * 0.024);
      const hPulse = reduced ? 1.0 : (0.92 + 0.08 * Math.sin(t * (pl.f1 * 0.85) + pl.ph * 1.3));
      pH[k] = Math.max(0.24, pl.h * heightScale * hPulse);
      pInvW[k] = 1 / (pl.w * (0.86 + 0.16 * clamp(effNorm, 0, 1.15)));
    }

    const invWm1 = 1 / (FIRE_BUF_W - 1);
    const invHm1 = 1 / (FIRE_BUF_H - 1);

    let ptr = 0;
    for (let py = 0; py < FIRE_BUF_H; py += 1) {
      const yUp = 1 - py * invHm1;
      const yUp2 = yUp * yUp;
      const warpAmp = 0.10 + 0.22 * yUp;
      const inCoalZone = yUp < 0.24;
      const coalDepth = inCoalZone ? (1 - yUp * 4.16) : 0;
      const coalDepth2 = coalDepth * coalDepth;

      for (let px = 0; px < FIRE_BUF_W; px += 1) {
        const u = px * invWm1;

        const nWarp = valNoise2D(u * 3.6 + 4.3, yUp * 2.8 - tAdv * 0.6);
        const uWarped = u + (nWarp - 0.5) * warpAmp;

        let env = 0;
        for (let k = 0; k < 3; k += 1) {
          const vert = 1 - yUp / pH[k];
          if (vert <= 0) continue;
          const dx = (uWarped - (pU[k] + pSway[k] * yUp2)) * pInvW[k];
          const dx2 = dx * dx;
          if (dx2 > 3.0) continue;
          const x = dx2 * 1.32;
          const horiz = 1 / (1 + x + 0.5 * x * x);
          const vCurve = vert * (0.52 + 0.48 * vert);
          const c = horiz * vCurve;
          if (c > env) env = c;
        }

        // 2 倍频快速 FBM 湍流
        const fbm =
          0.64 * valNoise2D(uWarped * 5.0, yUp * 4.2 - tAdv) +
          0.36 * valNoise2D(uWarped * 10.6 + 13.7, yUp * 9.0 - tAdv * 1.52);

        let heat = env * (0.74 + 0.42 * effNorm) + (fbm - 0.44) * (0.38 + 0.58 * env) * (0.56 + 0.44 * yUp);

        if (inCoalZone) {
          const du = (u - 0.5) * 2;
          const span = Math.max(0, 1 - du * du * du * du);
          const fiss = valNoise2D(u * 15.0 + 2.1, yUp * 15.0 - tSlow * 0.24);
          const crackGlow = fiss > 0.36 ? (0.35 + (fiss - 0.36) * 1.5) : (fiss * 0.55);
          const coalHeat = span * coalDepth2 * crackGlow * (0.66 + 0.45 * effNorm);
          if (coalHeat > heat) heat = coalHeat;
        }

        const edgeFade = u < 0.06 ? (u * 16.6) : (u > 0.94 ? ((1 - u) * 16.6) : 1);
        const temp = (heat - 0.13) * edgeFade;

        if (temp <= 0.002) {
          data[ptr] = 0;
          data[ptr + 1] = 0;
          data[ptr + 2] = 0;
          data[ptr + 3] = 0;
        } else {
          const norm = temp > 1.12 ? 1.12 : temp;
          let r;
          let g;
          let b;
          let a;
          if (norm < 0.28) {
            const s = norm / 0.28;
            r = palBase[0] * (0.48 + 0.52 * s);
            g = palBase[1] * (0.32 + 0.68 * s);
            b = palBase[2] * (0.30 + 0.70 * s);
            a = s * 0.84;
          } else if (norm < 0.60) {
            const s = (norm - 0.28) / 0.32;
            r = palBase[0] + (palMid[0] - palBase[0]) * s;
            g = palBase[1] + (palMid[1] - palBase[1]) * s;
            b = palBase[2] + (palMid[2] - palBase[2]) * s;
            a = 0.84 + 0.12 * s;
          } else if (norm < 0.88) {
            const s = (norm - 0.60) / 0.28;
            r = palMid[0] + (palCore[0] - palMid[0]) * s;
            g = palMid[1] + (palCore[1] - palMid[1]) * s;
            b = palMid[2] + (palCore[2] - palMid[2]) * s;
            a = 0.96 + 0.04 * s;
          } else {
            const s = (norm - 0.88) / 0.24;
            r = palCore[0] + (255 - palCore[0]) * s;
            g = palCore[1] + (255 - palCore[1]) * s;
            b = palCore[2] + (246 - palCore[2]) * s;
            a = 1.0;
          }
          data[ptr] = r > 255 ? 255 : (r | 0);
          data[ptr + 1] = g > 255 ? 255 : (g | 0);
          data[ptr + 2] = b > 255 ? 255 : (b | 0);
          data[ptr + 3] = Math.round(clamp(a * litFade, 0, 1) * 255);
        }
        ptr += 4;
      }
    }

    fireBufCtx.putImageData(fireImgData, 0, 0);
    return true;
  }

  function traceFireboxArchPath(ctx, geo) {
    const cx = geo.furnaceCx;
    const cy = geo.furnaceCy;
    const rx = geo.archRx;
    const ry = geo.archRy;
    const floorY = geo.coalFloorY;
    ctx.beginPath();
    ctx.moveTo(cx - rx, floorY);
    ctx.lineTo(cx - rx, cy);
    ctx.ellipse(cx, cy, rx, ry, 0, Math.PI, 0, false);
    ctx.lineTo(cx + rx, floorY);
    ctx.closePath();
  }

  function stepAndDrawFire(dt, reduced) {
    if (!fireCtx || sceneW <= 0 || sceneH <= 0) return;

    // 平滑插值炉火强度与配色
    const rate = targetFireIntensity > fireIntensity ? 7.2 : 3.6;
    const k = 1 - Math.exp(-rate * dt);
    fireIntensity = lerp(fireIntensity, targetFireIntensity, k);
    if (Math.abs(fireIntensity - targetFireIntensity) < 0.004) {
      fireIntensity = targetFireIntensity;
    }
    fireBurst *= Math.exp(-5.4 * dt);
    if (fireBurst < 0.004) fireBurst = 0;

    const palTarget = FIRE_PALETTES[fireTint] || FIRE_PALETTES.normal;
    const ck = 1 - Math.exp(-6.2 * dt);
    firePaletteCur.base = lerpRgb(firePaletteCur.base, palTarget.base, ck);
    firePaletteCur.mid = lerpRgb(firePaletteCur.mid, palTarget.mid, ck);
    firePaletteCur.core = lerpRgb(firePaletteCur.core, palTarget.core, ck);
    firePaletteCur.spark = lerpRgb(firePaletteCur.spark, palTarget.spark, ck);
    firePaletteCur.glow = lerpRgb(firePaletteCur.glow, palTarget.glow, ck);

    const eff = clamp(fireIntensity + fireBurst, 0, 1.55);

    fireCtx.clearRect(0, 0, sceneW, sceneH);

    // 彻底熄火待机：保持画布完全透明
    if (eff <= 0.015 && fireSparks.length === 0 && fireSmoke.length === 0) {
      clearInlineGlows();
      return;
    }

    const geo = getStageGeometry();
    const w = geo.w;
    const h = geo.h;
    const t = elapsedSec;

    const flicker = reduced
      ? 1.0
      : (0.90 + 0.06 * Math.sin(t * 7.8) + 0.035 * Math.sin(t * 17.3 + 1.4));

    const litFade = clamp((eff - 0.015) / 0.12, 0, 1);

    // 1. 单次预烘焙环境火光反照贴图（零帧内渐变分配）
    if (eff > 0.015) {
      const glowImg = ensureFireGlowCache(fireTint);
      if (glowImg) {
        fireCtx.save();
        fireCtx.globalCompositeOperation = 'screen';
        fireCtx.globalAlpha = clamp(eff * flicker * litFade, 0, 1.15);
        fireCtx.drawImage(glowImg, 0, 0, w, h);
        fireCtx.restore();
      }
    }

    // 2. 轻量化炉内上升火星与拱顶烟囱轻烟（严格封顶，高锻造次数零累积卡顿）
    if (eff > 0.025 && !reduced) {
      const sparkRate = 2.5 + Math.min(eff, 1.1) * 7.5;
      fireSparkAcc += dt * sparkRate;
      if (fireSparkAcc >= 1) {
        fireSparkAcc -= Math.floor(fireSparkAcc);
        if (fireSparks.length < 10) {
          fireSparks.push({
            x: geo.furnaceCx + (Math.random() - 0.5) * geo.archRx * 1.38,
            y: geo.coalFloorY - Math.random() * geo.archRy * 0.22,
            vx: (Math.random() - 0.5) * 18 * geo.scale,
            vy: -(geo.archRy * (0.76 + Math.random() * 0.85) * (0.58 + Math.min(eff, 1.1) * 0.42)),
            size: (0.9 + Math.random() * 1.15) * clamp(geo.scale, 0.7, 1.12),
            life: 0,
            maxLife: 0.34 + Math.random() * 0.42,
            seed: Math.random() * Math.PI * 2,
          });
        }
      }

      if (eff > 0.26) {
        const smokeRate = 0.8 + Math.min(eff, 1.1) * 1.2;
        fireChimneyAcc += dt * smokeRate;
        if (fireChimneyAcc >= 1) {
          fireChimneyAcc -= Math.floor(fireChimneyAcc);
          if (fireSmoke.length < 6) {
            spawnFurnaceSmoke(1, false);
          }
        }
      }
    }

    // 3. 严格裁剪于石砌炉口拱门内的降频 FBM 火焰 + 火星
    if (eff > 0.015 || fireSparks.length > 0) {
      fireCtx.save();
      traceFireboxArchPath(fireCtx, geo);
      fireCtx.clip();

      const archLeft = geo.furnaceCx - geo.archRx;
      const archTop = geo.furnaceCy - geo.archRy;
      const archW = geo.archRx * 2;
      const archH = geo.coalFloorY - archTop;

      if (eff > 0.015) {
        // 降频更新离屏 FBM 像素缓冲（锻打 ~21fps，静置持物 ~16fps）
        const fireInterval = isPlaying ? 0.046 : 0.062;
        fireBufAccum += dt;
        if (reduced || !fireBufCanvas || fireBufAccum >= fireInterval) {
          fireBufAccum = 0;
          updateFbmFireBuffer(eff, flicker, reduced);
        }
        if (fireBufCanvas) {
          fireCtx.imageSmoothingEnabled = true;
          fireCtx.drawImage(fireBufCanvas, archLeft - 1, archTop - 1, archW + 2, archH + 2);
        }
      }

      if (fireSparks.length > 0) {
        const [sr, sg, sb] = firePaletteCur.spark;
        fireCtx.save();
        fireCtx.globalCompositeOperation = 'lighter';
        fireCtx.lineCap = 'round';
        for (let i = fireSparks.length - 1; i >= 0; i -= 1) {
          const s = fireSparks[i];
          s.life += dt;
          if (s.life >= s.maxLife) {
            fireSparks.splice(i, 1);
            continue;
          }
          const p = s.life / s.maxLife;
          const px = s.x;
          const py = s.y;
          s.x += (s.vx + Math.sin(s.life * 8.0 + s.seed) * 14 * geo.scale) * dt;
          s.y += s.vy * dt;
          const alpha = Math.sin(p * Math.PI) * 0.92;
          fireCtx.strokeStyle = `rgba(${sr}, ${sg}, ${sb}, ${alpha.toFixed(2)})`;
          fireCtx.lineWidth = s.size * (1 - p * 0.35);
          fireCtx.beginPath();
          fireCtx.moveTo(px, py);
          fireCtx.lineTo(s.x, s.y);
          fireCtx.stroke();
        }
        fireCtx.restore();
      }

      fireCtx.restore();
    }

    // 4. 拱顶烟囱轻烟 / 损毁浓烟（预烘焙精灵贴图，零渐变分配）
    if (fireSmoke.length > 0 && ensureSmokeSprites()) {
      fireCtx.save();
      for (let i = fireSmoke.length - 1; i >= 0; i -= 1) {
        const m = fireSmoke[i];
        m.life += dt;
        if (m.life >= m.maxLife) {
          fireSmoke.splice(i, 1);
          continue;
        }
        const p = m.life / m.maxLife;
        m.x += (m.vx + Math.sin(m.life * 2.6 + m.phase) * 8 * geo.scale) * dt;
        m.y += m.vy * dt;
        m.vx *= Math.pow(0.96, dt * 60);
        const r = m.r + m.grow * p;
        const alpha = m.alpha * (1 - p) * Math.min(1, p * 4.5);
        if (alpha <= 0.01) continue;
        fireCtx.globalAlpha = clamp(alpha, 0, 1);
        fireCtx.drawImage(m.heavy ? smokeSpriteHeavy : smokeSpriteLight, m.x - r, m.y - r, r * 2, r * 2);
      }
      fireCtx.restore();
    }
  }

  /* ---------- B. 降世天光扇形聚光束引擎（canvas.forge-beam-canvas） ---------- */

  function seedBeamMotes() {
    beamMotes.length = 0;
    const count = 12;
    for (let i = 0; i < count; i += 1) {
      beamMotes.push({
        u: (Math.random() - 0.5) * 1.66,
        ny: Math.random(),
        vy: -(0.032 + Math.random() * 0.055),
        vu: (Math.random() - 0.5) * 0.045,
        size: 1.0 + Math.random() * 1.5,
        phase: Math.random() * Math.PI * 2,
        twinkle: 1.4 + Math.random() * 2.2,
      });
    }
  }

  function snapBeamPalette(quality) {
    const q = BEAM_PALETTES[quality] ? quality : 'common';
    const pal = BEAM_PALETTES[q];
    beamQuality = q;
    beamPalCur.main = pal.main.slice();
    beamPalCur.core = pal.core.slice();
    beamPalCur.intensity = pal.intensity;
    beamPalCur.fanHalfFrac = pal.fanHalfFrac;
  }

  function triggerBeamAppear(quality, immediate) {
    const q = BEAM_PALETTES[quality] ? quality : 'common';
    snapBeamPalette(q);
    beamTarget = 1;
    beamAlpha = 1;
    if (beamMotes.length === 0) seedBeamMotes();

    if (immediate || prefersReducedMotion()) {
      beamAnimPhase = 'steady';
      beamAnimTime = 0.6;
    } else {
      beamAnimPhase = 'appearing';
      beamAnimTime = 0;
    }
    ensureLoop();
  }

  function updateBeamQualitySteady(quality) {
    const q = BEAM_PALETTES[quality] ? quality : 'common';
    beamQuality = q;
    beamTarget = 1;
    if (beamMotes.length === 0) seedBeamMotes();
    if (beamAnimPhase === 'off' || beamAnimPhase === 'fading') {
      beamAnimPhase = prefersReducedMotion() ? 'steady' : 'appearing';
      beamAnimTime = prefersReducedMotion() ? 0.6 : 0;
      beamAlpha = Math.max(beamAlpha, 0.25);
    }
    ensureLoop();
  }

  function fadeOutBeam(immediate) {
    beamTarget = 0;
    if (immediate) {
      beamAlpha = 0;
      beamAnimPhase = 'off';
      beamAnimTime = 0;
      beamMotes.length = 0;
      if (beamCtx && sceneW > 0 && sceneH > 0) {
        beamCtx.clearRect(0, 0, sceneW, sceneH);
      }
      return;
    }
    if (beamAlpha > 0.008) {
      beamAnimPhase = 'fading';
      ensureLoop();
    } else {
      beamAlpha = 0;
      beamAnimPhase = 'off';
      if (beamCtx && sceneW > 0 && sceneH > 0) {
        beamCtx.clearRect(0, 0, sceneW, sceneH);
      }
    }
  }

  function traceConePolygon(ctx, cx, topY, bottomY, topHalf, bottomHalf, poolRy) {
    ctx.beginPath();
    ctx.moveTo(cx - topHalf, topY);
    ctx.lineTo(cx + topHalf, topY);
    ctx.lineTo(cx + bottomHalf, bottomY);
    ctx.ellipse(cx, bottomY, bottomHalf, Math.max(2, poolRy), 0, 0, Math.PI, false);
    ctx.lineTo(cx - topHalf, topY);
    ctx.closePath();
  }

  function renderBeamConeToCtx(ctx, w, h, topHalf, bottomHalf, curBottomY, poolProgress, fanOpenRatio, power, mainRgb, coreRgb, rayCount) {
    const cx = SCENE_NORM.anvilCx * w;
    const topY = -12;
    const anvilDeckY = SCENE_NORM.beamDeckY * h;
    const [mr, mg, mb] = mainRgb;
    const [cr, cg, cb] = coreRgb;
    const poolRy = bottomHalf * 0.19;

    // 1. 锥外轻柔压光遮罩（使扇形光锥立体浮现）
    const dimAlpha = clamp(0.24 * power * (0.35 + 0.65 * fanOpenRatio), 0, 0.30);
    if (dimAlpha > 0.01) {
      ctx.save();
      ctx.fillStyle = `rgba(6, 5, 9, ${dimAlpha.toFixed(3)})`;
      ctx.fillRect(0, 0, w, h);

      ctx.globalCompositeOperation = 'destination-out';
      const cutHalf = bottomHalf * 1.24;
      const cutGrad = ctx.createLinearGradient(cx - cutHalf, 0, cx + cutHalf, 0);
      cutGrad.addColorStop(0, 'rgba(0, 0, 0, 0)');
      cutGrad.addColorStop(0.22, 'rgba(0, 0, 0, 0.92)');
      cutGrad.addColorStop(0.50, 'rgba(0, 0, 0, 1)');
      cutGrad.addColorStop(0.78, 'rgba(0, 0, 0, 0.92)');
      cutGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      ctx.fillStyle = cutGrad;
      traceConePolygon(ctx, cx, topY, curBottomY, topHalf * 1.38, cutHalf, poolRy * 1.35);
      ctx.fill();
      ctx.restore();
    }

    // 2. 扇形主光锥体积光（双层合成，底缘柔和归零）
    ctx.save();
    ctx.globalCompositeOperation = 'screen';

    const mainGrad = ctx.createLinearGradient(cx, topY, cx, curBottomY + poolRy * 1.05);
    mainGrad.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${clamp(0.56 * power, 0, 0.78).toFixed(3)})`);
    mainGrad.addColorStop(0.24, `rgba(${mr}, ${mg}, ${mb}, ${clamp(0.36 * power, 0, 0.56).toFixed(3)})`);
    mainGrad.addColorStop(0.68, `rgba(${mr}, ${mg}, ${mb}, ${clamp(0.18 * power, 0, 0.32).toFixed(3)})`);
    mainGrad.addColorStop(0.88, `rgba(${mr}, ${mg}, ${mb}, ${clamp(0.05 * power, 0, 0.10).toFixed(3)})`);
    mainGrad.addColorStop(1, `rgba(${mr}, ${mg}, ${mb}, 0)`);
    ctx.fillStyle = mainGrad;
    traceConePolygon(ctx, cx, topY, curBottomY, topHalf * 1.06, bottomHalf * 1.04, poolRy * 1.05);
    ctx.fill();

    const coreGrad = ctx.createLinearGradient(cx, topY, cx, curBottomY + poolRy * 0.45);
    coreGrad.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${clamp(0.66 * power, 0, 0.86).toFixed(3)})`);
    coreGrad.addColorStop(0.45, `rgba(${cr}, ${cg}, ${cb}, ${clamp(0.24 * power, 0, 0.42).toFixed(3)})`);
    coreGrad.addColorStop(0.84, `rgba(${mr}, ${mg}, ${mb}, ${clamp(0.04 * power, 0, 0.09).toFixed(3)})`);
    coreGrad.addColorStop(1, `rgba(${mr}, ${mg}, ${mb}, 0)`);
    ctx.fillStyle = coreGrad;
    traceConePolygon(ctx, cx, topY, curBottomY, topHalf * 0.46, bottomHalf * 0.42, poolRy * 0.45);
    ctx.fill();

    // 3. 锥内柔和丁达尔体积光柱
    ctx.globalCompositeOperation = 'lighter';
    for (let k = 0; k < rayCount; k += 1) {
      const uRay = rayCount === 1 ? 0 : (-0.72 + (k / (rayCount - 1)) * 1.44);
      const halfRayTop = topHalf * (0.16 + (k % 2) * 0.05);
      const halfRayBot = bottomHalf * (0.10 + (k % 2) * 0.03);
      const xTop = cx + uRay * topHalf * 0.84;
      const xBot = cx + uRay * bottomHalf * 0.90;
      const rayAlpha = clamp(0.14 * power * (0.45 + 0.55 * fanOpenRatio), 0, 0.24);
      const rg = ctx.createLinearGradient(xTop, topY, xBot, curBottomY);
      rg.addColorStop(0, `rgba(${cr}, ${cg}, ${cb}, ${(rayAlpha * 1.2).toFixed(3)})`);
      rg.addColorStop(0.55, `rgba(${mr}, ${mg}, ${mb}, ${(rayAlpha * 0.65).toFixed(3)})`);
      rg.addColorStop(1, 'rgba(0, 0, 0, 0)');
      ctx.fillStyle = rg;
      ctx.beginPath();
      ctx.moveTo(xTop - halfRayTop, topY);
      ctx.lineTo(xTop + halfRayTop, topY);
      ctx.lineTo(xBot + halfRayBot, curBottomY + poolRy * 0.3);
      ctx.lineTo(xBot - halfRayBot, curBottomY + poolRy * 0.3);
      ctx.closePath();
      ctx.fill();
    }

    // 4. 顶口天光光晕
    ctx.save();
    ctx.translate(cx, 0.012 * h);
    ctx.scale(1, 0.42);
    const apR = Math.max(topHalf * 3.0, 0.062 * w);
    const apGrad = ctx.createRadialGradient(0, 0, 2, 0, 0, apR);
    apGrad.addColorStop(0, `rgba(255, 255, 252, ${clamp(0.70 * power, 0, 0.92).toFixed(3)})`);
    apGrad.addColorStop(0.35, `rgba(${cr}, ${cg}, ${cb}, ${clamp(0.38 * power, 0, 0.60).toFixed(3)})`);
    apGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
    ctx.fillStyle = apGrad;
    ctx.beginPath();
    ctx.arc(0, 0, apR, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();

    // 5. 铁砧台面璀璨椭圆光池
    if (poolProgress > 0.01) {
      const pPow = power * poolProgress;
      const poolRx = bottomHalf * 1.04;
      ctx.save();
      ctx.translate(cx, anvilDeckY);
      ctx.scale(1, 0.19);
      const poolGrad = ctx.createRadialGradient(0, 0, 2, 0, 0, poolRx);
      poolGrad.addColorStop(0, `rgba(255, 255, 252, ${clamp(0.68 * pPow, 0, 0.90).toFixed(3)})`);
      poolGrad.addColorStop(0.34, `rgba(${cr}, ${cg}, ${cb}, ${clamp(0.52 * pPow, 0, 0.72).toFixed(3)})`);
      poolGrad.addColorStop(0.72, `rgba(${mr}, ${mg}, ${mb}, ${clamp(0.20 * pPow, 0, 0.34).toFixed(3)})`);
      poolGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      ctx.fillStyle = poolGrad;
      ctx.beginPath();
      ctx.arc(0, 0, poolRx, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
    ctx.restore();
  }

  function ensureSteadyBeamCache(quality, w, h) {
    const pw = Math.min(SOFT_CANVAS_MAX_W, Math.max(1, Math.round(w)));
    const ph = Math.max(1, Math.round(h * (pw / Math.max(1, w))));
    const key = `${quality}|${pw}x${ph}`;
    if (beamCacheCanvas && beamCacheKey === key) return beamCacheCanvas;
    try {
      if (!beamCacheCanvas) {
        beamCacheCanvas = global.document.createElement('canvas');
      }
      beamCacheCanvas.width = pw;
      beamCacheCanvas.height = ph;
      const cctx = beamCacheCanvas.getContext('2d');
      if (!cctx) return null;
      cctx.clearRect(0, 0, pw, ph);
      const pal = BEAM_PALETTES[quality] || BEAM_PALETTES.common;
      renderBeamConeToCtx(
        cctx,
        pw,
        ph,
        0.033 * pw,
        pal.fanHalfFrac * pw,
        SCENE_NORM.beamDeckY * ph,
        1,
        1,
        pal.intensity,
        pal.main,
        pal.core,
        5
      );
      beamCacheKey = key;
      return beamCacheCanvas;
    } catch (_) {
      return null;
    }
  }

  function stepAndDrawBeam(dt, reduced) {
    if (!beamCtx || sceneW <= 0 || sceneH <= 0) return;

    if (beamTarget <= 0.001) {
      beamAlpha = lerp(beamAlpha, 0, 1 - Math.exp(-6.8 * dt));
      if (beamAlpha < 0.008) {
        beamAlpha = 0;
        beamAnimPhase = 'off';
        beamMotes.length = 0;
        beamCtx.clearRect(0, 0, sceneW, sceneH);
        return;
      }
    } else {
      beamAlpha = lerp(beamAlpha, 1, 1 - Math.exp(-10.0 * dt));
      if (beamAlpha > 0.995) beamAlpha = 1;
    }

    const palTarget = BEAM_PALETTES[beamQuality] || BEAM_PALETTES.common;
    const pk = 1 - Math.exp(-7.5 * dt);
    beamPalCur.main = lerpRgb(beamPalCur.main, palTarget.main, pk);
    beamPalCur.core = lerpRgb(beamPalCur.core, palTarget.core, pk);
    beamPalCur.intensity = lerp(beamPalCur.intensity, palTarget.intensity, pk);
    beamPalCur.fanHalfFrac = lerp(beamPalCur.fanHalfFrac, palTarget.fanHalfFrac, pk);

    if (beamAnimPhase === 'appearing') {
      beamAnimTime += dt;
      if (beamAnimTime >= 0.56) {
        beamAnimPhase = 'steady';
        beamAnimTime = 0.56;
      }
    }

    beamCtx.clearRect(0, 0, sceneW, sceneH);
    if (beamAlpha <= 0.008) return;

    const w = sceneW;
    const h = sceneH;
    const cx = SCENE_NORM.anvilCx * w;
    const topY = -12;
    const anvilDeckY = SCENE_NORM.beamDeckY * h;
    const breath = reduced ? 1.0 : (0.94 + 0.06 * Math.sin(elapsedSec * 1.85));

    // 稳态与淡出期直接复绘离屏缓存（单次 drawImage，~96% 降载！）
    if (beamAnimPhase === 'steady' || beamAnimPhase === 'fading' || reduced) {
      const cached = ensureSteadyBeamCache(beamQuality, w, h);
      if (cached) {
        beamCtx.save();
        beamCtx.globalAlpha = clamp(beamAlpha * breath, 0, 1);
        beamCtx.drawImage(cached, 0, 0, w, h);
        beamCtx.restore();
      }
    } else {
      const narrowTop = 0.019 * w;
      const narrowBottom = 0.030 * w;
      const fullTop = 0.033 * w;
      const fullBottom = beamPalCur.fanHalfFrac * w;
      let topHalf = fullTop;
      let bottomHalf = fullBottom;
      let curBottomY = anvilDeckY;
      let poolProgress = 1;
      let fanOpenRatio = 1;
      if (beamAnimTime < 0.18) {
        const pA = clamp(beamAnimTime / 0.18, 0, 1);
        const eA = 1 - (1 - pA) * (1 - pA);
        topHalf = narrowTop;
        bottomHalf = narrowBottom;
        curBottomY = lerp(topY + 24, anvilDeckY, eA);
        poolProgress = clamp((pA - 0.72) / 0.28, 0, 1);
        fanOpenRatio = 0;
      } else {
        const pB = clamp((beamAnimTime - 0.18) / 0.38, 0, 1);
        const eB = 1 - Math.pow(1 - pB, 3);
        topHalf = lerp(narrowTop, fullTop, eB);
        bottomHalf = lerp(narrowBottom, fullBottom, eB);
        fanOpenRatio = eB;
      }
      renderBeamConeToCtx(
        beamCtx,
        w,
        h,
        topHalf,
        bottomHalf,
        curBottomY,
        poolProgress,
        fanOpenRatio,
        beamPalCur.intensity * beamAlpha * breath,
        beamPalCur.main,
        beamPalCur.core,
        3
      );
    }

    // 轻量锥内受光尘埃微粒（纯圆填充，零 createRadialGradient 分配）
    if (beamMotes.length > 0 && beamAnimPhase !== 'appearing') {
      const [cr, cg, cb] = palTarget.core;
      const topHalf = 0.033 * w;
      const bottomHalf = palTarget.fanHalfFrac * w;
      const mScale = clamp(h / 340, 0.6, 1.2);
      const power = palTarget.intensity * beamAlpha * breath;
      beamCtx.save();
      beamCtx.globalCompositeOperation = 'lighter';
      for (let i = 0; i < beamMotes.length; i += 1) {
        const m = beamMotes[i];
        if (!reduced) {
          m.ny += m.vy * dt;
          m.u += (m.vu + Math.sin(elapsedSec * 1.1 + m.phase) * 0.03) * dt;
          if (m.ny < 0.06) {
            m.ny = 0.94;
            m.u = (Math.random() - 0.5) * 1.66;
          }
          if (m.u < -0.88) { m.u = -0.88; m.vu = Math.abs(m.vu); }
          if (m.u > 0.88) { m.u = 0.88; m.vu = -Math.abs(m.vu); }
        }
        const halfAtY = lerp(topHalf, bottomHalf, m.ny);
        const mx = cx + m.u * halfAtY * 0.90;
        const my = lerp(12, anvilDeckY - 6, m.ny);
        const edgeA = Math.sin(clamp(m.ny, 0, 1) * Math.PI) * (1 - Math.abs(m.u) * 0.45);
        const tw = reduced ? 0.72 : (0.48 + 0.52 * Math.sin(elapsedSec * m.twinkle + m.phase));
        const alpha = clamp(edgeA * tw * 0.62 * power, 0, 0.85);
        if (alpha <= 0.03) continue;
        const rPx = m.size * mScale;
        beamCtx.fillStyle = `rgba(${cr}, ${cg}, ${cb}, ${alpha.toFixed(2)})`;
        beamCtx.beginPath();
        beamCtx.arc(mx, my, rPx, 0, Math.PI * 2);
        beamCtx.fill();
      }
      beamCtx.restore();
    }
  }

  /* ---------- C. 前景粒子与电影光效生成器（canvas.forge-particles） ---------- */

  /* 挥锤弧形破风拖影（撞击前 ~60ms 启动，精准落于毛坯击打点） */
  function spawnHammerArc(strikeIndex, accentHex) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const idx = clamp(Number(strikeIndex) || 1, 1, 3);
    const radius = (idx === 3 ? 114 : (idx === 2 ? 98 : 88)) * geo.scale;
    const pivotX = geo.strikeX + radius;
    const pivotY = geo.strikeY;

    let outerRgb;
    let innerRgb;
    if (idx === 3) {
      outerRgb = accentHex ? hexToRgb(accentHex) : [214, 152, 255];
      innerRgb = [255, 248, 214];
    } else if (idx === 2) {
      outerRgb = [255, 92, 34];
      innerRgb = [255, 224, 128];
    } else {
      outerRgb = [248, 156, 52];
      innerRgb = [255, 238, 174];
    }

    hammerArcs.push({
      pivotX,
      pivotY,
      radius,
      width: (idx === 3 ? 22 : (idx === 2 ? 16 : 13)) * geo.scale,
      startRad: -Math.PI * 0.50,
      endRad: -Math.PI * 0.99,
      life: 0,
      maxLife: idx === 3 ? 0.24 : 0.19,
      outerRgb,
      innerRgb,
    });
    ensureLoop();
  }

  /* 撞击瞬间锐利十字星芒 */
  function spawnStarFlare(strikeIndex, accentHex) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const idx = clamp(Number(strikeIndex) || 1, 1, 3);
    starFlares.push({
      x: geo.strikeX,
      y: geo.strikeY,
      radiusX: (idx === 3 ? 88 : (idx === 2 ? 62 : 46)) * geo.scale,
      radiusY: (idx === 3 ? 52 : (idx === 2 ? 36 : 26)) * geo.scale,
      coreR: (idx === 3 ? 18 : (idx === 2 ? 13 : 10)) * geo.scale,
      diagonal: idx === 3,
      rgb: accentHex ? hexToRgb(accentHex) : (idx === 3 ? [255, 226, 134] : [255, 212, 122]),
      life: 0,
      maxLife: idx === 3 ? 0.34 : (idx === 2 ? 0.24 : 0.20),
    });
    ensureLoop();
  }

  /* 贴合砧面透视压扁的椭圆冲击波（scaleY ≈ 0.34） */
  function spawnPerspectiveShockwave(opts) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const o = opts || {};
    shockwaves.push({
      x: o.x != null ? o.x : geo.strikeX,
      y: o.y != null ? o.y : geo.anvilTopY,
      startRx: (o.startRx != null ? o.startRx : 12) * geo.scale,
      endRx: (o.endRx != null ? o.endRx : 112) * geo.scale,
      scaleY: o.scaleY != null ? o.scaleY : 0.34,
      lineWidth: (o.lineWidth != null ? o.lineWidth : 3.2) * geo.scale,
      rgb: o.rgb || [255, 216, 118],
      life: 0,
      maxLife: o.maxLife != null ? o.maxLife : 0.44,
    });
    ensureLoop();
  }

  /* 双层流星火花（大颗主火星长拖尾 + 细碎副星，砧面与地面双碰撞弹跳） */
  function spawnSparks(count, intensity, accentHex) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const accentRgb = accentHex ? hexToRgb(accentHex) : null;
    const speedScale = clamp(geo.scale * 0.96, 0.65, 1.25);

    for (let i = 0; i < count; i += 1) {
      if (sparks.length >= 260) sparks.shift();
      const isMajor = Math.random() < 0.38;
      const angle = -Math.PI * (0.04 + Math.random() * 0.92);
      const baseSpeed = isMajor ? (150 + Math.random() * 270) : (90 + Math.random() * 210);
      const speed = baseSpeed * intensity * speedScale;
      const useAccent = accentRgb && Math.random() < (intensity > 1.2 ? 0.52 : 0.36);

      sparks.push({
        x: geo.strikeX + (Math.random() - 0.5) * 18 * geo.scale,
        y: geo.strikeY + (Math.random() - 0.5) * 3,
        vx: Math.cos(angle) * speed * (1.16 + Math.random() * 0.28),
        vy: Math.sin(angle) * speed * (0.86 + Math.random() * 0.36),
        life: 0,
        maxLife: (isMajor ? 0.46 : 0.30) + Math.random() * 0.42 + (intensity > 1.2 ? 0.14 : 0),
        size: (isMajor ? (1.85 + Math.random() * 1.45) : (1.0 + Math.random() * 0.95)) * clamp(geo.scale, 0.72, 1.15),
        isMajor,
        isSplash: false,
        bounces: 0,
        floorBounces: 0,
        rgb: useAccent ? accentRgb : null,
      });
    }
    ensureLoop();
  }

  /* 砧面撞击微弱二次溅射 */
  function spawnMiniSplash(x, y, rgb) {
    if (sparks.length >= 260) return;
    for (let k = 0; k < 2; k += 1) {
      const a = -Math.PI * (0.15 + Math.random() * 0.7);
      const spd = 42 + Math.random() * 75;
      sparks.push({
        x,
        y: y - 1,
        vx: Math.cos(a) * spd,
        vy: Math.sin(a) * spd,
        life: 0,
        maxLife: 0.16 + Math.random() * 0.16,
        size: 0.95,
        isMajor: false,
        isSplash: true,
        bounces: 2,
        floorBounces: 1,
        rgb,
      });
    }
  }

  /* 珍品出世：螺旋上升多尺寸闪烁金箔 */
  function spawnGoldFoils(count) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    for (let i = 0; i < count; i += 1) {
      if (goldFoils.length >= 64) goldFoils.shift();
      const angle = Math.random() * Math.PI * 2;
      const orbitR = (14 + Math.random() * 52) * geo.scale;
      goldFoils.push({
        cx: geo.silX + (Math.random() - 0.5) * 26 * geo.scale,
        y: geo.anvilTopY + (Math.random() - 0.5) * 20 * geo.scale,
        orbitR,
        orbitExpand: (8 + Math.random() * 16) * geo.scale,
        angle,
        omega: (Math.random() < 0.5 ? 1 : -1) * (1.8 + Math.random() * 2.4),
        vy: -(22 + Math.random() * 34) * geo.scale,
        w: (2.2 + Math.random() * 3.8) * clamp(geo.scale, 0.75, 1.15),
        h: (1.6 + Math.random() * 2.6) * clamp(geo.scale, 0.75, 1.15),
        rot: Math.random() * Math.PI * 2,
        vRot: (Math.random() - 0.5) * 5.2,
        flipPhase: Math.random() * Math.PI * 2,
        flipSpeed: 6 + Math.random() * 7,
        life: 0,
        maxLife: 1.35 + Math.random() * 1.15,
      });
    }
    ensureLoop();
  }

  /* 淬火蒸汽 / 损毁浓烟 */
  function spawnSmokePuffs(count, isDark, fromFurnace) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const originX = fromFurnace ? geo.furnaceCx : geo.strikeX;
    const originY = fromFurnace ? geo.furnaceY : (geo.anvilTopY - 6);
    const spread = fromFurnace ? geo.furnaceW * 0.75 : 54 * geo.scale;

    for (let i = 0; i < count; i += 1) {
      if (smokePuffs.length >= 44) smokePuffs.shift();
      smokePuffs.push({
        x: originX + (Math.random() - 0.5) * spread,
        y: originY - Math.random() * 12 * geo.scale,
        vx: (Math.random() - 0.5) * (isDark ? 42 : 24) * geo.scale,
        vy: -(26 + Math.random() * (isDark ? 48 : 30)) * geo.scale,
        r: ((isDark ? 11 : 8) + Math.random() * (isDark ? 13 : 9)) * geo.scale,
        grow: (22 + Math.random() * 22) * geo.scale,
        rot: Math.random() * Math.PI * 2,
        vRot: (Math.random() - 0.5) * 1.8,
        life: 0,
        maxLife: (isDark ? 1.05 : 0.82) + Math.random() * 0.65,
        alpha: isDark ? 0.54 : 0.28,
        dark: !!isDark,
      });
    }
    ensureLoop();
  }

  /* 损毁立体崩裂残渣（22 块带亮边暗面多边形炽红残片，砧面+地面双弹跳） */
  function spawnShatterFragments(count) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const total = count || 22;
    const speedScale = clamp(geo.scale, 0.68, 1.2);

    for (let i = 0; i < total; i += 1) {
      const ang = -Math.PI * (0.04 + Math.random() * 0.92);
      const spd = (95 + Math.random() * 195) * speedScale;
      const sides = 4 + (i % 3);
      const radius = (3.4 + Math.random() * 4.8) * clamp(geo.scale, 0.72, 1.15);
      const pts = [];
      for (let s = 0; s < sides; s += 1) {
        const a = (s / sides) * Math.PI * 2 + (Math.random() - 0.5) * 0.42;
        const r = radius * (0.58 + Math.random() * 0.62);
        pts.push([Math.cos(a) * r, Math.sin(a) * r]);
      }

      fragments.push({
        x: geo.silX + (Math.random() - 0.5) * geo.silW * 0.42,
        y: geo.silY + (Math.random() - 0.5) * geo.silH * 0.34,
        vx: Math.cos(ang) * spd,
        vy: Math.sin(ang) * spd * 0.88 - 32 * speedScale,
        rot: Math.random() * Math.PI * 2,
        vRot: (Math.random() - 0.5) * 14,
        pts,
        life: 0,
        maxLife: 1.05 + Math.random() * 0.55,
        bounces: 0,
        floorBounces: 0,
      });
    }
    ensureLoop();
  }

  /* 取走入库微特效：围绕器物的暗金流光微粒 */
  function spawnTakeOutMotes(count) {
    if (!activeStage || prefersReducedMotion()) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const total = count || 18;
    for (let i = 0; i < total; i += 1) {
      const a = (i / total) * Math.PI * 2 + (Math.random() - 0.5) * 0.35;
      const rx = geo.silW * (0.26 + Math.random() * 0.22);
      const ry = geo.silH * (0.20 + Math.random() * 0.22);
      takeMotes.push({
        x: geo.silX + Math.cos(a) * rx,
        y: geo.silY + Math.sin(a) * ry,
        vx: Math.cos(a) * (10 + Math.random() * 14),
        vy: -(24 + Math.random() * 32) * geo.scale,
        size: (1.3 + Math.random() * 1.9) * clamp(geo.scale, 0.78, 1.15),
        phase: Math.random() * Math.PI * 2,
        life: 0,
        maxLife: 0.42 + Math.random() * 0.34,
      });
    }
    ensureLoop();
  }

  /* 待机余烬火星 */
  function spawnAmbientEmber() {
    if (sceneW <= 0 || sceneH <= 0) return;
    const geo = getStageGeometry();
    embers.push({
      x: geo.furnaceCx + (Math.random() - 0.5) * geo.furnaceW * 0.82,
      y: geo.coalFloorY - Math.random() * geo.archRy * 0.55,
      vx: (Math.random() - 0.5) * 12,
      vy: -(16 + Math.random() * 20) * geo.scale,
      phase: Math.random() * Math.PI * 2,
      size: (1.0 + Math.random() * 1.4) * clamp(geo.scale, 0.75, 1.15),
      life: 0,
      maxLife: 1.5 + Math.random() * 1.2,
    });
  }

  /* ---------- 主渲染循环（三画布统一驱动 + 空铁砧待机 0% CPU 停帧） ---------- */

  function shouldKeepRunning() {
    if (isPlaying || isTakingOut) return true;
    if (prefersReducedMotion()) return false;
    if (fireIntensity >= 0.01 || targetFireIntensity >= 0.01 || fireBurst >= 0.005) return true;
    if (beamAlpha >= 0.01 || beamTarget >= 0.01) return true;
    if (ambientHeat >= 1) return true;
    return hasLiveParticles();
  }

  function renderStaticReducedFrame() {
    if (!activeStage) return;
    if (sceneW <= 0 || sceneH <= 0) resizeCanvases();

    if (targetFireIntensity >= 0.015) {
      fireIntensity = targetFireIntensity;
      stepAndDrawFire(0.016, true);
    } else {
      fireIntensity = 0;
      if (fireCtx && sceneW > 0 && sceneH > 0) fireCtx.clearRect(0, 0, sceneW, sceneH);
      clearInlineGlows();
    }

    if (beamTarget >= 0.01) {
      beamAlpha = 1;
      beamAnimPhase = 'steady';
      beamAnimTime = 0.6;
      if (beamMotes.length === 0) seedBeamMotes();
      stepAndDrawBeam(0.016, true);
    } else {
      beamAlpha = 0;
      beamAnimPhase = 'off';
      if (beamCtx && sceneW > 0 && sceneH > 0) beamCtx.clearRect(0, 0, sceneW, sceneH);
    }
  }

  function stopLoop() {
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    lastFrameTs = 0;
  }

  function ensureLoop() {
    if (rafId || !activeStage) return;
    if (!fxCtx && !fireCtx && !beamCtx) return;
    if (!shouldKeepRunning()) {
      if (prefersReducedMotion()) {
        renderStaticReducedFrame();
      }
      return;
    }
    lastFrameTs = 0;
    rafId = requestAnimationFrame(tickFrame);
  }

  function hasForegroundParticles() {
    return (
      sparks.length > 0 ||
      hammerArcs.length > 0 ||
      starFlares.length > 0 ||
      shockwaves.length > 0 ||
      goldFoils.length > 0 ||
      smokePuffs.length > 0 ||
      fragments.length > 0 ||
      embers.length > 0 ||
      takeMotes.length > 0 ||
      goldStreamLeft > 0
    );
  }

  function isHighActivity() {
    return (
      isPlaying ||
      isTakingOut ||
      beamAnimPhase === 'appearing' ||
      beamAnimPhase === 'fading' ||
      fireBurst > 0.02 ||
      sparks.length > 0 ||
      hammerArcs.length > 0 ||
      starFlares.length > 0 ||
      shockwaves.length > 0 ||
      fragments.length > 0 ||
      goldFoils.length > 0 ||
      smokePuffs.length > 0 ||
      takeMotes.length > 0 ||
      goldStreamLeft > 0
    );
  }

  function tickFrame(ts) {
    rafId = 0;
    if (!activeStage) return;

    // 静置持物态节流至 ~18fps（55ms），大幅释放主线程与 GPU，连续高锻造次数零卡顿
    const activeBurst = isHighActivity();
    if (!activeBurst && lastIdleDrawTs && (ts - lastIdleDrawTs) < 55) {
      if (shouldKeepRunning()) {
        rafId = requestAnimationFrame(tickFrame);
      }
      return;
    }
    lastIdleDrawTs = ts;

    const dt = lastFrameTs ? clamp((ts - lastFrameTs) / 1000, 0.004, 0.08) : 0.016;
    lastFrameTs = ts;
    elapsedSec += dt;

    if (sceneW <= 0 || sceneH <= 0) {
      resizeCanvases();
    }

    const reduced = prefersReducedMotion();

    // A. 后景炉膛轻量化 FBM 火焰 + 预烘焙环境火光
    stepAndDrawFire(dt, reduced);

    // B. 中景缓存版降世天光扇形聚光束
    stepAndDrawBeam(dt, reduced);

    // C. 前景粒子（无活动前景粒子时跳过清屏与重绘）
    if (fxCtx && sceneW > 0 && sceneH > 0) {
      const needAmbientEmber = !isPlaying && !reduced && ambientHeat >= 2;
      if (hasForegroundParticles() || needAmbientEmber) {
        stepAndDrawForeground(dt, reduced);
        fxHasDrawn = hasForegroundParticles();
      } else if (fxHasDrawn) {
        fxCtx.clearRect(0, 0, sceneW, sceneH);
        fxHasDrawn = false;
      }
    }

    if (shouldKeepRunning()) {
      rafId = requestAnimationFrame(tickFrame);
    } else {
      lastFrameTs = 0;
      lastIdleDrawTs = 0;
      if (fireIntensity < 0.01 && targetFireIntensity < 0.01) {
        fireIntensity = 0;
        if (fireCtx && sceneW > 0 && sceneH > 0) fireCtx.clearRect(0, 0, sceneW, sceneH);
        clearInlineGlows();
      }
      if (beamAlpha < 0.01 && beamTarget < 0.01) {
        beamAlpha = 0;
        beamAnimPhase = 'off';
        if (beamCtx && sceneW > 0 && sceneH > 0) beamCtx.clearRect(0, 0, sceneW, sceneH);
      }
    }
  }

  function stepAndDrawForeground(dt, reduced) {
    const ctx = fxCtx;
    ctx.clearRect(0, 0, sceneW, sceneH);

    const geo = getStageGeometry();
    const gravity = 820 * clamp(geo.scale, 0.72, 1.25);

    // 珍品出世缓升金箔流补充（严控上限 24）
    if (goldStreamLeft > 0 && !reduced) {
      goldStreamLeft -= dt;
      if (goldFoils.length < 24 && Math.random() < 0.42) {
        spawnGoldFoils(1);
      }
    }

    // 待机余烬（轻量化封顶 5，防止高锻造次数堆积开销）
    if (!isPlaying && !reduced && ambientHeat >= 2) {
      const cap = ambientHeat === 3 ? 5 : 3;
      const rate = ambientHeat === 3 ? 1.4 : 0.75;
      ambientEmberAcc += dt * rate;
      if (ambientEmberAcc >= 1 && embers.length < cap) {
        ambientEmberAcc -= Math.floor(ambientEmberAcc);
        spawnAmbientEmber();
      }
    }

    // 1. 淬火蒸汽 / 损毁浓烟（底层，正常混合）
    for (let i = smokePuffs.length - 1; i >= 0; i -= 1) {
      const p = smokePuffs[i];
      p.life += dt;
      if (p.life >= p.maxLife) {
        smokePuffs.splice(i, 1);
        continue;
      }
      const t = p.life / p.maxLife;
      p.x += p.vx * dt;
      p.y += p.vy * dt;
      p.vx *= Math.pow(0.97, dt * 60);
      p.rot += p.vRot * dt;

      const rad = p.r + p.grow * t;
      const alpha = p.alpha * (1 - t) * Math.min(1, t * 5.2);
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      const grad = ctx.createRadialGradient(-rad * 0.14, -rad * 0.14, 0, 0, 0, rad);
      if (p.dark) {
        grad.addColorStop(0, `rgba(62, 48, 44, ${alpha.toFixed(3)})`);
        grad.addColorStop(0.55, `rgba(34, 27, 25, ${(alpha * 0.72).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(18, 14, 13, 0)');
      } else {
        grad.addColorStop(0, `rgba(232, 224, 210, ${alpha.toFixed(3)})`);
        grad.addColorStop(0.6, `rgba(196, 186, 172, ${(alpha * 0.55).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(168, 158, 146, 0)');
      }
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.ellipse(0, 0, rad * 1.12, rad * 0.88, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // 2. 贴合砧面透视压扁的椭圆冲击波（加色）
    if (shockwaves.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = shockwaves.length - 1; i >= 0; i -= 1) {
        const sw = shockwaves[i];
        sw.life += dt;
        if (sw.life >= sw.maxLife) {
          shockwaves.splice(i, 1);
          continue;
        }
        const t = sw.life / sw.maxLife;
        const ease = 1 - Math.pow(1 - t, 3);
        const rx = lerp(sw.startRx, sw.endRx, ease);
        const ry = rx * sw.scaleY;
        const alpha = (1 - t) * (1 - t * 0.35);
        const [r, g, b] = sw.rgb;

        ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * 0.42).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.2, sw.lineWidth * 2.8 * (1 - t * 0.5));
        ctx.beginPath();
        ctx.ellipse(sw.x, sw.y, rx, ry, 0, 0, Math.PI * 2);
        ctx.stroke();

        ctx.strokeStyle = `rgba(255, 250, 232, ${(alpha * 0.92).toFixed(3)})`;
        ctx.lineWidth = Math.max(0.8, sw.lineWidth * (1 - t * 0.65));
        ctx.beginPath();
        ctx.ellipse(sw.x, sw.y, rx, ry, 0, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 3. 挥锤弧形破风拖影（加色刀光月弧）
    if (hammerArcs.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = hammerArcs.length - 1; i >= 0; i -= 1) {
        const arc = hammerArcs[i];
        arc.life += dt;
        if (arc.life >= arc.maxLife) {
          hammerArcs.splice(i, 1);
          continue;
        }
        const t = arc.life / arc.maxLife;
        const headP = Math.min(1, t / 0.34);
        const tailP = clamp((t - 0.14) / 0.86, 0, 1);
        const headEase = 1 - Math.pow(1 - headP, 2.2);
        const tailEase = tailP * tailP;
        const aHead = lerp(arc.startRad, arc.endRad, headEase);
        const aTail = lerp(arc.startRad, arc.endRad, tailEase);
        if (Math.abs(aHead - aTail) < 0.015) continue;

        const alpha = (1 - t) * Math.min(1, t * 14);
        const [or, og, ob] = arc.outerRgb;
        const [ir, ig, ib] = arc.innerRgb;

        const steps = 14;
        const outerPts = [];
        const innerPts = [];
        for (let s = 0; s <= steps; s += 1) {
          const u = s / steps;
          const ang = lerp(aTail, aHead, u);
          const taper = Math.sin(Math.pow(u, 0.72) * Math.PI * 0.92);
          const halfThick = arc.width * 0.5 * taper * (1 - t * 0.35);
          const rOut = arc.radius + halfThick;
          const rIn = Math.max(8, arc.radius - halfThick * 0.85);
          outerPts.push([arc.pivotX + Math.cos(ang) * rOut, arc.pivotY + Math.sin(ang) * rOut]);
          innerPts.push([arc.pivotX + Math.cos(ang) * rIn, arc.pivotY + Math.sin(ang) * rIn]);
        }

        const pTail = outerPts[0];
        const pHead = outerPts[outerPts.length - 1];
        const grad = ctx.createLinearGradient(pTail[0], pTail[1], pHead[0], pHead[1]);
        grad.addColorStop(0, `rgba(${or}, ${og}, ${ob}, 0)`);
        grad.addColorStop(0.55, `rgba(${or}, ${og}, ${ob}, ${(alpha * 0.62).toFixed(3)})`);
        grad.addColorStop(1, `rgba(${ir}, ${ig}, ${ib}, ${(alpha * 0.94).toFixed(3)})`);

        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(outerPts[0][0], outerPts[0][1]);
        for (let s = 1; s < outerPts.length; s += 1) {
          ctx.lineTo(outerPts[s][0], outerPts[s][1]);
        }
        for (let s = innerPts.length - 1; s >= 0; s -= 1) {
          ctx.lineTo(innerPts[s][0], innerPts[s][1]);
        }
        ctx.closePath();
        ctx.fill();

        ctx.strokeStyle = `rgba(${ir}, ${ig}, ${ib}, ${(alpha * 0.88).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.2, arc.width * 0.14);
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.arc(arc.pivotX, arc.pivotY, arc.radius + arc.width * 0.12, aHead, aTail, false);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 4. 损毁立体崩裂残渣（砧面+地面双弹跳 + 熔岩冷却）
    for (let i = fragments.length - 1; i >= 0; i -= 1) {
      const f = fragments[i];
      f.life += dt;
      if (f.life >= f.maxLife) {
        fragments.splice(i, 1);
        continue;
      }
      const t = f.life / f.maxLife;
      const prevY = f.y;
      f.vy += gravity * 0.92 * dt;
      f.x += f.vx * dt;
      f.y += f.vy * dt;
      f.rot += f.vRot * dt;

      if (
        f.vy > 0 &&
        prevY <= geo.anvilTopY + 2 &&
        f.y >= geo.anvilTopY + 2 &&
        f.x >= geo.anvilLeftX &&
        f.x <= geo.anvilRightX &&
        f.bounces < 2
      ) {
        f.y = geo.anvilTopY + 2;
        f.vy = -f.vy * 0.36;
        f.vx *= 0.74;
        f.vRot *= 0.72;
        f.bounces += 1;
      }
      if (f.vy > 0 && f.y >= geo.floorY && f.floorBounces < 2) {
        f.y = geo.floorY;
        f.vy = -f.vy * 0.28;
        f.vx *= 0.68;
        f.vRot *= 0.62;
        f.floorBounces += 1;
      }

      let bodyRgb;
      let edgeRgb;
      if (t < 0.28) {
        const u = t / 0.28;
        bodyRgb = lerpRgb([255, 224, 152], [234, 68, 28], u);
        edgeRgb = lerpRgb([255, 252, 232], [255, 162, 74], u);
      } else {
        const u = clamp((t - 0.28) / 0.72, 0, 1);
        bodyRgb = lerpRgb([234, 68, 28], [38, 30, 28], u);
        edgeRgb = lerpRgb([255, 162, 74], [82, 54, 46], u);
      }
      const alpha = (1 - t * t) * 0.96;

      ctx.save();
      ctx.translate(f.x, f.y);
      ctx.rotate(f.rot);

      ctx.fillStyle = `rgba(${bodyRgb[0]}, ${bodyRgb[1]}, ${bodyRgb[2]}, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      for (let k = 0; k < f.pts.length; k += 1) {
        if (k === 0) ctx.moveTo(f.pts[k][0], f.pts[k][1]);
        else ctx.lineTo(f.pts[k][0], f.pts[k][1]);
      }
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = `rgba(12, 8, 7, ${(alpha * 0.44).toFixed(3)})`;
      ctx.beginPath();
      ctx.moveTo(0, 0);
      const halfIdx = Math.max(2, Math.floor(f.pts.length / 2));
      for (let k = halfIdx; k < f.pts.length; k += 1) {
        ctx.lineTo(f.pts[k][0], f.pts[k][1]);
      }
      ctx.lineTo(f.pts[0][0], f.pts[0][1]);
      ctx.closePath();
      ctx.fill();

      ctx.strokeStyle = `rgba(${edgeRgb[0]}, ${edgeRgb[1]}, ${edgeRgb[2]}, ${(alpha * 0.92).toFixed(3)})`;
      ctx.lineWidth = 1.05;
      ctx.beginPath();
      ctx.moveTo(f.pts[0][0], f.pts[0][1]);
      for (let k = 1; k <= halfIdx && k < f.pts.length; k += 1) {
        ctx.lineTo(f.pts[k][0], f.pts[k][1]);
      }
      ctx.stroke();
      ctx.restore();
    }

    // 5. 待机炉边余烬
    for (let i = embers.length - 1; i >= 0; i -= 1) {
      const e = embers[i];
      e.life += dt;
      if (e.life >= e.maxLife) {
        embers.splice(i, 1);
        continue;
      }
      const t = e.life / e.maxLife;
      e.x += (e.vx + Math.sin(e.life * 2.9 + e.phase) * 14) * dt;
      e.y += e.vy * dt;
      const alpha = Math.sin(t * Math.PI) * 0.78;
      ctx.fillStyle = `rgba(255, ${Math.round(186 - t * 94)}, 64, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      ctx.arc(e.x, e.y, e.size * (1 - t * 0.35), 0, Math.PI * 2);
      ctx.fill();
    }

    // 6. 珍品螺旋上升闪烁金箔
    if (goldFoils.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = goldFoils.length - 1; i >= 0; i -= 1) {
        const m = goldFoils[i];
        m.life += dt;
        if (m.life >= m.maxLife) {
          goldFoils.splice(i, 1);
          continue;
        }
        const t = m.life / m.maxLife;
        m.angle += m.omega * dt;
        m.y += m.vy * dt;
        m.rot += m.vRot * dt;
        m.flipPhase += m.flipSpeed * dt;

        const r = m.orbitR + m.orbitExpand * t;
        const x = m.cx + Math.cos(m.angle) * r;
        const flip = Math.cos(m.flipPhase);
        const glint = Math.abs(flip) > 0.84;
        const alpha = Math.sin(t * Math.PI) * (glint ? 0.98 : 0.74);

        ctx.save();
        ctx.translate(x, m.y);
        ctx.rotate(m.rot);
        ctx.scale(Math.max(0.16, Math.abs(flip)), 1);
        ctx.fillStyle = glint
          ? `rgba(255, 252, 224, ${alpha.toFixed(3)})`
          : `rgba(246, 202, 92, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.moveTo(0, -m.h);
        ctx.lineTo(m.w, 0);
        ctx.lineTo(0, m.h);
        ctx.lineTo(-m.w, 0);
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
      ctx.restore();
    }

    // 7. 取走入库暗金流光微粒
    if (takeMotes.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = takeMotes.length - 1; i >= 0; i -= 1) {
        const m = takeMotes[i];
        m.life += dt;
        if (m.life >= m.maxLife) {
          takeMotes.splice(i, 1);
          continue;
        }
        const t = m.life / m.maxLife;
        m.x += (m.vx + Math.sin(m.life * 7 + m.phase) * 10) * dt;
        m.y += m.vy * dt;
        const alpha = Math.sin(t * Math.PI) * 0.88;
        ctx.fillStyle = `rgba(244, 214, 138, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(m.x, m.y, m.size * (1 - t * 0.35), 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    // 8. 双层流星火花（砧面+地面双弹跳）
    if (sparks.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.lineCap = 'round';
      for (let i = sparks.length - 1; i >= 0; i -= 1) {
        const p = sparks[i];
        p.life += dt;
        if (p.life >= p.maxLife) {
          sparks.splice(i, 1);
          continue;
        }
        const prevX = p.x;
        const prevY = p.y;
        p.vy += gravity * dt;
        p.vx *= Math.pow(0.986, dt * 60);
        p.x += p.vx * dt;
        p.y += p.vy * dt;

        // 铁砧台面碰撞弹跳
        if (
          p.vy > 0 &&
          prevY <= geo.anvilTopY + 1 &&
          p.y >= geo.anvilTopY + 1 &&
          p.x >= geo.anvilLeftX &&
          p.x <= geo.anvilRightX &&
          p.bounces < 2
        ) {
          p.y = geo.anvilTopY;
          p.vy = -p.vy * (0.36 + Math.random() * 0.18);
          p.vx += (Math.random() - 0.5) * 72;
          p.vx *= 0.82;
          p.size *= 0.88;
          p.bounces += 1;
          if (p.isMajor && !p.isSplash && p.bounces === 1) {
            spawnMiniSplash(p.x, geo.anvilTopY, p.rgb);
          }
        }

        // 底部石台地面二次弹跳
        if (p.vy > 0 && p.y >= geo.floorY && p.floorBounces < 2) {
          p.y = geo.floorY;
          p.vy = -p.vy * (0.28 + Math.random() * 0.15);
          p.vx *= 0.76;
          p.size *= 0.85;
          p.floorBounces += 1;
        }

        const t = p.life / p.maxLife;
        const alpha = (1 - t) * 0.98;
        const tailFactor = p.isMajor ? 2.45 : 1.55;
        const tailX = p.x - (p.x - prevX) * tailFactor;
        const tailY = p.y - (p.y - prevY) * tailFactor;

        let or;
        let og;
        let ob;
        if (p.rgb) {
          or = p.rgb[0];
          og = p.rgb[1];
          ob = p.rgb[2];
        } else if (t < 0.35) {
          or = 255;
          og = 178;
          ob = 64;
        } else {
          or = 236;
          og = 84;
          ob = 28;
        }

        ctx.strokeStyle = `rgba(${or}, ${og}, ${ob}, ${(alpha * 0.58).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.4, p.size * (p.isMajor ? 2.6 : 2.1) * (1 - t * 0.4));
        ctx.beginPath();
        ctx.moveTo(tailX, tailY);
        ctx.lineTo(p.x, p.y);
        ctx.stroke();

        const coreTailX = p.x - (p.x - prevX) * (p.isMajor ? 1.5 : 1.05);
        const coreTailY = p.y - (p.y - prevY) * (p.isMajor ? 1.5 : 1.05);
        ctx.strokeStyle = `rgba(255, 250, 226, ${(alpha * 0.96).toFixed(3)})`;
        ctx.lineWidth = Math.max(0.65, p.size * 0.88 * (1 - t * 0.45));
        ctx.beginPath();
        ctx.moveTo(coreTailX, coreTailY);
        ctx.lineTo(p.x, p.y);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 9. 撞击瞬间锐利炽白十字星芒（最顶层高亮）
    if (starFlares.length > 0) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = starFlares.length - 1; i >= 0; i -= 1) {
        const sf = starFlares[i];
        sf.life += dt;
        if (sf.life >= sf.maxLife) {
          starFlares.splice(i, 1);
          continue;
        }
        const t = sf.life / sf.maxLife;
        const punch = t < 0.14 ? (0.45 + (t / 0.14) * 0.55) : (1 - (t - 0.14) / 0.86);
        const alpha = Math.pow(clamp(punch, 0, 1), 1.25);
        const expand = 0.72 + Math.sin(Math.min(1, t * 2.2) * Math.PI * 0.5) * 0.45;
        const rx = sf.radiusX * expand;
        const ry = sf.radiusY * expand;
        const [r, g, b] = sf.rgb;

        const cg = ctx.createRadialGradient(sf.x, sf.y, 0, sf.x, sf.y, sf.coreR * 1.9);
        cg.addColorStop(0, `rgba(255, 255, 252, ${alpha.toFixed(3)})`);
        cg.addColorStop(0.38, `rgba(${r}, ${g}, ${b}, ${(alpha * 0.78).toFixed(3)})`);
        cg.addColorStop(1, 'rgba(0, 0, 0, 0)');
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(sf.x, sf.y, sf.coreR * 1.9, 0, Math.PI * 2);
        ctx.fill();

        drawStarNeedle(ctx, sf.x, sf.y, rx, sf.coreR * 0.24, 0, alpha, [255, 252, 236]);
        drawStarNeedle(ctx, sf.x, sf.y, ry, sf.coreR * 0.22, Math.PI * 0.5, alpha * 0.92, [255, 252, 236]);

        if (sf.diagonal) {
          drawStarNeedle(ctx, sf.x, sf.y, rx * 0.56, sf.coreR * 0.15, Math.PI * 0.25, alpha * 0.72, sf.rgb);
          drawStarNeedle(ctx, sf.x, sf.y, rx * 0.56, sf.coreR * 0.15, -Math.PI * 0.25, alpha * 0.72, sf.rgb);
        }
      }
      ctx.restore();
    }
  }

  function drawStarNeedle(ctx, x, y, len, halfW, angle, alpha, rgb) {
    if (alpha <= 0.01) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(angle);
    const grad = ctx.createLinearGradient(-len, 0, len, 0);
    grad.addColorStop(0, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0)`);
    grad.addColorStop(0.5, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${alpha.toFixed(3)})`);
    grad.addColorStop(1, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, 0)`);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(-len, 0);
    ctx.lineTo(0, -halfW);
    ctx.lineTo(len, 0);
    ctx.lineTo(0, halfW);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  /* ==========================================================================
   * 5. DOM 状态同步、毛坯形变、光荣书法印章与点击取走交互
   * ========================================================================== */

  function syncControlsUI(stageEl) {
    if (!stageEl) return;
    const prefs = getPrefs();
    stageEl.classList.toggle('is-fast', prefs.fast);

    const fastBtn = stageEl.querySelector('.forge-ctrl-btn[data-forge-ctrl="fast"]');
    if (fastBtn) {
      fastBtn.classList.toggle('is-on', prefs.fast);
      fastBtn.setAttribute('aria-pressed', prefs.fast ? 'true' : 'false');
      fastBtn.title = prefs.fast ? '疾速模式：已开启' : '疾速模式：已关闭';
    }

    const muteBtn = stageEl.querySelector('.forge-ctrl-btn[data-forge-ctrl="mute"]');
    if (muteBtn) {
      muteBtn.classList.toggle('is-on', prefs.muted);
      muteBtn.setAttribute('aria-pressed', prefs.muted ? 'true' : 'false');
      muteBtn.title = prefs.muted ? '音效：已静音' : '音效：已开启';
      muteBtn.innerHTML = prefs.muted ? artIcon('muteOff') : artIcon('muteOn');
    }
  }

  function resetStageClasses(stageEl) {
    if (!stageEl) return;
    for (const cls of STAGE_STATE_CLASSES) {
      stageEl.classList.remove(cls);
    }
    const hammer = stageEl.querySelector('.forge-hammer-wrap');
    if (hammer) {
      for (const cls of HAMMER_SWING_CLASSES) {
        hammer.classList.remove(cls);
      }
      hammer.style.animationDuration = '';
    }
  }

  function setBilletStage(stageEl, stageIndex) {
    if (!stageEl) return;
    const billet = stageEl.querySelector('.forge-billet');
    if (!billet) return;
    for (const cls of BILLET_STAGE_CLASSES) {
      billet.classList.remove(cls);
    }
    const idx = clamp(Number(stageIndex) || 0, 0, 2);
    billet.classList.add(`is-billet-${idx}`);
  }

  function syncSilhouetteInteractive(stageEl, enabled) {
    if (!stageEl) return;
    const silEl = stageEl.querySelector('.forge-silhouette');
    if (!silEl) return;
    if (enabled && activeSnapshot && activeSnapshot.item && !isPlaying && !isTakingOut) {
      const label = '点击取走' + typeLabelOf(activeSnapshot.type || activeSnapshot.item.type);
      silEl.classList.remove('is-taking');
      silEl.classList.add('is-interactive');
      silEl.setAttribute('role', 'button');
      silEl.setAttribute('tabindex', '0');
      silEl.setAttribute('title', label);
      silEl.setAttribute('aria-label', label);
    } else {
      silEl.classList.remove('is-interactive');
      silEl.removeAttribute('role');
      silEl.removeAttribute('tabindex');
      silEl.removeAttribute('title');
      silEl.removeAttribute('aria-label');
    }
  }

  function setSilhouette(stageEl, type, item, qualityColor) {
    if (!stageEl) return;
    const silSvg = stageEl.querySelector('.silhouette-svg');
    if (!silSvg) return;
    if (!item) {
      silSvg.innerHTML = '';
      stageEl.style.removeProperty('--equip-quality');
      stageEl.style.removeProperty('--forge-accent');
      return;
    }
    const color = qualityColorOf(item.quality, qualityColor);
    stageEl.style.setProperty('--equip-quality', color);
    stageEl.style.setProperty('--forge-accent', color);
    silSvg.innerHTML = getSilhouetteMarkup(item.type || type, item.name || '');
  }

  function clearCalloutsAndStamp(stageEl) {
    if (!stageEl) return;
    const stampEl = stageEl.querySelector('.forge-stamp');
    if (stampEl) {
      stampEl.classList.remove('is-pinned');
      stampEl.innerHTML = '';
      delete stampEl.dataset.stampText;
      delete stampEl.dataset.stampTheme;
    }
    const calloutsEl = stageEl.querySelector('.forge-callouts');
    if (calloutsEl) calloutsEl.innerHTML = '';
  }

  function classifyChangeText(text) {
    const s = String(text || '');
    if (s.includes('失去')) return 'is-skill-lost';
    if (s.includes('升级') || s.includes('新增') || s.includes('换为')) return 'is-skill-up';
    if (s.includes('下降')) return 'is-down';
    if (s.includes('提升')) return 'is-up';
    return 'is-up';
  }

  function renderRerollCallouts(stageEl, changes) {
    if (!stageEl) return;
    const calloutsEl = stageEl.querySelector('.forge-callouts');
    if (!calloutsEl) return;
    calloutsEl.innerHTML = '';
    const list = Array.isArray(changes) ? changes.filter((c) => c && String(c).trim()).slice(0, 3) : [];
    for (const line of list) {
      const node = document.createElement('div');
      node.className = 'forge-callout ' + classifyChangeText(line);
      node.textContent = String(line).trim();
      calloutsEl.appendChild(node);
    }
  }

  function setStampText(stageEl, text, theme) {
    if (!stageEl) return;
    const stampEl = stageEl.querySelector('.forge-stamp');
    if (!stampEl) return;
    const cleanText = text ? String(text).trim() : '';
    if (!cleanText) {
      stampEl.innerHTML = '';
      delete stampEl.dataset.stampText;
      delete stampEl.dataset.stampTheme;
      return;
    }
    const art = getArt();
    if (typeof art.renderCalligraphySVG === 'function') {
      try {
        stampEl.innerHTML = art.renderCalligraphySVG(cleanText, theme || '');
      } catch (_) {
        stampEl.textContent = cleanText;
      }
    } else {
      stampEl.textContent = cleanText;
    }
    stampEl.dataset.stampText = cleanText;
    stampEl.dataset.stampTheme = theme || '';
  }

  function triggerHammerSwing(stageEl, swingClass, durationSec) {
    const hammer = stageEl && stageEl.querySelector('.forge-hammer-wrap');
    if (!hammer) return;
    for (const cls of HAMMER_SWING_CLASSES) {
      hammer.classList.remove(cls);
    }
    hammer.style.animationDuration = durationSec ? `${durationSec}s` : '';
    void hammer.offsetWidth;
    hammer.classList.add(swingClass);
  }

  function applyIdleSnapshot(stageEl, snapshot, preserveOverlay, immediateFire, triggerBeamOnAppear) {
    if (!stageEl) return;
    const snap = snapshot || {};
    const prevItemId = activeSnapshot && activeSnapshot.item ? activeSnapshot.item.id : null;
    const item = snap.item || null;
    const failChance = Number.isFinite(Number(snap.failChance))
      ? Number(snap.failChance)
      : computeFailChance(snap.forgeCount);

    activeSnapshot = {
      type: snap.type || (item && item.type) || 'weapon',
      item,
      forgeCount: item ? Math.max(0, Number(snap.forgeCount != null ? snap.forgeCount : item.forge_count) || 0) : 0,
      failChance: item ? failChance : 0,
      qualityColor: item ? qualityColorOf(item.quality, snap.qualityColor) : null,
    };

    resetStageClasses(stageEl);
    setBilletStage(stageEl, 0);
    const silEl = stageEl.querySelector('.forge-silhouette');
    if (silEl) silEl.classList.remove('is-taking');

    if (!preserveOverlay) {
      clearCalloutsAndStamp(stageEl);
    }

    if (!item) {
      stageEl.classList.add('is-idle', 'is-heat-0');
      setSilhouette(stageEl, activeSnapshot.type, null, null);
      syncSilhouetteInteractive(stageEl, false);
      ambientHeat = 0;
      setFireState(0, 'normal', !!immediateFire);
      fadeOutBeam(!!immediateFire);
      if (!shouldKeepRunning()) {
        stopLoop();
        clearInlineGlows();
      }
    } else {
      const heat = heatLevelOf(item, activeSnapshot.failChance);
      const q = item.quality || 'common';
      stageEl.classList.add('is-holding', `is-quality-${q}`, `is-heat-${heat}`);
      setSilhouette(stageEl, activeSnapshot.type, item, activeSnapshot.qualityColor);
      syncSilhouetteInteractive(stageEl, true);
      ambientHeat = heat;
      setFireState(HEAT_FIRE_TARGETS[heat] || 0.38, 'normal', !!immediateFire);

      // 挂载或切换至已有装备槽位时展开降世光束；刚揭晓完毕转待机时无缝保持呼吸
      const switchedItem = item.id && prevItemId && item.id !== prevItemId;
      if (triggerBeamOnAppear || switchedItem || beamAlpha < 0.12) {
        triggerBeamAppear(q, prefersReducedMotion());
      } else {
        updateBeamQualitySteady(q);
      }
    }

    syncControlsUI(stageEl);
  }

  function detachListeners() {
    if (resizeObserver) {
      try { resizeObserver.disconnect(); } catch (_) {}
      resizeObserver = null;
    }
    if (windowResizeHandler) {
      global.removeEventListener('resize', windowResizeHandler);
      windowResizeHandler = null;
    }
    if (activeStage && stageClickHandler) {
      activeStage.removeEventListener('click', stageClickHandler);
      stageClickHandler = null;
    }
    if (silBoundEl) {
      if (silClickHandler) silBoundEl.removeEventListener('click', silClickHandler);
      if (silKeyHandler) silBoundEl.removeEventListener('keydown', silKeyHandler);
      silBoundEl = null;
      silClickHandler = null;
      silKeyHandler = null;
    }
    for (const pair of ctrlClickHandlers) {
      pair.el.removeEventListener('click', pair.fn);
    }
    ctrlClickHandlers = [];
  }

  /* ==========================================================================
   * 6. 公共 API：setPref / mount / playTakeOut / abort / playForge
   * ========================================================================== */

  function setPref(key, value) {
    const k = String(key || '').toLowerCase();
    const boolVal = !!value;
    if (k === 'muted') {
      writeBoolPref(PREF_KEY_MUTED, boolVal);
      callAudio('syncMute', boolVal);
    } else if (k === 'fast') {
      writeBoolPref(PREF_KEY_FAST, boolVal);
    } else {
      return getPrefs();
    }
    if (activeStage) {
      syncControlsUI(activeStage);
    }
    return getPrefs();
  }

  function abort() {
    runToken += 1;
    isPlaying = false;
    isTakingOut = false;
    skipRequested = false;
    activeSkipCallback = null;
    clearTimerSet(activeTimers);
    clearTimerSet(fadeTimers);
    stopLoop();
    callAudio('fadeOutContinuous');
    clearInlineGlows();
    fadeOutBeam(true);
    if (activeStage) {
      activeStage.classList.remove(
        'is-animating',
        'is-igniting',
        'is-hammering',
        'is-charging-3',
        'is-hit-1',
        'is-hit-2',
        'is-hit-3'
      );
      const hammer = activeStage.querySelector('.forge-hammer-wrap');
      if (hammer) {
        for (const cls of HAMMER_SWING_CLASSES) hammer.classList.remove(cls);
        hammer.style.animationDuration = '';
      }
      const silEl = activeStage.querySelector('.forge-silhouette');
      if (silEl) silEl.classList.remove('is-taking');
      setBilletStage(activeStage, 0);
    }
    clearAllParticles();
  }

  function mount(stageEl, snapshot, options) {
    if (!stageEl || typeof stageEl.querySelector !== 'function') return;

    if (options && typeof options === 'object' && Object.prototype.hasOwnProperty.call(options, 'onTakeItem')) {
      activeOnTakeItem = typeof options.onTakeItem === 'function' ? options.onTakeItem : null;
    }

    const alreadyMountedHere =
      stageEl === activeStage &&
      stageEl.dataset.forgeMounted === '1' &&
      !!stageEl.querySelector('.forge-scene') &&
      !!stageEl.querySelector('canvas.forge-fire-canvas') &&
      !!stageEl.querySelector('canvas.forge-beam-canvas') &&
      !!stageEl.querySelector('canvas.forge-particles');

    if (alreadyMountedHere) {
      if (!isPlaying && !isTakingOut) {
        applyIdleSnapshot(stageEl, snapshot, false, false, false);
        resizeCanvases();
      }
      return;
    }

    // 挂载新舞台容器：先中止旧任务与监听
    abort();
    detachListeners();

    activeStage = stageEl;
    stageEl.classList.add('forge-stage');
    stageEl.innerHTML = buildStageHTML();
    stageEl.dataset.forgeMounted = '1';
    callAudio('preload');

    activeSceneEl = stageEl.querySelector('.forge-scene');
    sceneW = 0;
    sceneH = 0;
    sceneDpr = 1;

    fireCanvas = stageEl.querySelector('canvas.forge-fire-canvas');
    fireCtx = fireCanvas ? fireCanvas.getContext('2d') : null;

    beamCanvas = stageEl.querySelector('canvas.forge-beam-canvas');
    beamCtx = beamCanvas ? beamCanvas.getContext('2d') : null;

    fxCanvas = stageEl.querySelector('canvas.forge-particles');
    fxCtx = fxCanvas ? fxCanvas.getContext('2d') : null;

    furnaceGlowEl = stageEl.querySelector('.furnace-glow');
    anvilTopGlowEl = stageEl.querySelector('.anvil-top-glow');

    // 绑定控制栏（stopPropagation 防止触发舞台跳过）
    const fastBtn = stageEl.querySelector('.forge-ctrl-btn[data-forge-ctrl="fast"]');
    if (fastBtn) {
      const onFastClick = function (event) {
        event.stopPropagation();
        event.preventDefault();
        unlockAudio();
        setPref('fast', !getPrefs().fast);
      };
      fastBtn.addEventListener('click', onFastClick);
      ctrlClickHandlers.push({ el: fastBtn, fn: onFastClick });
    }

    const muteBtn = stageEl.querySelector('.forge-ctrl-btn[data-forge-ctrl="mute"]');
    if (muteBtn) {
      const onMuteClick = function (event) {
        event.stopPropagation();
        event.preventDefault();
        const nextMuted = !getPrefs().muted;
        if (!nextMuted) unlockAudio();
        setPref('muted', nextMuted);
      };
      muteBtn.addEventListener('click', onMuteClick);
      ctrlClickHandlers.push({ el: muteBtn, fn: onMuteClick });
    }

    // 绑定铁砧装备点击/键盘取走交互
    const silEl = stageEl.querySelector('.forge-silhouette');
    if (silEl) {
      silBoundEl = silEl;
      const triggerTake = function (event) {
        if (isPlaying || isTakingOut) return;
        if (!silEl.classList.contains('is-interactive')) return;
        if (!activeSnapshot || !activeSnapshot.item) return;
        event.stopPropagation();
        event.preventDefault();
        unlockAudio();
        if (typeof activeOnTakeItem === 'function') {
          activeOnTakeItem(activeSnapshot);
        }
      };
      silClickHandler = triggerTake;
      silKeyHandler = function (event) {
        if (event.key === 'Enter' || event.key === ' ') {
          triggerTake(event);
        }
      };
      silEl.addEventListener('click', silClickHandler);
      silEl.addEventListener('keydown', silKeyHandler);
    }

    // 绑定舞台点击跳过
    stageClickHandler = function (event) {
      if (event.target && typeof event.target.closest === 'function') {
        if (event.target.closest('.forge-controls')) return;
        if (event.target.closest('.forge-silhouette.is-interactive')) return;
      }
      if (!isPlaying) return;
      skipRequested = true;
      if (typeof activeSkipCallback === 'function') {
        activeSkipCallback();
      }
    };
    stageEl.addEventListener('click', stageClickHandler);

    // 尺寸自适应（ResizeObserver 同时监听 stageEl 与 .forge-scene + window.resize 兜底）
    resizeCanvases();
    if (typeof global.ResizeObserver === 'function') {
      try {
        resizeObserver = new global.ResizeObserver(() => {
          resizeCanvases();
        });
        resizeObserver.observe(stageEl);
        if (activeSceneEl) resizeObserver.observe(activeSceneEl);
      } catch (_) {
        resizeObserver = null;
      }
    }
    windowResizeHandler = function () {
      resizeCanvases();
    };
    global.addEventListener('resize', windowResizeHandler);

    applyIdleSnapshot(stageEl, snapshot, false, true, true);
  }

  /* 取走入库微演出 */
  function playTakeOut(stageEl, onComplete) {
    const done = typeof onComplete === 'function' ? onComplete : function () {};
    if (isPlaying) return;
    if (!stageEl || stageEl !== activeStage) {
      done();
      return;
    }
    if (isTakingOut) return;

    isTakingOut = true;
    const myToken = runToken;
    clearTimerSet(fadeTimers);
    clearCalloutsAndStamp(stageEl);
    const silEl = stageEl.querySelector('.forge-silhouette');
    syncSilhouetteInteractive(stageEl, false);
    if (silEl) {
      silEl.classList.add('is-taking');
    }

    callAudio('playTakeItem');
    spawnTakeOutMotes(20);
    ambientHeat = 0;
    setFireState(0, 'normal', false);
    fadeOutBeam(false);

    const delayMs = prefersReducedMotion() ? 120 : 280;
    schedule(() => {
      isTakingOut = false;
      if (silEl) silEl.classList.remove('is-taking');
      applyIdleSnapshot(stageEl, {
        type: (activeSnapshot && activeSnapshot.type) || 'weapon',
        item: null,
        forgeCount: 0,
        failChance: 0,
      }, false, false, false);
      done();
    }, delayMs, myToken);
  }

  /* ==========================================================================
   * 7. 5 档光荣书法判词 + 2+3 锤锻造主流程状态机
   * ========================================================================== */

  function unwrapPayload(res) {
    if (!res || typeof res !== 'object') return null;
    if (res.body && typeof res.body === 'object') return res.body;
    return res;
  }

  function findItemById(items, targetId) {
    if (!items || !targetId) return null;
    if (Array.isArray(items)) {
      return items.find((entry) => entry && entry.id === targetId) || null;
    }
    return items[targetId] || null;
  }

  function resolveAfterItem(payload, type, outcome) {
    if (!payload || (outcome && outcome.kind === 'fail')) return null;
    const items = payload.items;
    if (items && outcome && outcome.item_id) {
      const hit = findItemById(items, outcome.item_id);
      if (hit) return hit;
    }
    const slotId = payload.forge_slots && payload.forge_slots[type];
    if (items && slotId) {
      const hit = findItemById(items, slotId);
      if (hit) return hit;
    }
    if (payload.item && typeof payload.item === 'object') return payload.item;
    return null;
  }

  /* 严格 5 档光荣 / 三国志战略版书法判词优先级解析 */
  function resolveRevealMeta(outcome, beforeItem, afterItem) {
    if (!outcome || outcome.kind === 'fail') {
      return {
        cls: 'is-reveal-fail',
        stamp: '',
        stampTheme: '',
        duration: 640,
        sound: 'fail',
        quality: 'common',
      };
    }

    const hadBefore = Boolean(beforeItem);
    const beforeHadSkill = Array.isArray(beforeItem && beforeItem.skills) && beforeItem.skills.length > 0;
    const afterHasSkill = Array.isArray(afterItem && afterItem.skills) && afterItem.skills.length > 0;
    const afterQ = (outcome && outcome.quality_after) || (afterItem && afterItem.quality) || 'common';
    const beforeQ = (outcome && outcome.quality_before) || (beforeItem && beforeItem.quality) || null;
    const isLegendary = afterQ === 'legendary';
    const isFirst = (outcome && outcome.kind === 'first') || !hadBefore;
    const isReroll = Boolean(outcome && outcome.kind === 'legendary_reroll');
    const changes = Array.isArray(outcome && outcome.changes) ? outcome.changes : [];
    const rerollSkillTrigger = isReroll && changes.some(
      (line) => typeof line === 'string' && line.includes('特技') && (line.includes('升级') || line.includes('新增'))
    );

    // 1. 首次即出带特技橙装 → 匠神赐福
    if (isFirst && isLegendary && afterHasSkill) {
      return {
        cls: 'is-reveal-legendary',
        stamp: '匠神赐福',
        stampTheme: 'jiangshen',
        duration: 760,
        sound: 'legendary',
        quality: afterQ,
      };
    }

    // 2. 非首次、原本无特技、进阶/重铸为带特技橙装 → 神兵降世
    if (!isFirst && !beforeHadSkill && isLegendary && afterHasSkill) {
      return {
        cls: 'is-reveal-legendary',
        stamp: '神兵降世',
        stampTheme: 'shenbing',
        duration: 760,
        sound: 'legendary',
        quality: afterQ,
      };
    }

    // 3. 橙装铸成（非珍品重铸）→ 珍品铸成
    if (isLegendary && !isReroll) {
      return {
        cls: 'is-reveal-legendary',
        stamp: '珍品铸成',
        stampTheme: 'zhenpin',
        duration: 700,
        sound: 'legendary',
        quality: afterQ,
      };
    }

    // 4. 非橙装觉醒特技，或橙装重铸升级/新增特技 → 特技觉醒
    if ((!isLegendary && afterHasSkill) || rerollSkillTrigger) {
      return {
        cls: isReroll ? 'is-reveal-reroll' : 'is-reveal-upgrade',
        stamp: '特技觉醒',
        stampTheme: 'teji',
        duration: 640,
        sound: isReroll ? 'reroll' : 'upgrade',
        quality: afterQ,
      };
    }

    // 5. 非橙装重铸品质提升 → 品质提升
    if (!isLegendary && outcome && outcome.kind === 'regen' && qualityRank(afterQ) > qualityRank(beforeQ)) {
      return {
        cls: 'is-reveal-upgrade',
        stamp: '品质提升',
        stampTheme: 'pinzhi',
        duration: 600,
        sound: 'upgrade',
        quality: afterQ,
      };
    }

    // 6. 常规兜底揭晓
    if (isReroll) {
      return {
        cls: 'is-reveal-reroll',
        stamp: '',
        stampTheme: '',
        duration: 580,
        sound: 'reroll',
        quality: afterQ,
      };
    }
    if (afterQ === 'superior') {
      return {
        cls: 'is-reveal-upgrade',
        stamp: '',
        stampTheme: '',
        duration: 560,
        sound: 'upgrade',
        quality: afterQ,
      };
    }
    return {
      cls: 'is-reveal-ok',
      stamp: '',
      stampTheme: '',
      duration: 480,
      sound: 'ok',
      quality: afterQ,
    };
  }

  /* 任一 5 档书法触发或首次锻出上品/珍品均激发史诗第 3 锤 */
  function shouldTriggerThirdHammer(outcome, beforeItem, afterItem) {
    if (!outcome || outcome.kind === 'fail') return false;
    const meta = resolveRevealMeta(outcome, beforeItem, afterItem);
    if (meta && meta.stamp) return true;
    const afterQ = (outcome && outcome.quality_after) || (afterItem && afterItem.quality) || 'common';
    if (outcome.kind === 'first') {
      return afterQ === 'legendary' || afterQ === 'superior';
    }
    return false;
  }

  function playRevealAudio(kind, quality) {
    if (kind === 'fail') callAudio('playRevealFail');
    else if (kind === 'legendary') callAudio('playRevealLegendary');
    else if (kind === 'upgrade') callAudio('playRevealUpgrade');
    else if (kind === 'reroll') callAudio('playRevealReroll');
    else callAudio('playRevealOk', quality);
  }

  function playForge(stageEl, beforeSnapshot, requestPromise, callbacks) {
    const cb = callbacks || {};
    const onReveal = typeof cb.onReveal === 'function' ? cb.onReveal : function () {};
    const onDone = typeof cb.onDone === 'function' ? cb.onDone : function () {};
    const onError = typeof cb.onError === 'function' ? cb.onError : function () {};

    if (!stageEl) {
      Promise.resolve(requestPromise)
        .then((res) => {
          if (!res || !res.ok) {
            onError((res && res.errorText) || '锻造失败');
            return;
          }
          const payload = unwrapPayload(res);
          onReveal(payload);
          onDone(payload);
        })
        .catch((err) => {
          onError((err && err.message) || '锻造失败');
        });
      return;
    }

    // 确保舞台已挂载
    if (
      stageEl !== activeStage ||
      stageEl.dataset.forgeMounted !== '1' ||
      !stageEl.querySelector('.forge-scene') ||
      !stageEl.querySelector('canvas.forge-fire-canvas') ||
      !stageEl.querySelector('canvas.forge-beam-canvas') ||
      !stageEl.querySelector('canvas.forge-particles')
    ) {
      mount(stageEl, beforeSnapshot);
    }

    // 清理上一轮演出与残留浮标
    abort();
    const myToken = runToken;
    isPlaying = true;
    skipRequested = false;
    syncSilhouetteInteractive(stageEl, false);
    fadeOutBeam(true);

    const beforeItem = (beforeSnapshot && beforeSnapshot.item) || null;
    const type = (beforeSnapshot && beforeSnapshot.type) || (beforeItem && beforeItem.type) || 'weapon';
    const beforeFailChance = Number.isFinite(Number(beforeSnapshot && beforeSnapshot.failChance))
      ? Number(beforeSnapshot.failChance)
      : computeFailChance(beforeSnapshot && beforeSnapshot.forgeCount);

    const fast = getPrefs().fast;
    const reduced = prefersReducedMotion();

    let settled = false;
    let failed = false;
    let errorMessage = '锻造失败';
    let payload = null;
    let outcome = null;
    let afterItem = null;
    let revealed = false;
    let finished = false;
    let waitingAfterStrike1 = false;
    let proceedAfterResponse = null;

    function finishToIdle(preserveOverlay) {
      if (myToken !== runToken || finished) return;
      finished = true;
      isPlaying = false;
      activeSkipCallback = null;
      clearTimerSet(activeTimers);

      const afterCount = outcome && Number.isFinite(Number(outcome.forge_count_after))
        ? Number(outcome.forge_count_after)
        : (afterItem ? Math.max(0, Number(afterItem.forge_count) || 0) : 0);
      const nextSnap = {
        type,
        item: afterItem,
        forgeCount: afterCount,
        failChance: afterItem ? computeFailChance(afterCount) : 0,
        qualityColor: afterItem ? qualityColorOf(afterItem.quality) : null,
      };

      const stampEl = stageEl.querySelector('.forge-stamp');
      const hasStamp = Boolean(
        preserveOverlay &&
        stampEl &&
        (stampEl.dataset.stampText || (stampEl.textContent && stampEl.textContent.trim()) || stampEl.childElementCount > 0)
      );
      applyIdleSnapshot(stageEl, nextSnap, preserveOverlay, false, false);
      if (hasStamp && stampEl) {
        stampEl.classList.add('is-pinned');
      }
      onDone(payload);

      if (preserveOverlay) {
        scheduleFade(() => {
          if (stampEl) stampEl.classList.remove('is-pinned');
        }, 1500, myToken);
        scheduleFade(() => {
          clearCalloutsAndStamp(stageEl);
        }, 2050, myToken);
      }
    }

    function abortWithError(msg) {
      if (myToken !== runToken || finished) return;
      finished = true;
      isPlaying = false;
      activeSkipCallback = null;
      clearTimerSet(activeTimers);
      clearTimerSet(fadeTimers);
      callAudio('fadeOutContinuous');
      clearAllParticles();
      applyIdleSnapshot(stageEl, beforeSnapshot, false, false, false);
      onError(msg || '锻造失败');
    }

    function enterReveal(isSkipped) {
      if (myToken !== runToken || revealed || finished) return;
      revealed = true;
      activeSkipCallback = null;
      clearTimerSet(activeTimers);
      callAudio('fadeOutContinuous');

      const meta = resolveRevealMeta(outcome, beforeItem, afterItem);
      const afterColor = afterItem ? qualityColorOf(afterItem.quality) : null;
      const afterRgb = afterColor ? hexToRgb(afterColor) : [245, 198, 92];
      const afterQ = (afterItem && afterItem.quality) || meta.quality || 'common';

      // 切换舞台至揭晓状态
      resetStageClasses(stageEl);
      clearCalloutsAndStamp(stageEl);
      syncSilhouetteInteractive(stageEl, false);
      stageEl.classList.add('is-animating', meta.cls);

      if (afterItem) {
        stageEl.classList.add(`is-quality-${afterQ}`);
        stageEl.classList.add(meta.cls === 'is-reveal-fail' ? 'is-heat-0' : 'is-heat-2');
        setSilhouette(stageEl, type, afterItem, afterColor);
      } else {
        // 损毁：先保留旧轮廓供裂纹与崩裂动画呈现，稍后回归空铁砧
        stageEl.classList.add('is-heat-0');
        if (beforeItem) {
          setSilhouette(stageEl, type, beforeItem, beforeSnapshot && beforeSnapshot.qualityColor);
        }
      }

      // 先回调刷新下方居中文字与新装备信息
      onReveal(payload);

      // 5 档书法判词与重铸浮标
      if (meta.stamp) {
        setStampText(stageEl, meta.stamp, meta.stampTheme);
      }
      if (meta.cls === 'is-reveal-reroll') {
        renderRerollCallouts(stageEl, outcome && outcome.changes);
      }

      const keepOverlay = !!meta.stamp || meta.cls === 'is-reveal-reroll';

      // 揭晓阶段炉火克制收束（衬托降世天光聚光束与象牙白器物）
      const revealFireTarget = afterQ === 'common'
        ? 0.55
        : (meta.cls === 'is-reveal-legendary' || meta.cls === 'is-reveal-reroll' ? 0.86 : 0.78);
      const revealFireTint = (meta.cls === 'is-reveal-legendary' || meta.cls === 'is-reveal-reroll')
        ? 'legendary'
        : 'normal';

      if (isSkipped) {
        callAudio('playSkipTap');
        if (meta.cls === 'is-reveal-fail') {
          setFireState(0, 'normal', true);
          fadeOutBeam(true);
          setSilhouette(stageEl, type, null, null);
        } else {
          setFireState(revealFireTarget, revealFireTint, false);
          triggerBeamAppear(afterQ, true);
          if (meta.cls === 'is-reveal-legendary' && !reduced) {
            spawnGoldFoils(14);
          }
        }
        schedule(() => finishToIdle(keepOverlay), 180, myToken);
        return;
      }

      playRevealAudio(meta.sound, meta.quality);

      // 降世天光扇形聚光束登场（损毁则熄灭）
      if (meta.cls === 'is-reveal-fail') {
        fadeOutBeam(false);
      } else {
        triggerBeamAppear(afterQ, reduced);
      }

      if (!reduced) {
        if (meta.cls === 'is-reveal-ok') {
          setFireState(revealFireTarget, 'normal', false);
          spawnSmokePuffs(7, false, false);
        } else if (meta.cls === 'is-reveal-upgrade') {
          setFireState(revealFireTarget, 'normal', false);
          pulseFire(0.18);
          spawnPerspectiveShockwave({ endRx: 132, lineWidth: 3.4, rgb: afterRgb, maxLife: 0.56 });
          spawnSparks(22, 1.0, afterColor);
          spawnSmokePuffs(5, false, false);
        } else if (meta.cls === 'is-reveal-legendary') {
          setFireState(revealFireTarget, 'legendary', false);
          pulseFire(0.24, 'legendary');
          spawnPerspectiveShockwave({ endRx: 156, lineWidth: 4.0, rgb: [255, 214, 98], maxLife: 0.65 });
          spawnPerspectiveShockwave({ startRx: 8, endRx: 108, lineWidth: 2.2, rgb: [255, 246, 198], maxLife: 0.50 });
          spawnGoldFoils(24);
          goldStreamLeft = 1.55;
          spawnSparks(30, 1.12, QUALITY_COLORS.legendary);
        } else if (meta.cls === 'is-reveal-reroll') {
          setFireState(revealFireTarget, 'legendary', false);
          spawnPerspectiveShockwave({ endRx: 118, lineWidth: 2.8, rgb: [255, 216, 108], maxLife: 0.50 });
          spawnGoldFoils(14);
          spawnSparks(18, 0.92, QUALITY_COLORS.legendary);
        } else if (meta.cls === 'is-reveal-fail') {
          // 损毁瞬间：炉膛赤红爆燃环 + 猛冲 1.45 后骤熄成灰黑浓烟
          const geo = getStageGeometry();
          setFireState(1.45, 'fail', true);
          pulseFire(0.45, 'fail');
          spawnPerspectiveShockwave({
            x: geo.furnaceCx,
            y: geo.furnaceY,
            startRx: 16,
            endRx: 138,
            scaleY: 0.55,
            lineWidth: 4.2,
            rgb: [255, 74, 38],
            maxLife: 0.42,
          });

          schedule(() => {
            setFireState(0, 'fail', false);
            fireIntensity = Math.min(fireIntensity, 0.55);
            spawnShatterFragments(22);
            spawnSmokePuffs(12, true, false);
            spawnSmokePuffs(8, true, true);
            spawnFurnaceSmoke(16, true);
          }, 125, myToken);

          schedule(() => {
            setSilhouette(stageEl, type, null, null);
          }, 420, myToken);
        }
      } else if (meta.cls === 'is-reveal-fail') {
        setFireState(0, 'normal', true);
        schedule(() => {
          setSilhouette(stageEl, type, null, null);
        }, 160, myToken);
      } else {
        setFireState(revealFireTarget, revealFireTint, true);
      }

      const holdMs = reduced ? 220 : (fast ? 260 : meta.duration);
      schedule(() => finishToIdle(keepOverlay), holdMs, myToken);
    }

    // 注册点击跳过
    activeSkipCallback = function () {
      if (myToken !== runToken || revealed || finished) return;
      if (settled) {
        if (failed) abortWithError(errorMessage);
        else enterReveal(true);
      }
    };

    // 监听后端请求结果
    Promise.resolve(requestPromise)
      .then((res) => {
        if (myToken !== runToken || finished) return;
        settled = true;
        if (!res || !res.ok) {
          failed = true;
          errorMessage = (res && res.errorText) || '锻造失败';
          abortWithError(errorMessage);
          return;
        }
        payload = unwrapPayload(res);
        outcome = (payload && (payload.outcome || payload.last_forge)) || {};
        afterItem = resolveAfterItem(payload, type, outcome);

        if (skipRequested) {
          enterReveal(true);
          return;
        }
        if (waitingAfterStrike1 && typeof proceedAfterResponse === 'function') {
          const fn = proceedAfterResponse;
          proceedAfterResponse = null;
          waitingAfterStrike1 = false;
          fn();
        }
      })
      .catch((err) => {
        if (myToken !== runToken || finished) return;
        settled = true;
        failed = true;
        errorMessage = (err && err.message) || '锻造失败';
        abortWithError(errorMessage);
      });

    /* ---------- 分支 A：减少动态偏好（温和降级） ---------- */
    if (reduced) {
      resetStageClasses(stageEl);
      clearCalloutsAndStamp(stageEl);
      setBilletStage(stageEl, 0);
      stageEl.classList.add('is-animating', 'is-igniting', 'is-heat-2');
      if (beforeItem) {
        stageEl.classList.add(`is-quality-${beforeItem.quality || 'common'}`);
        setSilhouette(stageEl, type, beforeItem, beforeSnapshot && beforeSnapshot.qualityColor);
      }
      setFireState(0.72, 'normal', true);
      callAudio('playBellows', 0.28);
      waitingAfterStrike1 = true;
      proceedAfterResponse = () => enterReveal(false);
      schedule(() => {
        if (settled) {
          if (failed) abortWithError(errorMessage);
          else enterReveal(false);
        }
      }, 180, myToken);
      return;
    }

    /* ---------- 分支 B：疾速模式（~360ms 单锤速锻） ---------- */
    if (fast) {
      resetStageClasses(stageEl);
      clearCalloutsAndStamp(stageEl);
      setBilletStage(stageEl, 0);
      stageEl.classList.add('is-animating', 'is-igniting', 'is-hammering', 'is-heat-3', 'is-fast');
      if (beforeItem) {
        stageEl.classList.add(`is-quality-${beforeItem.quality || 'common'}`);
        setSilhouette(stageEl, type, beforeItem, beforeSnapshot && beforeSnapshot.qualityColor);
      }
      setFireState(1.22, 'normal', false);
      pulseFire(0.28);
      triggerHammerSwing(stageEl, 'hammer-swing-1', 0.24);
      callAudio('playBellows', 0.25);

      schedule(() => {
        spawnHammerArc(1, null);
      }, 65, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-1');
        setBilletStage(stageEl, 2);
        pulseFire(0.34);
        callAudio('playHammerHit', 1);
        spawnStarFlare(1, null);
        spawnPerspectiveShockwave({ endRx: 102, lineWidth: 2.8, rgb: [255, 206, 108], maxLife: 0.34 });
        spawnSparks(22, 0.96, null);
      }, 120, myToken);

      schedule(() => {
        if (settled) {
          if (failed) abortWithError(errorMessage);
          else enterReveal(false);
        } else {
          waitingAfterStrike1 = true;
          proceedAfterResponse = () => enterReveal(false);
        }
      }, 240, myToken);
      return;
    }

    /* ---------- 分支 C：标准模式（2+3 锤 + 形变毛坯状态机） ---------- */
    resetStageClasses(stageEl);
    clearCalloutsAndStamp(stageEl);
    setBilletStage(stageEl, 0);
    stageEl.classList.add('is-animating', 'is-igniting', 'is-heat-2');
    if (beforeItem) {
      stageEl.classList.add(`is-quality-${beforeItem.quality || 'common'}`);
      setSilhouette(stageEl, type, beforeItem, beforeSnapshot && beforeSnapshot.qualityColor);
    } else {
      setSilhouette(stageEl, type, null, null);
    }
    if (beforeFailChance > 0.16) {
      stageEl.classList.remove('is-heat-2');
      stageEl.classList.add('is-heat-3');
    }

    setFireState(1.12, 'normal', false);
    pulseFire(0.26);
    callAudio('playBellows', 1.0);
    ensureLoop();

    function runSecondAndMaybeThird() {
      if (myToken !== runToken || revealed || finished) return;
      if (skipRequested) {
        enterReveal(true);
        return;
      }

      const willDoThird = shouldTriggerThirdHammer(outcome, beforeItem, afterItem);
      const isFail = outcome && outcome.kind === 'fail';

      // 第 2 锤（0.45s 挥落，撞击点 ~198ms）
      stageEl.classList.remove('is-hit-1');
      stageEl.classList.add('is-hammering', 'is-heat-3');
      setFireState(1.26, 'normal', false);
      triggerHammerSwing(stageEl, 'hammer-swing-2', 0.45);

      schedule(() => {
        spawnHammerArc(2, null);
      }, 138, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-2');
        setBilletStage(stageEl, 2);
        pulseFire(0.38);
        callAudio('playHammerHit', 2);
        spawnStarFlare(2, null);
        spawnPerspectiveShockwave({ endRx: 118, lineWidth: 3.2, rgb: [255, 198, 96], maxLife: 0.42 });
        spawnSparks(46, 1.22, null);

        if (isFail) {
          schedule(() => enterReveal(false), 105, myToken);
          return;
        }

        if (!willDoThird) {
          schedule(() => enterReveal(false), 210, myToken);
          return;
        }

        // 史诗第 3 锤：蓄势紫金光芒 → 终极开锋重锤
        schedule(() => {
          stageEl.classList.remove('is-hit-2');
          stageEl.classList.add('is-charging-3');
          const afterQ = (afterItem && afterItem.quality) || (outcome && outcome.quality_after);
          setFireState(1.34, afterQ === 'legendary' ? 'legendary' : 'charge', false);
          callAudio('playChargeHum', 0.22);

          schedule(() => {
            const burstColor = afterItem ? qualityColorOf(afterItem.quality) : QUALITY_COLORS.legendary;
            const burstRgb = hexToRgb(burstColor);
            stageEl.classList.remove('is-charging-3');
            stageEl.classList.add('is-hammering');
            triggerHammerSwing(stageEl, 'hammer-swing-3', 0.72);

            schedule(() => {
              spawnHammerArc(3, burstColor);
            }, 295, myToken);

            // 撞击点 ~355ms
            schedule(() => {
              stageEl.classList.add('is-hit-3');
              setFireState(1.35, afterQ === 'legendary' ? 'legendary' : 'charge', false);
              pulseFire(0.45);
              callAudio('playHammerHit', 3);
              spawnStarFlare(3, burstColor);
              spawnPerspectiveShockwave({ endRx: 158, lineWidth: 4.0, rgb: burstRgb, maxLife: 0.56 });
              spawnPerspectiveShockwave({ startRx: 10, endRx: 110, lineWidth: 2.2, rgb: [255, 248, 214], maxLife: 0.44 });
              spawnSparks(68, 1.46, burstColor);

              schedule(() => enterReveal(false), 280, myToken);
            }, 355, myToken);
          }, 150, myToken);
        }, 165, myToken);
      }, 198, myToken);
    }

    // 点火入坯（0–240ms）→ 第 1 锤（0.48s 挥落，撞击点 ~245ms）
    schedule(() => {
      stageEl.classList.remove('is-igniting');
      stageEl.classList.add('is-hammering', 'is-heat-3');
      setFireState(1.18, 'normal', false);
      triggerHammerSwing(stageEl, 'hammer-swing-1', 0.48);

      schedule(() => {
        spawnHammerArc(1, null);
      }, 185, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-1');
        setBilletStage(stageEl, 1);
        pulseFire(0.30);
        callAudio('playHammerHit', 1);
        spawnStarFlare(1, null);
        spawnPerspectiveShockwave({ endRx: 96, lineWidth: 2.6, rgb: [255, 212, 114], maxLife: 0.38 });
        spawnSparks(34, 1.04, null);
      }, 245, myToken);

      schedule(() => {
        if (settled) {
          if (failed) abortWithError(errorMessage);
          else runSecondAndMaybeThird();
        } else {
          // 请求尚未返回：维持高温躁动等待，绝不卡死
          waitingAfterStrike1 = true;
          proceedAfterResponse = runSecondAndMaybeThird;
        }
      }, 420, myToken);
    }, 240, myToken);
  }

  /* ==========================================================================
   * 8. 对外导出
   * ========================================================================== */

  global.ForgeFX = {
    unlockAudio,
    getPrefs,
    setPref,
    getSilhouetteKey,
    mount,
    playForge,
    playTakeOut,
    abort,
  };
})(window);
