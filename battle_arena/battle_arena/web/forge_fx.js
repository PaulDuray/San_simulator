/*
 * 《三国演武场》水墨玄铁古风锻造电影级特效与状态机模块 (ForgeFX)
 * 纯原生 ES6 · 零外部依赖 · 双画布协同（炉膛流体火焰 + 全舞台物理粒子与光效）
 * 依赖：window.ForgeArt、window.ForgeAudio（均做安全可选调用）
 * 暴露全局接口：window.ForgeFX
 */
(function (global) {
  'use strict';

  /* ==========================================================================
   * 1. 常量、配色与偏好持久化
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

  const HEAT_FIRE_TARGETS = [0, 0.28, 0.58, 0.85];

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
   * 3. 舞台 DOM 构建（严格匹配 styles.css 契约）
   * ========================================================================== */

  function buildStageHTML() {
    return (
      '<div class="forge-backdrop"></div>' +
      '<div class="forge-furnace">' +
        '<div class="furnace-glow"></div>' +
        artSvg('FURNACE_BACK_SVG') +
        '<canvas class="forge-fire-canvas" aria-hidden="true"></canvas>' +
        artSvg('FURNACE_FRONT_SVG') +
      '</div>' +
      '<div class="forge-beam"></div>' +
      '<div class="forge-magic-ring" aria-hidden="true"></div>' +
      '<div class="forge-shockwave"></div>' +
      '<div class="forge-anvil-wrap">' +
        artSvg('ANVIL_SVG') +
        '<div class="anvil-top-glow"></div>' +
        '<div class="forge-billet is-billet-0">' + artSvg('BILLET_SVG') + '</div>' +
        '<div class="forge-silhouette" data-forge-take>' +
          '<svg class="silhouette-svg" viewBox="0 0 180 112" preserveAspectRatio="xMidYMid meet" aria-hidden="true"></svg>' +
          '<div class="silhouette-sheen"></div>' +
          artSvg('RUNES_SVG') +
          artSvg('CRACKS_SVG') +
        '</div>' +
        '<div class="forge-impact-flash"></div>' +
      '</div>' +
      '<div class="forge-hammer-wrap">' + artSvg('HAMMER_SVG') + '</div>' +
      '<canvas class="forge-particles" aria-hidden="true"></canvas>' +
      '<div class="forge-stamp" aria-hidden="true"></div>' +
      '<div class="forge-callouts" aria-hidden="true"></div>' +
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
   * 4. 双画布电影级特效引擎（炉膛流体火焰 + 全舞台粒子/弧光/星芒/冲击波/碎渣）
   * ========================================================================== */

  let activeStage = null;
  let activeSnapshot = null;
  let activeOnTakeItem = null;

  // 前景全舞台画布
  let fxCanvas = null;
  let fxCtx = null;
  let fxW = 0;
  let fxH = 0;
  let fxDpr = 1;

  // 后景炉膛火焰画布
  let fireCanvas = null;
  let fireCtx = null;
  let fireW = 0;
  let fireH = 0;
  let fireDpr = 1;

  // 缓存光晕 DOM 引用以便火光呼吸同步
  let furnaceGlowEl = null;
  let anvilTopGlowEl = null;

  let resizeObserver = null;
  let windowResizeHandler = null;

  // 动画时钟与状态
  let rafId = 0;
  let lastFrameTs = 0;
  let elapsedSec = 0;

  // 火焰控制参数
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
  let fireBlobAcc = 0;
  let fireSparkAcc = 0;

  // 炉膛流体粒子池
  const fireBlobs = [];
  const fireSparks = [];
  const fireSmoke = [];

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
      fireBlobs.length > 0 ||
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
    fireBlobs.length = 0;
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
    if (fxCtx && fxW > 0 && fxH > 0) {
      fxCtx.clearRect(0, 0, fxW, fxH);
    }
    if (fireCtx && fireW > 0 && fireH > 0) {
      fireCtx.clearRect(0, 0, fireW, fireH);
    }
  }

  function resizeCanvases() {
    if (!activeStage) return;
    const dpr = clamp(global.devicePixelRatio || 1, 1, 2);

    if (fxCanvas) {
      const rect = activeStage.getBoundingClientRect();
      const w = Math.max(1, Math.round(rect.width));
      const h = Math.max(1, Math.round(rect.height));
      if (w !== fxW || h !== fxH || dpr !== fxDpr) {
        fxW = w;
        fxH = h;
        fxDpr = dpr;
        fxCanvas.width = Math.round(w * dpr);
        fxCanvas.height = Math.round(h * dpr);
        fxCtx = fxCanvas.getContext('2d');
        if (fxCtx) fxCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
    }

    if (fireCanvas) {
      let rect = fireCanvas.getBoundingClientRect();
      if (!rect || rect.width < 2 || rect.height < 2) {
        const fur = activeStage.querySelector('.forge-furnace');
        if (fur) rect = fur.getBoundingClientRect();
      }
      const w = Math.max(1, Math.round((rect && rect.width) || 180));
      const h = Math.max(1, Math.round((rect && rect.height) || 140));
      if (w !== fireW || h !== fireH || dpr !== fireDpr) {
        fireW = w;
        fireH = h;
        fireDpr = dpr;
        fireCanvas.width = Math.round(w * dpr);
        fireCanvas.height = Math.round(h * dpr);
        fireCtx = fireCanvas.getContext('2d');
        if (fireCtx) fireCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
    }
  }

  /* 精确读取舞台与铁砧/器物/炉膛实际像素坐标（适配 340/252/228/192px 全部视口） */
  function getStageGeometry() {
    const w = fxW || 360;
    const h = fxH || 240;
    const scale = clamp(h / 290, 0.56, 1.18);
    const geo = {
      w,
      h,
      scale,
      cx: w * 0.5,
      anvilTopY: h * 0.68,
      anvilLeftX: w * 0.5 - 64 * scale,
      anvilRightX: w * 0.5 + 64 * scale,
      floorY: h - Math.max(7, h * 0.042),
      silX: w * 0.5,
      silY: h * 0.45,
      silW: 120 * scale,
      silH: 76 * scale,
      furnaceCx: w * 0.5,
      furnaceY: h * 0.56,
      furnaceW: 120 * scale,
    };

    if (!activeStage || fxW <= 0 || fxH <= 0) return geo;
    try {
      const stageRect = activeStage.getBoundingClientRect();
      if (!stageRect || stageRect.width <= 0 || stageRect.height <= 0) return geo;

      const anvilWrap = activeStage.querySelector('.forge-anvil-wrap');
      const anvilSvg = anvilWrap && (anvilWrap.querySelector('.forge-anvil-svg') || anvilWrap.querySelector('.anvil-svg') || anvilWrap.querySelector(':scope > svg'));
      const billetEl = anvilWrap && anvilWrap.querySelector('.forge-billet');
      const silEl = anvilWrap && anvilWrap.querySelector('.forge-silhouette');
      const furEl = activeStage.querySelector('.forge-furnace');

      if (anvilWrap) {
        const wr = anvilWrap.getBoundingClientRect();
        geo.cx = wr.left - stageRect.left + wr.width * 0.5;
        geo.floorY = clamp(wr.bottom - stageRect.top - 2, h * 0.82, h - 4);
      }

      if (anvilSvg) {
        const ar = anvilSvg.getBoundingClientRect();
        if (ar.width > 4 && ar.height > 4) {
          geo.cx = ar.left - stageRect.left + ar.width * 0.5;
          geo.anvilTopY = ar.top - stageRect.top + ar.height * 0.24;
          geo.anvilLeftX = ar.left - stageRect.left + ar.width * 0.10;
          geo.anvilRightX = ar.left - stageRect.left + ar.width * 0.90;
          geo.floorY = clamp(ar.bottom - stageRect.top - 2, h * 0.82, h - 4);
        }
      } else if (anvilWrap) {
        const wr = anvilWrap.getBoundingClientRect();
        geo.anvilTopY = wr.bottom - stageRect.top - Math.max(36, wr.height * 0.38);
        geo.anvilLeftX = wr.left - stageRect.left + wr.width * 0.12;
        geo.anvilRightX = wr.left - stageRect.left + wr.width * 0.88;
      }

      // 若毛坯可见，以其底边作为最精准的击打落点高度参考
      if (billetEl) {
        const br = billetEl.getBoundingClientRect();
        if (br.width > 4 && br.height > 4) {
          const billetMidY = br.top - stageRect.top + br.height * 0.55;
          if (Math.abs(billetMidY - geo.anvilTopY) < 28) {
            geo.anvilTopY = billetMidY;
          }
        }
      }

      if (silEl) {
        const sr = silEl.getBoundingClientRect();
        if (sr.width > 4 && sr.height > 4) {
          geo.silX = sr.left - stageRect.left + sr.width * 0.5;
          geo.silY = sr.top - stageRect.top + sr.height * 0.5;
          geo.silW = sr.width;
          geo.silH = sr.height;
        }
      }

      if (furEl) {
        const fr = furEl.getBoundingClientRect();
        if (fr.width > 4 && fr.height > 4) {
          geo.furnaceCx = fr.left - stageRect.left + fr.width * 0.5;
          geo.furnaceY = fr.top - stageRect.top + fr.height * 0.58;
          geo.furnaceW = fr.width * 0.52;
        }
      }
    } catch (_) {
      // 维持 fallback
    }
    return geo;
  }

  /* ---------- 炉膛流体火焰驱动器 ---------- */

  function setFireState(intensity, tint, immediate) {
    targetFireIntensity = clamp(Number(intensity) || 0, 0, 1.6);
    if (tint && FIRE_PALETTES[tint]) {
      fireTint = tint;
    }
    if (immediate) {
      fireIntensity = targetFireIntensity;
      const pal = FIRE_PALETTES[fireTint] || FIRE_PALETTES.normal;
      firePaletteCur.base = pal.base.slice();
      firePaletteCur.mid = pal.mid.slice();
      firePaletteCur.core = pal.core.slice();
      firePaletteCur.spark = pal.spark.slice();
      firePaletteCur.glow = pal.glow.slice();
    }
    if (targetFireIntensity >= 0.02 || fireIntensity >= 0.02) {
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
    if (fireW <= 0 || fireH <= 0) resizeCanvases();
    const cx = fireW * 0.5;
    const baseY = fireH * 0.84;
    const span = fireW * 0.36;
    for (let i = 0; i < count; i += 1) {
      if (fireSmoke.length >= 38) fireSmoke.shift();
      fireSmoke.push({
        x: cx + (Math.random() - 0.5) * span,
        y: baseY - Math.random() * fireH * 0.18,
        vx: (Math.random() - 0.5) * (isHeavy ? 26 : 14),
        vy: -(24 + Math.random() * (isHeavy ? 52 : 28)),
        r: (isHeavy ? 10 : 7) + Math.random() * (isHeavy ? 14 : 9),
        grow: 18 + Math.random() * 20,
        life: 0,
        maxLife: (isHeavy ? 0.95 : 0.72) + Math.random() * 0.65,
        alpha: isHeavy ? 0.58 : 0.30,
        phase: Math.random() * Math.PI * 2,
      });
    }
    ensureLoop();
  }

  function stepAndDrawFire(dt, reduced) {
    if (!fireCtx || fireW <= 0 || fireH <= 0) return;

    // 平滑插值火焰强度与调色板
    const rate = targetFireIntensity > fireIntensity ? 7.5 : 3.6;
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

    const eff = clamp(fireIntensity + fireBurst, 0, 1.65);

    fireCtx.clearRect(0, 0, fireW, fireH);

    const cx = fireW * 0.5;
    const baseY = fireH * 0.92;
    const archW = fireW * 0.56;
    const archH = fireH * 0.76;

    // 火焰摇曳复合谐波
    const flicker = reduced
      ? 1.0
      : 0.90 + 0.065 * Math.sin(elapsedSec * 7.8) + 0.035 * Math.sin(elapsedSec * 17.3 + 1.4) + 0.02 * Math.cos(elapsedSec * 29.1);

    // 1. 生成流体火焰粒子与炉内火星
    if (eff > 0.03 && !reduced) {
      const spawnRate = 18 + eff * 44; // 每秒生成粒子数
      fireBlobAcc += dt * spawnRate;
      while (fireBlobAcc >= 1) {
        fireBlobAcc -= 1;
        if (fireBlobs.length < 88) {
          // 中心偏置随机分布
          const spread = (Math.random() + Math.random() - 1) * archW * (0.34 + eff * 0.1);
          const isCore = Math.abs(spread) < archW * 0.22 && Math.random() < 0.45;
          fireBlobs.push({
            x: cx + spread,
            y: baseY - Math.random() * fireH * 0.07,
            vx: -spread * 0.45 + (Math.random() - 0.5) * 18,
            vy: -(fireH * (0.38 + eff * 0.44) * (0.75 + Math.random() * 0.45)),
            r: (archW * (isCore ? 0.11 : 0.16)) * (0.68 + eff * 0.36) * (0.8 + Math.random() * 0.45),
            life: 0,
            maxLife: (0.34 + Math.random() * 0.34) * (0.72 + eff * 0.26),
            seed: Math.random() * Math.PI * 2,
            freq: 5 + Math.random() * 6,
            isCore,
          });
        }
      }

      const sparkRate = eff * 14;
      fireSparkAcc += dt * sparkRate;
      while (fireSparkAcc >= 1) {
        fireSparkAcc -= 1;
        if (fireSparks.length < 36) {
          fireSparks.push({
            x: cx + (Math.random() - 0.5) * archW * 0.65,
            y: baseY - Math.random() * fireH * 0.16,
            vx: (Math.random() - 0.5) * 26,
            vy: -(fireH * (0.55 + Math.random() * 0.65) * (0.6 + eff * 0.45)),
            size: 0.9 + Math.random() * 1.4,
            life: 0,
            maxLife: 0.38 + Math.random() * 0.52,
            seed: Math.random() * Math.PI * 2,
          });
        }
      }
    }

    // 2. 炉膛底部炭火暖光晕
    if (eff > 0.02) {
      const [gr, gg, gb] = firePaletteCur.glow;
      const bedR = archW * (0.58 + eff * 0.18);
      const bedGrad = fireCtx.createRadialGradient(cx, baseY, 2, cx, baseY - archH * 0.14, bedR);
      bedGrad.addColorStop(0, `rgba(${firePaletteCur.core[0]}, ${firePaletteCur.core[1]}, ${firePaletteCur.core[2]}, ${clamp(eff * 0.52 * flicker, 0, 0.82).toFixed(3)})`);
      bedGrad.addColorStop(0.45, `rgba(${gr}, ${gg}, ${gb}, ${clamp(eff * 0.36 * flicker, 0, 0.62).toFixed(3)})`);
      bedGrad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      fireCtx.fillStyle = bedGrad;
      fireCtx.beginPath();
      fireCtx.arc(cx, baseY - archH * 0.08, bedR, 0, Math.PI * 2);
      fireCtx.fill();
    }

    // 3. 多层加色流体火焰（底焰 + 摆动火舌 + 灼热内芯 + 流体火团）
    if (eff > 0.02 || fireBlobs.length > 0 || fireSparks.length > 0) {
      fireCtx.save();
      fireCtx.globalCompositeOperation = 'lighter';

      // 3a. 连续三层雕塑火舌（深赤红宽底焰 → 亮橘金摆动火舌 → 炽白灼热内芯）
      if (eff > 0.02) {
        const t = elapsedSec;
        const hScale = clamp(0.28 + eff * 0.64, 0.25, 1.15) * flicker;
        const sway1 = reduced ? 0 : Math.sin(t * 5.2) * archW * 0.09 + Math.sin(t * 11.4) * archW * 0.04;
        const sway2 = reduced ? 0 : Math.cos(t * 6.8 + 0.9) * archW * 0.08 + Math.sin(t * 14.2) * archW * 0.035;
        const sway3 = reduced ? 0 : Math.sin(t * 9.5 + 2.1) * archW * 0.05;

        drawFlameTongue(
          fireCtx, cx, baseY,
          archW * (0.44 + eff * 0.12), archH * hScale * 0.96,
          sway1, firePaletteCur.base, firePaletteCur.mid, clamp(0.46 * eff, 0, 0.72)
        );
        drawFlameTongue(
          fireCtx, cx - archW * 0.16, baseY + 2,
          archW * (0.25 + eff * 0.06), archH * hScale * 0.72,
          sway2 - archW * 0.05, firePaletteCur.base, firePaletteCur.mid, clamp(0.36 * eff, 0, 0.56)
        );
        drawFlameTongue(
          fireCtx, cx + archW * 0.16, baseY + 2,
          archW * (0.25 + eff * 0.06), archH * hScale * 0.75,
          -sway2 + archW * 0.04, firePaletteCur.base, firePaletteCur.mid, clamp(0.36 * eff, 0, 0.56)
        );
        drawFlameTongue(
          fireCtx, cx, baseY + 1,
          archW * (0.31 + eff * 0.08), archH * hScale * 0.78,
          sway2 * 0.85, firePaletteCur.mid, firePaletteCur.core, clamp(0.48 * eff, 0, 0.78)
        );
        drawFlameTongue(
          fireCtx, cx, baseY + 2,
          archW * (0.17 + eff * 0.05), archH * hScale * 0.48,
          sway3, firePaletteCur.core, [255, 255, 245], clamp(0.56 * eff, 0, 0.86)
        );
      }

      // 3b. 流体浮力火团
      for (let i = fireBlobs.length - 1; i >= 0; i -= 1) {
        const b = fireBlobs[i];
        b.life += dt;
        if (b.life >= b.maxLife) {
          fireBlobs.splice(i, 1);
          continue;
        }
        const p = b.life / b.maxLife;
        // 顶部自然对流向中轴聚拢 + 湍流摇曳
        const pullToCenter = (cx - b.x) * (1.2 + p * 1.8) * dt;
        const turb = Math.sin(b.life * b.freq + b.seed) * 26 * dt;
        b.vx += pullToCenter + turb;
        b.vx *= Math.pow(0.95, dt * 60);
        b.vy -= 36 * dt; // 浮力加速
        b.x += b.vx * dt;
        b.y += b.vy * dt;

        const rad = Math.max(1.5, b.r * (p < 0.25 ? (0.75 + p) : (1.0 - (p - 0.25) * 0.88)));
        const fade = Math.sin(Math.min(1, p) * Math.PI);
        const alpha = fade * (b.isCore ? 0.44 : 0.34) * clamp(eff + 0.25, 0.2, 1.25);

        let rgb;
        if (b.isCore && p < 0.38) {
          rgb = lerpRgb(firePaletteCur.core, firePaletteCur.mid, p / 0.38);
        } else if (p < 0.52) {
          rgb = lerpRgb(firePaletteCur.mid, firePaletteCur.base, p / 0.52);
        } else {
          rgb = firePaletteCur.base;
        }

        const grad = fireCtx.createRadialGradient(b.x, b.y, 0, b.x, b.y, rad);
        grad.addColorStop(0, `rgba(${rgb[0]}, ${rgb[1]}, ${rgb[2]}, ${clamp(alpha, 0, 0.72).toFixed(3)})`);
        grad.addColorStop(0.55, `rgba(${firePaletteCur.base[0]}, ${firePaletteCur.base[1]}, ${firePaletteCur.base[2]}, ${(alpha * 0.38).toFixed(3)})`);
        grad.addColorStop(1, 'rgba(0, 0, 0, 0)');
        fireCtx.fillStyle = grad;
        fireCtx.beginPath();
        fireCtx.arc(b.x, b.y, rad, 0, Math.PI * 2);
        fireCtx.fill();
      }

      // 3c. 炉内细碎上升火星
      const [sr, sg, sb] = firePaletteCur.spark;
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
        s.x += (s.vx + Math.sin(s.life * 8 + s.seed) * 18) * dt;
        s.y += s.vy * dt;
        const alpha = Math.sin(p * Math.PI) * 0.92;
        fireCtx.strokeStyle = `rgba(${sr}, ${sg}, ${sb}, ${alpha.toFixed(3)})`;
        fireCtx.lineWidth = s.size * (1 - p * 0.4);
        fireCtx.lineCap = 'round';
        fireCtx.beginPath();
        fireCtx.moveTo(px, py);
        fireCtx.lineTo(s.x, s.y);
        fireCtx.stroke();
      }

      fireCtx.restore();
    }

    // 4. 炉膛焦烟（损毁熄火时喷涌而出，正常混合压暗余烬）
    for (let i = fireSmoke.length - 1; i >= 0; i -= 1) {
      const m = fireSmoke[i];
      m.life += dt;
      if (m.life >= m.maxLife) {
        fireSmoke.splice(i, 1);
        continue;
      }
      const p = m.life / m.maxLife;
      m.x += (m.vx + Math.sin(m.life * 3 + m.phase) * 10) * dt;
      m.y += m.vy * dt;
      m.vx *= Math.pow(0.96, dt * 60);
      const r = m.r + m.grow * p;
      const alpha = m.alpha * (1 - p) * Math.min(1, p * 5);
      const g = fireCtx.createRadialGradient(m.x, m.y, 0, m.x, m.y, r);
      g.addColorStop(0, `rgba(42, 34, 32, ${alpha.toFixed(3)})`);
      g.addColorStop(0.55, `rgba(26, 22, 20, ${(alpha * 0.65).toFixed(3)})`);
      g.addColorStop(1, 'rgba(18, 15, 14, 0)');
      fireCtx.fillStyle = g;
      fireCtx.beginPath();
      fireCtx.arc(m.x, m.y, r, 0, Math.PI * 2);
      fireCtx.fill();
    }

    // 5. 动态漫反射光晕同步（.furnace-glow 与 .anvil-top-glow 真实呼吸摇曳）
    if (eff > 0.02) {
      const glowAlpha = clamp(0.16 + eff * 0.68 * flicker, 0, 1);
      if (furnaceGlowEl) {
        furnaceGlowEl.style.opacity = glowAlpha.toFixed(3);
      }
      if (anvilTopGlowEl) {
        const anvilAlpha = clamp(0.12 + eff * 0.62 * (0.92 + (flicker - 0.9) * 1.25), 0, 1);
        anvilTopGlowEl.style.opacity = anvilAlpha.toFixed(3);
      }
    } else if (fireIntensity < 0.02 && targetFireIntensity < 0.02) {
      clearInlineGlows();
    }
  }

  function drawFlameTongue(ctx, cx, baseY, halfW, height, sway, colorBottom, colorTop, alpha) {
    if (alpha <= 0.01 || height <= 2) return;
    const tipX = cx + sway;
    const tipY = baseY - height;
    const grad = ctx.createLinearGradient(cx, baseY, tipX, tipY);
    grad.addColorStop(0, `rgba(${colorBottom[0]}, ${colorBottom[1]}, ${colorBottom[2]}, ${alpha.toFixed(3)})`);
    grad.addColorStop(0.55, `rgba(${colorTop[0]}, ${colorTop[1]}, ${colorTop[2]}, ${(alpha * 0.78).toFixed(3)})`);
    grad.addColorStop(1, `rgba(${colorTop[0]}, ${colorTop[1]}, ${colorTop[2]}, 0)`);

    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(cx - halfW, baseY);
    ctx.bezierCurveTo(
      cx - halfW * 1.05, baseY - height * 0.42,
      tipX - halfW * 0.36, baseY - height * 0.72,
      tipX, tipY
    );
    ctx.bezierCurveTo(
      tipX + halfW * 0.36, baseY - height * 0.72,
      cx + halfW * 1.05, baseY - height * 0.42,
      cx + halfW, baseY
    );
    ctx.closePath();
    ctx.fill();
  }

  /* ---------- 前景粒子与电影光效生成器 ---------- */

  /* 挥锤弧形破风拖影（撞击前 ~60ms 启动，跨越撞击点渐隐） */
  function spawnHammerArc(strikeIndex, accentHex) {
    if (!activeStage || prefersReducedMotion()) return;
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const idx = clamp(Number(strikeIndex) || 1, 1, 3);
    const radius = (idx === 3 ? 114 : (idx === 2 ? 98 : 88)) * geo.scale;
    const pivotX = geo.cx + radius;
    const pivotY = geo.anvilTopY;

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
      startRad: -Math.PI * 0.50,  // 右上方举锤位
      endRad: -Math.PI * 0.99,    // 精准落于铁砧击打点 (cx, anvilTopY)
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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const idx = clamp(Number(strikeIndex) || 1, 1, 3);
    starFlares.push({
      x: geo.cx,
      y: geo.anvilTopY,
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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const o = opts || {};
    shockwaves.push({
      x: o.x != null ? o.x : geo.cx,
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

  /* 双层流星火花（大颗主火星长拖尾 + 细碎副星，砧面与石台双碰撞弹跳） */
  function spawnSparks(count, intensity, accentHex) {
    if (!activeStage || prefersReducedMotion()) return;
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const accentRgb = accentHex ? hexToRgb(accentHex) : null;
    const speedScale = clamp(geo.scale * 0.96, 0.65, 1.15);

    for (let i = 0; i < count; i += 1) {
      if (sparks.length >= 260) sparks.shift();
      const isMajor = Math.random() < 0.38;
      // 向上左右扇形爆射，偶有贴面平飞流星
      const angle = -Math.PI * (0.04 + Math.random() * 0.92);
      const baseSpeed = isMajor ? (150 + Math.random() * 270) : (90 + Math.random() * 210);
      const speed = baseSpeed * intensity * speedScale;
      const useAccent = accentRgb && Math.random() < (intensity > 1.2 ? 0.52 : 0.36);

      sparks.push({
        x: geo.cx + (Math.random() - 0.5) * 18 * geo.scale,
        y: geo.anvilTopY - 2 + (Math.random() - 0.5) * 3,
        vx: Math.cos(angle) * speed * (1.16 + Math.random() * 0.28),
        vy: Math.sin(angle) * speed * (0.86 + Math.random() * 0.36),
        life: 0,
        maxLife: (isMajor ? 0.46 : 0.30) + Math.random() * 0.42 + (intensity > 1.2 ? 0.14 : 0),
        size: (isMajor ? (1.85 + Math.random() * 1.45) : (1.0 + Math.random() * 0.95)) * clamp(geo.scale, 0.72, 1.1),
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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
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
        w: (2.2 + Math.random() * 3.8) * clamp(geo.scale, 0.75, 1.1),
        h: (1.6 + Math.random() * 2.6) * clamp(geo.scale, 0.75, 1.1),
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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const originX = fromFurnace ? geo.furnaceCx : geo.cx;
    const originY = fromFurnace ? geo.furnaceY : (geo.anvilTopY - 6);
    const spread = (fromFurnace ? geo.furnaceW * 0.7 : 54 * geo.scale);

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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const total = count || 22;
    const speedScale = clamp(geo.scale, 0.68, 1.15);

    for (let i = 0; i < total; i += 1) {
      const ang = -Math.PI * (0.04 + Math.random() * 0.92);
      const spd = (95 + Math.random() * 195) * speedScale;
      const sides = 4 + (i % 3); // 4~6 边不规则锋利碎块
      const radius = (3.4 + Math.random() * 4.8) * clamp(geo.scale, 0.72, 1.12);
      const pts = [];
      for (let s = 0; s < sides; s += 1) {
        const a = (s / sides) * Math.PI * 2 + (Math.random() - 0.5) * 0.42;
        const r = radius * (0.58 + Math.random() * 0.62);
        pts.push([Math.cos(a) * r, Math.sin(a) * r]);
      }

      fragments.push({
        x: geo.silX + (Math.random() - 0.5) * geo.silW * 0.46,
        y: geo.silY + (Math.random() - 0.5) * geo.silH * 0.38,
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
    if (fxW <= 0 || fxH <= 0) resizeCanvases();
    const geo = getStageGeometry();
    const total = count || 18;
    for (let i = 0; i < total; i += 1) {
      const a = (i / total) * Math.PI * 2 + (Math.random() - 0.5) * 0.35;
      const rx = geo.silW * (0.28 + Math.random() * 0.24);
      const ry = geo.silH * (0.22 + Math.random() * 0.24);
      takeMotes.push({
        x: geo.silX + Math.cos(a) * rx,
        y: geo.silY + Math.sin(a) * ry,
        vx: Math.cos(a) * (10 + Math.random() * 14),
        vy: -(24 + Math.random() * 32) * geo.scale,
        size: (1.3 + Math.random() * 1.9) * clamp(geo.scale, 0.78, 1.1),
        phase: Math.random() * Math.PI * 2,
        life: 0,
        maxLife: 0.42 + Math.random() * 0.34,
      });
    }
    ensureLoop();
  }

  /* 待机余烬火星 */
  function spawnAmbientEmber() {
    if (fxW <= 0 || fxH <= 0) return;
    const geo = getStageGeometry();
    embers.push({
      x: geo.furnaceCx + (Math.random() - 0.5) * geo.furnaceW * 0.78,
      y: geo.furnaceY + (Math.random() - 0.5) * 16 * geo.scale,
      vx: (Math.random() - 0.5) * 12,
      vy: -(16 + Math.random() * 20) * geo.scale,
      phase: Math.random() * Math.PI * 2,
      size: (1.0 + Math.random() * 1.4) * clamp(geo.scale, 0.75, 1.1),
      life: 0,
      maxLife: 1.5 + Math.random() * 1.2,
    });
  }

  /* ---------- 主渲染循环（双画布统一驱动 + 待机 0% 耗电停帧） ---------- */

  function shouldKeepRunning() {
    if (isPlaying || isTakingOut) return true;
    if (prefersReducedMotion()) return false;
    if (fireIntensity >= 0.02 || targetFireIntensity >= 0.02) return true;
    if (ambientHeat >= 1) return true;
    return hasLiveParticles();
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
    if (!fxCtx && !fireCtx) return;
    if (!shouldKeepRunning()) {
      // 无障碍降级且有微火时画一帧静态余温即可停帧
      if (prefersReducedMotion() && (fireIntensity >= 0.02 || targetFireIntensity >= 0.02)) {
        fireIntensity = targetFireIntensity;
        stepAndDrawFire(0.016, true);
      }
      return;
    }
    lastFrameTs = 0;
    rafId = requestAnimationFrame(tickFrame);
  }

  function tickFrame(ts) {
    rafId = 0;
    if (!activeStage) return;

    const dt = lastFrameTs ? clamp((ts - lastFrameTs) / 1000, 0.004, 0.05) : 0.016;
    lastFrameTs = ts;
    elapsedSec += dt;

    if (fxW <= 0 || fxH <= 0 || fireW <= 0 || fireH <= 0) {
      resizeCanvases();
    }

    const reduced = prefersReducedMotion();

    // A. 更新并绘制后景炉膛流体火焰 + 漫反射光晕同步
    stepAndDrawFire(dt, reduced);

    // B. 更新并绘制前景粒子与电影光效
    if (fxCtx && fxW > 0 && fxH > 0) {
      stepAndDrawForeground(dt, reduced);
    }

    if (shouldKeepRunning()) {
      rafId = requestAnimationFrame(tickFrame);
    } else {
      lastFrameTs = 0;
      clearInlineGlows();
    }
  }

  function stepAndDrawForeground(dt, reduced) {
    const ctx = fxCtx;
    ctx.clearRect(0, 0, fxW, fxH);

    const geo = getStageGeometry();
    const gravity = 820 * clamp(geo.scale, 0.72, 1.15);

    // 珍品出世缓升金箔流补充
    if (goldStreamLeft > 0 && !reduced) {
      goldStreamLeft -= dt;
      if (goldFoils.length < 56 && Math.random() < 0.56) {
        spawnGoldFoils(1);
      }
    }

    // 待机余烬（heat-2/3 间歇飘起温润火星）
    if (!isPlaying && !reduced && ambientHeat >= 2) {
      const cap = ambientHeat === 3 ? 10 : 5;
      const rate = ambientHeat === 3 ? 2.6 : 1.15;
      ambientEmberAcc += dt * rate;
      if (ambientEmberAcc >= 1 && embers.length < cap) {
        ambientEmberAcc -= 1;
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

    // 2. 贴合透视压扁的椭圆冲击波（加色）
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

        // 柔和外光环
        ctx.strokeStyle = `rgba(${r}, ${g}, ${b}, ${(alpha * 0.42).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.2, sw.lineWidth * 2.8 * (1 - t * 0.5));
        ctx.beginPath();
        ctx.ellipse(sw.x, sw.y, rx, ry, 0, 0, Math.PI * 2);
        ctx.stroke();

        // 锐利炽白内环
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
        // 头部快速扫至铁砧，尾部随后追上收束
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
          // 越靠近刀尖（u=1）弧光越厚亮，尾端渐收成尖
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

        // 锐利外沿亮弧线
        ctx.strokeStyle = `rgba(${ir}, ${ig}, ${ib}, ${(alpha * 0.88).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.2, arc.width * 0.14);
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.arc(arc.pivotX, arc.pivotY, arc.radius + arc.width * 0.12, aHead, aTail, false);
        ctx.stroke();
      }
      ctx.restore();
    }

    // 4. 损毁立体崩裂残渣（亮边暗面立体明暗 + 砧面/地面双弹跳 + 熔岩冷却）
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

      // 砧面弹跳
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
      // 石台地面弹跳与滚落
      if (f.vy > 0 && f.y >= geo.floorY && f.floorBounces < 2) {
        f.y = geo.floorY;
        f.vy = -f.vy * 0.28;
        f.vx *= 0.68;
        f.vRot *= 0.62;
        f.floorBounces += 1;
      }

      // 温度冷却曲线：炽白(0) → 熔岩红(0.32) → 焦黑(1.0)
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

      // 暗面主体
      ctx.fillStyle = `rgba(${bodyRgb[0]}, ${bodyRgb[1]}, ${bodyRgb[2]}, ${alpha.toFixed(3)})`;
      ctx.beginPath();
      for (let k = 0; k < f.pts.length; k += 1) {
        if (k === 0) ctx.moveTo(f.pts[k][0], f.pts[k][1]);
        else ctx.lineTo(f.pts[k][0], f.pts[k][1]);
      }
      ctx.closePath();
      ctx.fill();

      // 立体背光暗角半面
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

      // 炽热亮边高光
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

    // 8. 双层流星火花（外层柔光尾焰 + 内层炽白锐利核心，砧面+地面双弹跳）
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

        // 速度拉伸拖尾（大颗主火星拥有更长流星尾迹）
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

        // 外层柔和尾焰
        ctx.strokeStyle = `rgba(${or}, ${og}, ${ob}, ${(alpha * 0.58).toFixed(3)})`;
        ctx.lineWidth = Math.max(1.4, p.size * (p.isMajor ? 2.6 : 2.1) * (1 - t * 0.4));
        ctx.beginPath();
        ctx.moveTo(tailX, tailY);
        ctx.lineTo(p.x, p.y);
        ctx.stroke();

        // 内层炽白锐利核心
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

        // 中心炽白光核
        const cg = ctx.createRadialGradient(sf.x, sf.y, 0, sf.x, sf.y, sf.coreR * 1.9);
        cg.addColorStop(0, `rgba(255, 255, 252, ${alpha.toFixed(3)})`);
        cg.addColorStop(0.38, `rgba(${r}, ${g}, ${b}, ${(alpha * 0.78).toFixed(3)})`);
        cg.addColorStop(1, 'rgba(0, 0, 0, 0)');
        ctx.fillStyle = cg;
        ctx.beginPath();
        ctx.arc(sf.x, sf.y, sf.coreR * 1.9, 0, Math.PI * 2);
        ctx.fill();

        // 四向锐利菱形光针
        drawStarNeedle(ctx, sf.x, sf.y, rx, sf.coreR * 0.24, 0, alpha, [255, 252, 236]);
        drawStarNeedle(ctx, sf.x, sf.y, ry, sf.coreR * 0.22, Math.PI * 0.5, alpha * 0.92, [255, 252, 236]);

        // 第 3 锤追加斜向细芒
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
   * 5. DOM 状态同步、毛坯形变与点击取走交互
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
      stampEl.textContent = '';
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

  function setStampText(stageEl, text) {
    if (!stageEl) return;
    const stampEl = stageEl.querySelector('.forge-stamp');
    if (stampEl) stampEl.textContent = text || '';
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

  function applyIdleSnapshot(stageEl, snapshot, preserveOverlay, immediateFire) {
    if (!stageEl) return;
    const snap = snapshot || {};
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
      if (!shouldKeepRunning()) {
        stopLoop();
        clearInlineGlows();
      }
    } else {
      const heat = heatLevelOf(item, activeSnapshot.failChance);
      stageEl.classList.add('is-holding', `is-quality-${item.quality || 'common'}`, `is-heat-${heat}`);
      setSilhouette(stageEl, activeSnapshot.type, item, activeSnapshot.qualityColor);
      syncSilhouetteInteractive(stageEl, true);
      ambientHeat = heat;
      setFireState(HEAT_FIRE_TARGETS[heat] || 0.28, 'normal', !!immediateFire);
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
      !!stageEl.querySelector('.forge-furnace') &&
      !!stageEl.querySelector('canvas.forge-fire-canvas');

    if (alreadyMountedHere) {
      if (!isPlaying && !isTakingOut) {
        applyIdleSnapshot(stageEl, snapshot, false, false);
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

    fxCanvas = stageEl.querySelector('canvas.forge-particles');
    fxCtx = fxCanvas ? fxCanvas.getContext('2d') : null;
    fxW = 0;
    fxH = 0;
    fxDpr = 1;

    fireCanvas = stageEl.querySelector('canvas.forge-fire-canvas');
    fireCtx = fireCanvas ? fireCanvas.getContext('2d') : null;
    fireW = 0;
    fireH = 0;
    fireDpr = 1;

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

    // 尺寸自适应（ResizeObserver 监听舞台与锻炉 + fallback window.resize）
    resizeCanvases();
    if (typeof global.ResizeObserver === 'function') {
      try {
        resizeObserver = new global.ResizeObserver(() => {
          resizeCanvases();
        });
        resizeObserver.observe(stageEl);
        const furEl = stageEl.querySelector('.forge-furnace');
        if (furEl) resizeObserver.observe(furEl);
      } catch (_) {
        resizeObserver = null;
      }
    }
    windowResizeHandler = function () {
      resizeCanvases();
    };
    global.addEventListener('resize', windowResizeHandler);

    applyIdleSnapshot(stageEl, snapshot, false, true);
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

    const delayMs = prefersReducedMotion() ? 120 : 280;
    schedule(() => {
      isTakingOut = false;
      if (silEl) silEl.classList.remove('is-taking');
      applyIdleSnapshot(stageEl, {
        type: (activeSnapshot && activeSnapshot.type) || 'weapon',
        item: null,
        forgeCount: 0,
        failChance: 0,
      }, false, false);
      done();
    }, delayMs, myToken);
  }

  /* ==========================================================================
   * 7. 2+3 锤锻造主流程状态机
   * ========================================================================== */

  function shouldTriggerThirdHammer(outcome) {
    if (!outcome || outcome.kind === 'fail') return false;
    if (outcome.kind === 'first') {
      return outcome.quality_after === 'legendary' || outcome.quality_after === 'superior';
    }
    if (outcome.kind === 'regen') {
      return qualityRank(outcome.quality_after) > qualityRank(outcome.quality_before);
    }
    if (outcome.kind === 'legendary_reroll') {
      const changes = Array.isArray(outcome.changes) ? outcome.changes : [];
      return changes.some((line) => typeof line === 'string' && (line.includes('升级') || line.includes('新增')));
    }
    return false;
  }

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

  function resolveRevealMeta(outcome, afterItem) {
    if (!outcome || outcome.kind === 'fail') {
      return { cls: 'is-reveal-fail', stamp: '', duration: 640, sound: 'fail', quality: 'common' };
    }
    const afterQ = outcome.quality_after || (afterItem && afterItem.quality) || 'common';
    if (outcome.kind === 'legendary_reroll') {
      return { cls: 'is-reveal-reroll', stamp: '', duration: 580, sound: 'reroll', quality: afterQ };
    }
    if (afterQ === 'legendary') {
      return { cls: 'is-reveal-legendary', stamp: '珍品', duration: 640, sound: 'legendary', quality: afterQ };
    }
    if (outcome.kind === 'regen' && qualityRank(afterQ) > qualityRank(outcome.quality_before)) {
      return { cls: 'is-reveal-upgrade', stamp: '破境', duration: 560, sound: 'upgrade', quality: afterQ };
    }
    if (afterQ === 'superior') {
      return { cls: 'is-reveal-upgrade', stamp: '上品', duration: 560, sound: 'upgrade', quality: afterQ };
    }
    return { cls: 'is-reveal-ok', stamp: '', duration: 480, sound: 'ok', quality: afterQ };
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
      !stageEl.querySelector('.forge-furnace') ||
      !stageEl.querySelector('canvas.forge-fire-canvas')
    ) {
      mount(stageEl, beforeSnapshot);
    }

    // 清理上一轮演出与残留浮标
    abort();
    const myToken = runToken;
    isPlaying = true;
    skipRequested = false;
    syncSilhouetteInteractive(stageEl, false);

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
      const hasStamp = Boolean(preserveOverlay && stampEl && stampEl.textContent);
      applyIdleSnapshot(stageEl, nextSnap, preserveOverlay, false);
      if (hasStamp && stampEl) {
        stampEl.classList.add('is-pinned');
      }
      onDone(payload);

      if (preserveOverlay) {
        scheduleFade(() => {
          if (stampEl) stampEl.classList.remove('is-pinned');
        }, 1300, myToken);
        scheduleFade(() => {
          clearCalloutsAndStamp(stageEl);
        }, 1800, myToken);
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
      applyIdleSnapshot(stageEl, beforeSnapshot, false, false);
      onError(msg || '锻造失败');
    }

    function enterReveal(isSkipped) {
      if (myToken !== runToken || revealed || finished) return;
      revealed = true;
      activeSkipCallback = null;
      clearTimerSet(activeTimers);
      callAudio('fadeOutContinuous');

      const meta = resolveRevealMeta(outcome, afterItem);
      const afterColor = afterItem ? qualityColorOf(afterItem.quality) : null;
      const afterRgb = afterColor ? hexToRgb(afterColor) : [245, 198, 92];

      // 切换舞台至揭晓状态
      resetStageClasses(stageEl);
      clearCalloutsAndStamp(stageEl);
      syncSilhouetteInteractive(stageEl, false);
      stageEl.classList.add('is-animating', meta.cls);

      if (afterItem) {
        stageEl.classList.add(`is-quality-${afterItem.quality || 'common'}`);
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

      // 印章与浮标
      if (meta.stamp) {
        setStampText(stageEl, meta.stamp);
      }
      if (meta.cls === 'is-reveal-reroll') {
        renderRerollCallouts(stageEl, outcome && outcome.changes);
      }

      const keepOverlay = !!meta.stamp || meta.cls === 'is-reveal-reroll';

      if (isSkipped) {
        callAudio('playSkipTap');
        if (meta.cls === 'is-reveal-fail') {
          setFireState(0, 'normal', true);
          setSilhouette(stageEl, type, null, null);
        } else if (meta.cls === 'is-reveal-legendary') {
          setFireState(1.1, 'legendary', false);
          if (!reduced) spawnGoldFoils(14);
        } else {
          setFireState(0.58, 'normal', false);
        }
        schedule(() => finishToIdle(keepOverlay), 160, myToken);
        return;
      }

      playRevealAudio(meta.sound, meta.quality);

      if (!reduced) {
        if (meta.cls === 'is-reveal-ok') {
          setFireState(0.55, 'normal', false);
          spawnSmokePuffs(7, false, false);
        } else if (meta.cls === 'is-reveal-upgrade') {
          setFireState(0.95, 'normal', false);
          pulseFire(0.25);
          spawnPerspectiveShockwave({ endRx: 132, lineWidth: 3.4, rgb: afterRgb, maxLife: 0.56 });
          spawnSparks(22, 1.0, afterColor);
          spawnSmokePuffs(5, false, false);
        } else if (meta.cls === 'is-reveal-legendary') {
          setFireState(1.38, 'legendary', false);
          pulseFire(0.32, 'legendary');
          spawnPerspectiveShockwave({ endRx: 156, lineWidth: 4.0, rgb: [255, 214, 98], maxLife: 0.65 });
          spawnPerspectiveShockwave({ startRx: 8, endRx: 108, lineWidth: 2.2, rgb: [255, 246, 198], maxLife: 0.50 });
          spawnGoldFoils(24);
          goldStreamLeft = 1.55;
          spawnSparks(30, 1.12, QUALITY_COLORS.legendary);
        } else if (meta.cls === 'is-reveal-reroll') {
          setFireState(1.08, 'legendary', false);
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
            // 22 块立体崩裂残渣 + 浓黑焦烟 + 炉膛骤熄喷烟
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
      }

      const holdMs = reduced ? 200 : (fast ? 180 : meta.duration);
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
      setFireState(0.58, 'normal', true);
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
      setFireState(1.15, 'normal', false);
      pulseFire(0.25);
      triggerHammerSwing(stageEl, 'hammer-swing-1', 0.24);
      callAudio('playBellows', 0.25);

      schedule(() => {
        spawnHammerArc(1, null);
      }, 65, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-1');
        setBilletStage(stageEl, 2);
        pulseFire(0.32);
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

    setFireState(1.05, 'normal', false);
    pulseFire(0.24);
    callAudio('playBellows', 1.0);
    ensureLoop();

    function runSecondAndMaybeThird() {
      if (myToken !== runToken || revealed || finished) return;
      if (skipRequested) {
        enterReveal(true);
        return;
      }

      const willDoThird = shouldTriggerThirdHammer(outcome);
      const isFail = outcome && outcome.kind === 'fail';

      // 第 2 锤（0.45s 挥落，撞击点 ~198ms）
      stageEl.classList.remove('is-hit-1');
      stageEl.classList.add('is-hammering', 'is-heat-3');
      setFireState(1.22, 'normal', false);
      triggerHammerSwing(stageEl, 'hammer-swing-2', 0.45);

      // 撞击前 ~60ms 启动挥锤弧光拖影
      schedule(() => {
        spawnHammerArc(2, null);
      }, 138, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-2');
        setBilletStage(stageEl, 2); // 拉长出锋！
        pulseFire(0.36);
        callAudio('playHammerHit', 2);
        spawnStarFlare(2, null);
        spawnPerspectiveShockwave({ endRx: 118, lineWidth: 3.2, rgb: [255, 198, 96], maxLife: 0.42 });
        spawnSparks(46, 1.22, null);

        // 损毁：直接切入爆燃碎裂揭晓
        if (isFail) {
          schedule(() => enterReveal(false), 105, myToken);
          return;
        }

        // 无第 3 锤：短暂收束后揭晓
        if (!willDoThird) {
          schedule(() => enterReveal(false), 210, myToken);
          return;
        }

        // 彩蛋第 3 锤：蓄势紫金光芒 → 终极开锋重锤
        schedule(() => {
          stageEl.classList.remove('is-hit-2');
          stageEl.classList.add('is-charging-3');
          const afterQ = (afterItem && afterItem.quality) || (outcome && outcome.quality_after);
          setFireState(1.38, afterQ === 'legendary' ? 'legendary' : 'charge', false);
          callAudio('playChargeHum', 0.22);

          schedule(() => {
            const burstColor = afterItem ? qualityColorOf(afterItem.quality) : QUALITY_COLORS.legendary;
            const burstRgb = hexToRgb(burstColor);
            stageEl.classList.remove('is-charging-3');
            stageEl.classList.add('is-hammering');
            triggerHammerSwing(stageEl, 'hammer-swing-3', 0.72);

            // 撞击前 ~60ms 启动炽金紫光弧形拖影
            schedule(() => {
              spawnHammerArc(3, burstColor);
            }, 295, myToken);

            // 撞击点 ~355ms
            schedule(() => {
              stageEl.classList.add('is-hit-3');
              setFireState(1.45, afterQ === 'legendary' ? 'legendary' : 'charge', false);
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
      setFireState(1.15, 'normal', false);
      triggerHammerSwing(stageEl, 'hammer-swing-1', 0.48);

      // 撞击前 ~60ms 启动挥锤弧光拖影
      schedule(() => {
        spawnHammerArc(1, null);
      }, 185, myToken);

      schedule(() => {
        stageEl.classList.add('is-hit-1');
        setBilletStage(stageEl, 1); // 砸扁延展！
        pulseFire(0.28);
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
