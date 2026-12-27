/*
 * forge_audio.js — 国风锻造「真实采样 + Web Audio 混音增强」双轨声学引擎
 * 结合真实铁砧打铁与断裂崩碎采样（web/sfx/*.mp3）与物理建模合成，
 * 离线解码失败或无网络环境自动无损回退纯 Web Audio 合成；完全独立于页面背景音乐。
 * 导出全局对象: window.ForgeAudio
 */
(function (root) {
    'use strict';

    const MASTER_GAIN = 0.42;
    const ANVIL_MODES = [1.0, 1.49, 2.08, 2.74, 3.43, 4.29, 5.18, 6.12];
    const JADE_MODES = [1.0, 2.0, 2.756, 4.02, 5.404];
    const BIANZHONG_MODES = [1.0, 2.0, 2.41, 3.01, 4.16];

    const SAMPLE_URLS = {
        hit1: '/sfx/anvil_hit_1.mp3',
        hit2: '/sfx/anvil_hit_2.mp3',
        hit3: '/sfx/anvil_hit_3.mp3',
        breakSfx: '/sfx/forge_break.mp3'
    };

    const rawSampleBytes = {};
    const sampleFetchStarted = {};
    const decodedSamples = {};
    const sampleDecoding = {};
    let lastHit1Variant = 0;

    let ctx = null;
    let preBus = null;
    let masterHPF = null;
    let masterGain = null;
    let compressor = null;
    let reverbSend = null;
    let reverbConvolver = null;
    let reverbReturn = null;

    let whiteNoiseBuf = null;
    let pinkNoiseBuf = null;
    let warmClipCurve = null;

    let isMuted = false;
    let unlockedOnce = false;
    let activeContinuous = [];

    function safeTry(fn) {
        try {
            return fn();
        } catch (_err) {
            return undefined;
        }
    }

    function getAudioContextCtor() {
        if (!root) return null;
        return root.AudioContext || root.webkitAudioContext || null;
    }

    function clamp(val, min, max) {
        const n = Number(val);
        if (!Number.isFinite(n)) return min;
        return Math.min(max, Math.max(min, n));
    }

    function safeDisconnect(node) {
        if (!node) return;
        safeTry(() => node.disconnect());
    }

    function safeStop(node, when) {
        if (!node || typeof node.stop !== 'function') return;
        safeTry(() => {
            if (typeof when === 'number' && Number.isFinite(when)) {
                node.stop(when);
            } else {
                node.stop();
            }
        });
    }

    function setParam(param, value, time) {
        if (!param) return;
        safeTry(() => {
            param.setValueAtTime(value, time);
        });
    }

    function expRamp(param, value, time) {
        if (!param) return;
        const safeVal = Math.max(0.0001, value);
        safeTry(() => {
            param.exponentialRampToValueAtTime(safeVal, time);
        });
    }

    function linRamp(param, value, time) {
        if (!param) return;
        safeTry(() => {
            param.linearRampToValueAtTime(value, time);
        });
    }

    function buildWhiteNoiseBuffer(audioCtx, durationSec) {
        const sr = audioCtx.sampleRate;
        const len = Math.max(1, Math.floor(sr * durationSec));
        const buf = audioCtx.createBuffer(2, len, sr);
        for (let ch = 0; ch < 2; ch++) {
            const data = buf.getChannelData(ch);
            for (let i = 0; i < len; i++) {
                data[i] = Math.random() * 2 - 1;
            }
        }
        return buf;
    }

    function buildPinkishNoiseBuffer(audioCtx, durationSec) {
        const sr = audioCtx.sampleRate;
        const len = Math.max(1, Math.floor(sr * durationSec));
        const buf = audioCtx.createBuffer(2, len, sr);
        for (let ch = 0; ch < 2; ch++) {
            const data = buf.getChannelData(ch);
            let b0 = 0, b1 = 0, b2 = 0;
            for (let i = 0; i < len; i++) {
                const white = Math.random() * 2 - 1;
                b0 = 0.99765 * b0 + white * 0.0990460;
                b1 = 0.96300 * b1 + white * 0.2965164;
                b2 = 0.57000 * b2 + white * 1.0526913;
                data[i] = Math.max(-1, Math.min(1, (b0 + b1 + b2 + white * 0.1848) * 0.16));
            }
        }
        return buf;
    }

    // 高通亮堂铁匠铺早期反射 + 短混响脉冲响应（滤除低频浑浊，保留清脆金铁空间感）
    function buildBrightSmithyIR(audioCtx) {
        const sr = audioCtx.sampleRate;
        const duration = 0.56;
        const len = Math.max(1, Math.floor(sr * duration));
        const buf = audioCtx.createBuffer(2, len, sr);

        // 铁匠铺石壁与木梁的离散早期反射（秒）
        const earlyTaps = [
            { t: 0.0085, gL: 0.52, gR: 0.34 },
            { t: 0.0165, gL: 0.31, gR: 0.48 },
            { t: 0.0255, gL: 0.38, gR: 0.27 },
            { t: 0.0375, gL: 0.22, gR: 0.31 },
            { t: 0.0520, gL: 0.18, gR: 0.20 }
        ];

        // 一阶高通系数（约 680Hz，彻底避免低频混响发闷）
        const rcHP = 1 / (2 * Math.PI * 680);
        const dt = 1 / sr;
        const alphaHP = rcHP / (rcHP + dt);
        // 轻度高频柔化低通系数（约 7200Hz）
        const rcLP = 1 / (2 * Math.PI * 7200);
        const alphaLP = dt / (rcLP + dt);

        for (let ch = 0; ch < 2; ch++) {
            const out = buf.getChannelData(ch);
            let prevX = 0;
            let prevHP = 0;
            let prevLP = 0;

            for (let i = 0; i < len; i++) {
                const t = i / sr;
                let sample = 0;
                if (t > 0.012) {
                    const env = Math.pow(1 - t / duration, 2.55) * Math.exp(-t * 5.2);
                    sample = (Math.random() * 2 - 1) * env * 0.46;
                }
                // 高通滤除闷低音
                const hp = alphaHP * (prevHP + sample - prevX);
                prevX = sample;
                prevHP = hp;
                // 柔化超高频刺耳毛刺
                const lp = prevLP + alphaLP * (hp - prevLP);
                prevLP = lp;
                out[i] = lp;
            }

            // 叠加清晰早期反射脉冲（带极短高通微脉冲）
            for (let k = 0; k < earlyTaps.length; k++) {
                const tap = earlyTaps[k];
                const idx = Math.floor(tap.t * sr);
                const g = (ch === 0 ? tap.gL : tap.gR) * 0.28;
                if (idx > 1 && idx + 2 < len) {
                    out[idx] += g;
                    out[idx + 1] -= g * 0.45;
                }
            }
        }
        return buf;
    }

    function buildWarmClipCurve() {
        const n = 1024;
        const curve = new Float32Array(n);
        const drive = 2.6;
        for (let i = 0; i < n; i++) {
            const x = (i * 2) / (n - 1) - 1;
            curve[i] = Math.tanh(x * drive) / Math.tanh(drive);
        }
        return curve;
    }

    function ensureContext() {
        if (ctx) return ctx;
        const AudioCtx = getAudioContextCtor();
        if (!AudioCtx) return null;

        return safeTry(() => {
            ctx = new AudioCtx();

            preBus = ctx.createGain();
            preBus.gain.value = 1.0;

            // 全局 55Hz 护航高通，消除次低频直流与手机扬声器噗声
            masterHPF = ctx.createBiquadFilter();
            masterHPF.type = 'highpass';
            masterHPF.frequency.value = 55;
            masterHPF.Q.value = 0.707;

            masterGain = ctx.createGain();
            masterGain.gain.value = isMuted ? 0 : MASTER_GAIN;

            // 软限幅压缩器，防止多声部叠加削波爆音
            compressor = ctx.createDynamicsCompressor();
            compressor.threshold.value = -7;
            compressor.knee.value = 12;
            compressor.ratio.value = 6.5;
            compressor.attack.value = 0.0025;
            compressor.release.value = 0.12;

            // 亮堂铁匠铺混响旁路
            reverbSend = ctx.createGain();
            reverbSend.gain.value = 1.0;

            reverbConvolver = ctx.createConvolver();
            reverbConvolver.normalize = true;
            reverbConvolver.buffer = buildBrightSmithyIR(ctx);

            reverbReturn = ctx.createGain();
            reverbReturn.gain.value = 0.62;

            reverbSend.connect(reverbConvolver);
            reverbConvolver.connect(reverbReturn);
            reverbReturn.connect(preBus);

            preBus.connect(masterHPF);
            masterHPF.connect(masterGain);
            masterGain.connect(compressor);
            compressor.connect(ctx.destination);

            whiteNoiseBuf = buildWhiteNoiseBuffer(ctx, 2.2);
            pinkNoiseBuf = buildPinkishNoiseBuffer(ctx, 2.2);
            warmClipCurve = buildWarmClipCurve();

            preload();
            decodeAllPending(ctx);

            return ctx;
        }) || null;
    }

    // -------------------------------------------------------------------------
    // 真实采样两阶段无阻塞预加载 + 亚毫秒自动起音对齐 (Zero-Lag Onset Detection)
    // -------------------------------------------------------------------------

    function detectOnsetOffset(audioBuf, thresholdRatio) {
        if (!audioBuf || !audioBuf.length || !audioBuf.sampleRate) return 0;
        const data = safeTry(() => audioBuf.getChannelData(0));
        if (!data || !data.length) return 0;
        let peak = 0;
        for (let i = 0; i < data.length; i++) {
            const a = Math.abs(data[i]);
            if (a > peak) peak = a;
        }
        if (peak < 0.001) return 0;
        const thresh = peak * (thresholdRatio || 0.08);
        let firstIdx = 0;
        for (let i = 0; i < data.length; i++) {
            if (Math.abs(data[i]) >= thresh) {
                firstIdx = i;
                break;
            }
        }
        // 回退 3ms 保留完整敲击瞬态
        const leadSamples = Math.floor(audioBuf.sampleRate * 0.003);
        const aligned = Math.max(0, firstIdx - leadSamples);
        return aligned / audioBuf.sampleRate;
    }

    function decodeSampleKey(audioCtx, key) {
        if (!audioCtx || decodedSamples[key] || sampleDecoding[key]) return;
        const raw = rawSampleBytes[key];
        if (!raw || typeof audioCtx.decodeAudioData !== 'function') return;
        sampleDecoding[key] = true;
        safeTry(() => {
            const copy = typeof raw.slice === 'function' ? raw.slice(0) : raw;
            const finish = (audioBuf) => {
                sampleDecoding[key] = false;
                if (audioBuf && audioBuf.duration > 0) {
                    const ratio = key === 'breakSfx' ? 0.06 : 0.09;
                    decodedSamples[key] = {
                        buffer: audioBuf,
                        onset: detectOnsetOffset(audioBuf, ratio)
                    };
                }
            };
            const fail = () => {
                sampleDecoding[key] = false;
            };
            const ret = audioCtx.decodeAudioData(copy, finish, fail);
            if (ret && typeof ret.then === 'function') {
                ret.then(finish, fail);
            }
        });
    }

    function decodeAllPending(audioCtx) {
        if (!audioCtx) return;
        const keys = Object.keys(SAMPLE_URLS);
        for (let i = 0; i < keys.length; i++) {
            decodeSampleKey(audioCtx, keys[i]);
        }
    }

    function preload() {
        safeTry(() => {
            if (!root || typeof root.fetch !== 'function') return;
            const keys = Object.keys(SAMPLE_URLS);
            for (let i = 0; i < keys.length; i++) {
                const key = keys[i];
                if (rawSampleBytes[key] || sampleFetchStarted[key]) continue;
                sampleFetchStarted[key] = true;
                const url = SAMPLE_URLS[key];
                safeTry(() => {
                    root.fetch(url)
                        .then((res) => {
                            if (!res || !res.ok) throw new Error('HTTP ' + (res && res.status));
                            return res.arrayBuffer();
                        })
                        .then((buf) => {
                            if (buf && buf.byteLength > 0) {
                                rawSampleBytes[key] = buf;
                                if (ctx) decodeSampleKey(ctx, key);
                            }
                        })
                        .catch(() => {
                            // 静默回退纯 Web Audio 合成
                        });
                });
            }
            if (ctx) decodeAllPending(ctx);
        });
    }

    function playDecodedSample(audioCtx, key, opts) {
        const entry = decodedSamples[key];
        if (!entry || !entry.buffer) return false;
        const o = opts || {};
        const now = o.when != null ? o.when : (audioCtx.currentTime + 0.002);
        const rate = clamp(o.rate != null ? o.rate : 1.0, 0.5, 2.5);
        const gainVal = clamp(o.gain != null ? o.gain : 0.9, 0.001, 2.0);
        const dry = o.dry != null ? o.dry : 0.96;
        const wet = o.wet != null ? o.wet : 0.16;
        const onset = Math.max(0, (entry.onset || 0) + (o.extraOffset || 0));
        const avail = Math.max(0.04, entry.buffer.duration - onset);
        const maxDur = o.maxDuration != null ? Math.min(avail, o.maxDuration) : avail;
        const fadeOutSec = Math.min(o.fadeOut != null ? o.fadeOut : 0.12, maxDur * 0.45);
        const playLenSec = maxDur / rate;

        const src = audioCtx.createBufferSource();
        src.buffer = entry.buffer;
        setParam(src.playbackRate, rate, now);

        let chain = src;
        if (o.highpassHz && o.highpassHz > 20) {
            const hp = audioCtx.createBiquadFilter();
            hp.type = 'highpass';
            hp.frequency.value = o.highpassHz;
            hp.Q.value = 0.707;
            chain.connect(hp);
            chain = hp;
        }
        if (o.lowpassHz && o.lowpassHz > 100) {
            const lp = audioCtx.createBiquadFilter();
            lp.type = 'lowpass';
            lp.frequency.value = o.lowpassHz;
            lp.Q.value = 0.707;
            chain.connect(lp);
            chain = lp;
        }

        const env = audioCtx.createGain();
        setParam(env.gain, 0.0001, now);
        linRamp(env.gain, gainVal, now + (o.attack != null ? o.attack : 0.0025));
        const fadeStart = now + Math.max(0.015, playLenSec - fadeOutSec);
        setParam(env.gain, gainVal, fadeStart);
        linRamp(env.gain, 0.0001, now + playLenSec);

        chain.connect(env);
        routeWithReverb(audioCtx, env, dry, wet);
        src.start(now, onset, maxDur + 0.02);
        return true;
    }

    function readyToPlay() {
        if (isMuted) return null;
        const audioCtx = ensureContext();
        if (!audioCtx) return null;
        if (audioCtx.state === 'suspended' && typeof audioCtx.resume === 'function') {
            safeTry(() => {
                const p = audioCtx.resume();
                if (p && typeof p.catch === 'function') p.catch(() => {});
            });
        }
        return audioCtx;
    }

    function routeWithReverb(audioCtx, sourceNode, dryLevel, wetLevel) {
        if (dryLevel > 0) {
            const dryG = audioCtx.createGain();
            dryG.gain.value = dryLevel;
            sourceNode.connect(dryG);
            dryG.connect(preBus);
        }
        if (wetLevel > 0 && reverbSend) {
            const wetG = audioCtx.createGain();
            wetG.gain.value = wetLevel;
            sourceNode.connect(wetG);
            wetG.connect(reverbSend);
        }
    }

    function createNoiseSource(audioCtx, usePink, loop) {
        const src = audioCtx.createBufferSource();
        src.buffer = usePink ? pinkNoiseBuf : whiteNoiseBuf;
        src.loop = !!loop;
        return src;
    }

    function pruneFinishedContinuous(now) {
        if (!activeContinuous.length) return;
        activeContinuous = activeContinuous.filter((item) => item && item.endTime > now + 0.02);
    }

    function registerContinuous(gainNode, nodes, endTime) {
        if (!ctx) return;
        pruneFinishedContinuous(ctx.currentTime);
        activeContinuous.push({ gainNode, nodes, endTime });
    }

    // -------------------------------------------------------------------------
    // 公共基础控制 API
    // -------------------------------------------------------------------------

    function unlock() {
        safeTry(() => {
            const audioCtx = ensureContext();
            if (!audioCtx) return;

            if (audioCtx.state === 'suspended' && typeof audioCtx.resume === 'function') {
                const p = audioCtx.resume();
                if (p && typeof p.catch === 'function') p.catch(() => {});
            }

            if (!unlockedOnce) {
                unlockedOnce = true;
                const silentBuf = audioCtx.createBuffer(1, 1, 22050);
                const src = audioCtx.createBufferSource();
                src.buffer = silentBuf;
                src.connect(audioCtx.destination);
                src.start(0);
            }
            preload();
            decodeAllPending(audioCtx);
        });
    }

    function fadeOutContinuous() {
        safeTry(() => {
            if (!ctx || !activeContinuous.length) {
                activeContinuous = [];
                return;
            }
            const now = ctx.currentTime;
            const list = activeContinuous.slice();
            activeContinuous = [];

            for (let i = 0; i < list.length; i++) {
                const entry = list[i];
                if (!entry) continue;
                const g = entry.gainNode;
                if (g && g.gain) {
                    safeTry(() => {
                        const cur = Math.max(0.0001, g.gain.value || 0.0001);
                        g.gain.cancelScheduledValues(now);
                        g.gain.setValueAtTime(cur, now);
                        g.gain.linearRampToValueAtTime(0.0001, now + 0.11);
                    });
                }
                const stopAt = now + 0.14;
                const nodes = entry.nodes || [];
                for (let j = 0; j < nodes.length; j++) {
                    safeStop(nodes[j], stopAt);
                }
                if (typeof setTimeout === 'function') {
                    setTimeout(() => {
                        safeDisconnect(g);
                        for (let j = 0; j < nodes.length; j++) {
                            safeDisconnect(nodes[j]);
                        }
                    }, 190);
                }
            }
        });
    }

    function syncMute(muted) {
        safeTry(() => {
            isMuted = !!muted;
            if (isMuted) {
                fadeOutContinuous();
            }
            if (!ctx || !masterGain) return;
            const now = ctx.currentTime;
            const target = isMuted ? 0 : MASTER_GAIN;
            const cur = clamp(masterGain.gain.value, 0, 1);
            masterGain.gain.cancelScheduledValues(now);
            masterGain.gain.setValueAtTime(cur, now);
            masterGain.gain.linearRampToValueAtTime(target, now + (isMuted ? 0.045 : 0.06));
        });
    }

    // -------------------------------------------------------------------------
    // 1. 清脆响亮的「铛！铛！叮锵！」金铁打铁声 (playHammerHit)
    // -------------------------------------------------------------------------

    function playHammerHit(strikeIndex) {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const idx = strikeIndex >= 3 ? 3 : (strikeIndex === 2 ? 2 : 1);
            const now = audioCtx.currentTime + 0.002;
            const nyquist = audioCtx.sampleRate * 0.5;

            // 优先使用用户提供的真实铁砧采样（零前置静音对齐 + 三锤音色递进 + 自然微变调）
            const hasRealHit = Boolean(decodedSamples.hit1 || decodedSamples.hit2 || decodedSamples.hit3);
            if (hasRealHit) {
                const jitter = 1 + (Math.random() - 0.5) * 0.04;
                if (idx === 1) {
                    // 第 1 锤：hit1（厚实双泛音）与 hit3（清越饱满单锤）交替，防连打机械重复
                    const preferKey = (lastHit1Variant++ % 2 === 0)
                        ? (decodedSamples.hit1 ? 'hit1' : (decodedSamples.hit3 ? 'hit3' : 'hit2'))
                        : (decodedSamples.hit3 ? 'hit3' : (decodedSamples.hit1 ? 'hit1' : 'hit2'));
                    playDecodedSample(audioCtx, preferKey, {
                        when: now,
                        rate: 0.98 * jitter,
                        gain: 1.02,
                        highpassHz: 110,
                        wet: 0.14,
                        fadeOut: 0.16
                    });
                } else if (idx === 2) {
                    // 第 2 锤：hit2（极清亮高音真钢砧）为主 + 轻叠 hit3 增厚金属密度
                    const mainKey = decodedSamples.hit2 ? 'hit2' : (decodedSamples.hit3 ? 'hit3' : 'hit1');
                    playDecodedSample(audioCtx, mainKey, {
                        when: now,
                        rate: 1.03 * jitter,
                        gain: 1.08,
                        highpassHz: 130,
                        wet: 0.18,
                        fadeOut: 0.14
                    });
                    if (decodedSamples.hit3 && mainKey !== 'hit3') {
                        playDecodedSample(audioCtx, 'hit3', {
                            when: now + 0.003,
                            rate: 1.05 * jitter,
                            gain: 0.24,
                            highpassHz: 320,
                            wet: 0.12,
                            fadeOut: 0.18
                        });
                    }
                } else {
                    // 第 3 锤（开锋彩蛋）：hit2 高扬清脆「叮！」+ hit3 饱满共鸣 + 合成剑吟长韵「锵——！」
                    const brightKey = decodedSamples.hit2 ? 'hit2' : (decodedSamples.hit3 ? 'hit3' : 'hit1');
                    playDecodedSample(audioCtx, brightKey, {
                        when: now,
                        rate: 1.13 * jitter,
                        gain: 1.12,
                        highpassHz: 150,
                        wet: 0.28,
                        fadeOut: 0.18
                    });
                    if (decodedSamples.hit3 && brightKey !== 'hit3') {
                        playDecodedSample(audioCtx, 'hit3', {
                            when: now + 0.004,
                            rate: 1.08 * jitter,
                            gain: 0.52,
                            highpassHz: 220,
                            wet: 0.24,
                            fadeOut: 0.22
                        });
                    }
                    // 叠加一缕清越剑鸣高次泛音「锵——！」营造神兵出世华丽感
                    const ringBus = audioCtx.createGain();
                    ringBus.gain.value = 1.0;
                    routeWithReverb(audioCtx, ringBus, 0.85, 0.42);
                    const swordFreqs = [2820, 4230];
                    for (let s = 0; s < swordFreqs.length; s++) {
                        if (swordFreqs[s] >= nyquist * 0.92) continue;
                        const osc = audioCtx.createOscillator();
                        const g = audioCtx.createGain();
                        osc.type = 'sine';
                        setParam(osc.frequency, swordFreqs[s], now);
                        expRamp(osc.frequency, swordFreqs[s] * 0.996, now + 1.05);
                        setParam(g.gain, 0.0001, now);
                        linRamp(g.gain, s === 0 ? 0.085 : 0.045, now + 0.006);
                        expRamp(g.gain, 0.0001, now + (s === 0 ? 1.1 : 0.72));
                        osc.connect(g);
                        g.connect(ringBus);
                        osc.start(now);
                        osc.stop(now + 1.18);
                    }
                }
                return;
            }

            // 未解码/无采样环境：无损回退纯 Web Audio 高频金属模态合成器
            // 三锤基频抬至真实钢砧清脆发声区，绝无低频闷鼓感
            const baseFreq = idx === 1 ? 1046 : (idx === 2 ? 1220 : 1410);
            const ringScale = idx === 1 ? 0.96 : (idx === 2 ? 1.12 : 1.42);
            const wetSend = idx === 3 ? 0.38 : (idx === 2 ? 0.31 : 0.27);

            const strikeBus = audioCtx.createGain();
            strikeBus.gain.value = 1.0;
            routeWithReverb(audioCtx, strikeBus, 0.95, wetSend);

            // (A) 极微弱、极短 (<22ms) 锤体硬接触质感（音量 <0.06，无下扫、绝不发"咚"）
            const contactOsc = audioCtx.createOscillator();
            const contactGain = audioCtx.createGain();
            contactOsc.type = 'triangle';
            setParam(contactOsc.frequency, 182, now);
            setParam(contactGain.gain, 0.0001, now);
            linRamp(contactGain.gain, 0.045, now + 0.002);
            expRamp(contactGain.gain, 0.0001, now + 0.019);
            contactOsc.connect(contactGain);
            contactGain.connect(preBus);
            contactOsc.start(now);
            contactOsc.stop(now + 0.024);

            // (B) t=0 高频金铁瞬态咬合脆点 1：6–14ms 3800Hz–7800Hz 淬火火花冲击噪声
            const sparkNoise = createNoiseSource(audioCtx, false, false);
            const sparkHP = audioCtx.createBiquadFilter();
            sparkHP.type = 'highpass';
            sparkHP.frequency.value = 3800;
            sparkHP.Q.value = 0.8;

            const sparkBP = audioCtx.createBiquadFilter();
            sparkBP.type = 'bandpass';
            sparkBP.frequency.value = idx === 3 ? 6200 : (idx === 2 ? 5600 : 5100);
            sparkBP.Q.value = 1.15;

            const sparkGain = audioCtx.createGain();
            setParam(sparkGain.gain, 0.0001, now);
            linRamp(sparkGain.gain, idx === 3 ? 0.46 : 0.38, now + 0.0012);
            expRamp(sparkGain.gain, 0.0001, now + 0.013);

            sparkNoise.connect(sparkHP);
            sparkHP.connect(sparkBP);
            sparkBP.connect(sparkGain);
            sparkGain.connect(strikeBus);
            sparkNoise.start(now, Math.random() * 0.8, 0.022);

            // (C) t=0 高频金铁瞬态咬合脆点 2：18ms 极速指数归零 FM 金属硬碰（carrier 2650Hz + mod 4130Hz）
            const fmShift = idx === 1 ? 1.0 : (idx === 2 ? 1.06 : 1.14);
            const fmCarrier = audioCtx.createOscillator();
            const fmMod = audioCtx.createOscillator();
            const fmModGain = audioCtx.createGain();
            const fmOutGain = audioCtx.createGain();

            fmCarrier.type = 'sine';
            fmMod.type = 'sine';
            setParam(fmCarrier.frequency, 2650 * fmShift, now);
            setParam(fmMod.frequency, 4130 * fmShift, now);

            setParam(fmModGain.gain, 2600 * fmShift, now);
            expRamp(fmModGain.gain, 25, now + 0.018);

            setParam(fmOutGain.gain, 0.0001, now);
            linRamp(fmOutGain.gain, idx === 3 ? 0.34 : 0.28, now + 0.001);
            expRamp(fmOutGain.gain, 0.0001, now + 0.0185);

            fmMod.connect(fmModGain);
            fmModGain.connect(fmCarrier.frequency);
            fmCarrier.connect(fmOutGain);
            fmOutGain.connect(strikeBus);

            fmMod.start(now);
            fmCarrier.start(now);
            fmMod.stop(now + 0.024);
            fmCarrier.stop(now + 0.024);

            // (D) 铁砧 8 组非谐金属模态簇（Modal Synthesis）+ 主模态 ±2.5Hz 微失谐拍频 + 中高泛音长延音 (0.75s–1.45s)
            const modeAmps = [0.23, 0.20, 0.175, 0.145, 0.11, 0.082, 0.06, 0.045];
            const modeDecays = [1.02, 0.96, 0.90, 0.80, 0.68, 0.56, 0.45, 0.36];

            for (let m = 0; m < ANVIL_MODES.length; m++) {
                const freq = baseFreq * ANVIL_MODES[m];
                if (freq >= nyquist * 0.92) continue;

                const amp = modeAmps[m] * (idx === 3 ? 1.12 : 1.0);
                // 保证中高次金属模态自然延音落于 0.75s–1.45s 区间
                const decay = clamp(modeDecays[m] * ringScale, 0.38, 1.48);

                const modeGain = audioCtx.createGain();
                setParam(modeGain.gain, 0.0001, now);
                linRamp(modeGain.gain, amp, now + 0.0015);
                // 两段指数自然金属衰减：初始清脆冲击 + 持久钢砧清吟尾韵
                expRamp(modeGain.gain, amp * 0.34, now + decay * 0.28);
                expRamp(modeGain.gain, 0.0001, now + decay);
                modeGain.connect(strikeBus);

                if (m < 3) {
                    // 主模态采用 ±2.5Hz 微失谐双振子，形成真实钢砧「嗡嘤叮铃」金属拍频
                    const detuneHz = m === 0 ? 2.5 : (m === 1 ? 2.8 : 2.3);
                    const oscA = audioCtx.createOscillator();
                    const oscB = audioCtx.createOscillator();
                    oscA.type = 'sine';
                    oscB.type = 'sine';
                    setParam(oscA.frequency, freq - detuneHz, now);
                    setParam(oscB.frequency, freq + detuneHz, now);

                    const splitG = audioCtx.createGain();
                    splitG.gain.value = 0.55;
                    oscA.connect(splitG);
                    oscB.connect(splitG);
                    splitG.connect(modeGain);

                    oscA.start(now);
                    oscB.start(now);
                    oscA.stop(now + decay + 0.04);
                    oscB.stop(now + decay + 0.04);
                } else {
                    const osc = audioCtx.createOscillator();
                    osc.type = 'sine';
                    setParam(osc.frequency, freq, now);
                    osc.connect(modeGain);
                    osc.start(now);
                    osc.stop(now + decay + 0.04);
                }
            }

            // (E) 第 3 锤开锋彩蛋额外「叮锵——！」清冽剑锋泛音与迸裂火星微叮
            if (idx === 3) {
                const bladePartials = [
                    { f: 2820, a: 0.11, d: 1.38, dt: 2.6 },
                    { f: 4230, a: 0.075, d: 1.05, dt: 3.1 }
                ];
                for (let b = 0; b < bladePartials.length; b++) {
                    const bp = bladePartials[b];
                    if (bp.f >= nyquist * 0.92) continue;
                    const g = audioCtx.createGain();
                    setParam(g.gain, 0.0001, now + 0.008);
                    linRamp(g.gain, bp.a, now + 0.018);
                    expRamp(g.gain, 0.0001, now + bp.d);
                    g.connect(strikeBus);

                    const o1 = audioCtx.createOscillator();
                    const o2 = audioCtx.createOscillator();
                    o1.type = 'sine';
                    o2.type = 'sine';
                    setParam(o1.frequency, bp.f - bp.dt, now + 0.008);
                    setParam(o2.frequency, bp.f + bp.dt, now + 0.008);
                    o1.connect(g);
                    o2.connect(g);
                    o1.start(now + 0.008);
                    o2.start(now + 0.008);
                    o1.stop(now + bp.d + 0.04);
                    o2.stop(now + bp.d + 0.04);
                }

                // 3 颗细碎飞溅火星叮星
                const sparkTimes = [0.028, 0.062, 0.105];
                const sparkFreqs = [5280, 6420, 4860];
                for (let s = 0; s < sparkTimes.length; s++) {
                    const st = now + sparkTimes[s];
                    const o = audioCtx.createOscillator();
                    const g = audioCtx.createGain();
                    o.type = 'sine';
                    setParam(o.frequency, sparkFreqs[s], st);
                    setParam(g.gain, 0.0001, st);
                    linRamp(g.gain, 0.055, st + 0.0015);
                    expRamp(g.gain, 0.0001, st + 0.055);
                    o.connect(g);
                    g.connect(strikeBus);
                    o.start(st);
                    o.stop(st + 0.065);
                }
            }
        });
    }

    // -------------------------------------------------------------------------
    // 2. 玉磬 / 编钟 / 金属清铃通用合成器辅助函数
    // -------------------------------------------------------------------------

    function triggerMetalChime(audioCtx, dest, opts) {
        const now = opts.time;
        const freq = opts.freq;
        const amp = opts.amp || 0.2;
        const decay = opts.decay || 0.8;
        const modes = opts.modes || JADE_MODES;
        const detuneHz = opts.detuneHz != null ? opts.detuneHz : 1.6;
        const clickLevel = opts.clickLevel != null ? opts.clickLevel : 0.08;
        const nyquist = audioCtx.sampleRate * 0.5;

        const noteBus = audioCtx.createGain();
        noteBus.gain.value = 1.0;
        noteBus.connect(dest);

        // 明亮敲击起音瞬态
        if (clickLevel > 0) {
            const clickNoise = createNoiseSource(audioCtx, false, false);
            const bp = audioCtx.createBiquadFilter();
            bp.type = 'bandpass';
            bp.frequency.value = clamp(freq * 3.1, 2800, 6800);
            bp.Q.value = 1.8;

            const cg = audioCtx.createGain();
            setParam(cg.gain, 0.0001, now);
            linRamp(cg.gain, clickLevel, now + 0.0015);
            expRamp(cg.gain, 0.0001, now + 0.011);

            clickNoise.connect(bp);
            bp.connect(cg);
            cg.connect(noteBus);
            clickNoise.start(now, Math.random() * 0.9, 0.018);
        }

        const modeWeights = [1.0, 0.42, 0.28, 0.16, 0.10];
        const decayWeights = [1.0, 0.78, 0.62, 0.46, 0.35];

        for (let i = 0; i < modes.length; i++) {
            const f = freq * modes[i];
            if (f >= nyquist * 0.92) continue;

            const a = amp * (modeWeights[i] || 0.08);
            const d = Math.max(0.08, decay * (decayWeights[i] || 0.35));

            const mg = audioCtx.createGain();
            setParam(mg.gain, 0.0001, now);
            linRamp(mg.gain, a, now + 0.0025);
            expRamp(mg.gain, a * 0.38, now + d * 0.32);
            expRamp(mg.gain, 0.0001, now + d);
            mg.connect(noteBus);

            if (i === 0 && detuneHz > 0) {
                const o1 = audioCtx.createOscillator();
                const o2 = audioCtx.createOscillator();
                o1.type = 'sine';
                o2.type = 'sine';
                setParam(o1.frequency, f - detuneHz, now);
                setParam(o2.frequency, f + detuneHz, now);
                const mix = audioCtx.createGain();
                mix.gain.value = 0.56;
                o1.connect(mix);
                o2.connect(mix);
                mix.connect(mg);
                o1.start(now);
                o2.start(now);
                o1.stop(now + d + 0.04);
                o2.stop(now + d + 0.04);
            } else {
                const osc = audioCtx.createOscillator();
                osc.type = 'sine';
                setParam(osc.frequency, f, now);
                osc.connect(mg);
                osc.start(now);
                osc.stop(now + d + 0.04);
            }
        }
    }

    // -------------------------------------------------------------------------
    // 3. 锻造成功音效：playRevealOk / Upgrade / Legendary / Reroll / TakeItem
    // -------------------------------------------------------------------------

    function playRevealOk(quality) {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.003;
            const bus = audioCtx.createGain();
            bus.gain.value = 1.0;
            routeWithReverb(audioCtx, bus, 0.92, 0.30);

            if (quality === 'refined') {
                // 精品：明快清脆古风双音刀鸣/金铃（上行纯五度 1174Hz -> 1760Hz）
                triggerMetalChime(audioCtx, bus, {
                    time: now,
                    freq: 1174.66,
                    amp: 0.24,
                    decay: 0.62,
                    modes: [1.0, 2.0, 2.76, 4.02],
                    detuneHz: 1.5,
                    clickLevel: 0.11
                });
                triggerMetalChime(audioCtx, bus, {
                    time: now + 0.115,
                    freq: 1760.0,
                    amp: 0.28,
                    decay: 1.02,
                    modes: [1.0, 2.0, 2.96, 4.18],
                    detuneHz: 2.0,
                    clickLevel: 0.12
                });
            } else {
                // 凡品：真实高音钢砧轻叩（如有）+ 干脆清亮钢锋轻吟「叮——」+ 轻柔淬火「嘶」汽声
                if (decodedSamples.hit2) {
                    playDecodedSample(audioCtx, 'hit2', {
                        when: now,
                        rate: 1.34,
                        gain: 0.34,
                        highpassHz: 420,
                        maxDuration: 0.46,
                        fadeOut: 0.16,
                        wet: 0.16
                    });
                }
                triggerMetalChime(audioCtx, bus, {
                    time: now,
                    freq: 1318.51,
                    amp: decodedSamples.hit2 ? 0.16 : 0.26,
                    decay: 0.72,
                    modes: [1.0, 2.0, 2.98, 4.12],
                    detuneHz: 1.8,
                    clickLevel: 0.08
                });

                const steam = createNoiseSource(audioCtx, false, false);
                const steamHP = audioCtx.createBiquadFilter();
                steamHP.type = 'highpass';
                steamHP.frequency.value = 2400;

                const steamBP = audioCtx.createBiquadFilter();
                steamBP.type = 'bandpass';
                steamBP.Q.value = 1.7;
                setParam(steamBP.frequency, 4400, now + 0.035);
                expRamp(steamBP.frequency, 2500, now + 0.34);

                const steamGain = audioCtx.createGain();
                setParam(steamGain.gain, 0.0001, now + 0.035);
                linRamp(steamGain.gain, 0.052, now + 0.075);
                expRamp(steamGain.gain, 0.0001, now + 0.35);

                steam.connect(steamHP);
                steamHP.connect(steamBP);
                steamBP.connect(steamGain);
                steamGain.connect(bus);
                steam.start(now + 0.035, Math.random() * 0.7, 0.34);
            }
        });
    }

    function playRevealUpgrade() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.003;
            const bus = audioCtx.createGain();
            bus.gain.value = 1.0;
            routeWithReverb(audioCtx, bus, 0.90, 0.36);

            if (decodedSamples.hit2) {
                playDecodedSample(audioCtx, 'hit2', {
                    when: now,
                    rate: 1.50,
                    gain: 0.22,
                    highpassHz: 680,
                    maxDuration: 0.42,
                    fadeOut: 0.16,
                    wet: 0.24
                });
            }

            // (A) 剑出鞘清亮滑音扫掠 (0–210ms)
            const drawNoise = createNoiseSource(audioCtx, false, false);
            const drawBP = audioCtx.createBiquadFilter();
            drawBP.type = 'bandpass';
            drawBP.Q.value = 5.2;
            setParam(drawBP.frequency, 1900, now);
            expRamp(drawBP.frequency, 6400, now + 0.19);

            const drawGain = audioCtx.createGain();
            setParam(drawGain.gain, 0.0001, now);
            linRamp(drawGain.gain, 0.14, now + 0.045);
            expRamp(drawGain.gain, 0.0001, now + 0.22);

            drawNoise.connect(drawBP);
            drawBP.connect(drawGain);
            drawGain.connect(bus);
            drawNoise.start(now, Math.random() * 0.8, 0.24);

            // (B) 清透玉磬五声跃升（A5 - D6 - E6 - A6）
            const qingNotes = [
                { t: 0.045, f: 880.0, a: 0.20, d: 0.72 },
                { t: 0.135, f: 1174.66, a: 0.23, d: 0.85 },
                { t: 0.225, f: 1318.51, a: 0.24, d: 0.95 },
                { t: 0.325, f: 1760.0, a: 0.29, d: 1.32 }
            ];
            for (let i = 0; i < qingNotes.length; i++) {
                const n = qingNotes[i];
                triggerMetalChime(audioCtx, bus, {
                    time: now + n.t,
                    freq: n.f,
                    amp: n.a,
                    decay: n.d,
                    modes: JADE_MODES,
                    detuneHz: 1.5,
                    clickLevel: 0.09
                });
            }

            // (C) 晶莹剑吟清和声尾韵 (A5 + D6 + E7)
            const chordFreqs = [880.0, 1174.66, 2637.02];
            const chordAmps = [0.065, 0.075, 0.048];
            for (let c = 0; c < chordFreqs.length; c++) {
                const o = audioCtx.createOscillator();
                const g = audioCtx.createGain();
                o.type = 'sine';
                setParam(o.frequency, chordFreqs[c], now + 0.32);
                setParam(g.gain, 0.0001, now + 0.32);
                linRamp(g.gain, chordAmps[c], now + 0.44);
                expRamp(g.gain, 0.0001, now + 1.48);
                o.connect(g);
                g.connect(bus);
                o.start(now + 0.32);
                o.stop(now + 1.52);
            }
        });
    }

    function playRevealLegendary() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.003;
            const bus = audioCtx.createGain();
            bus.gain.value = 1.0;
            routeWithReverb(audioCtx, bus, 0.88, 0.42);

            // (A) 温暖中音基座 D4 (293.66Hz) + A4 轻托底（高通 180Hz + 低通 1200Hz，庄重而不浑浊）
            const padHP = audioCtx.createBiquadFilter();
            padHP.type = 'highpass';
            padHP.frequency.value = 180;
            const padLP = audioCtx.createBiquadFilter();
            padLP.type = 'lowpass';
            padLP.frequency.value = 1250;
            padHP.connect(padLP);
            padLP.connect(bus);

            const baseVoices = [
                { f: 293.66, type: 'triangle', a: 0.135, d: 2.35 },
                { f: 440.00, type: 'sine', a: 0.072, d: 2.20 }
            ];
            for (let v = 0; v < baseVoices.length; v++) {
                const bv = baseVoices[v];
                const o = audioCtx.createOscillator();
                const g = audioCtx.createGain();
                o.type = bv.type;
                setParam(o.frequency, bv.f, now + 0.015);
                setParam(g.gain, 0.0001, now + 0.015);
                linRamp(g.gain, bv.a, now + 0.14);
                expRamp(g.gain, bv.a * 0.55, now + 1.15);
                expRamp(g.gain, 0.0001, now + bv.d);
                o.connect(g);
                g.connect(padHP);
                o.start(now + 0.015);
                o.stop(now + bv.d + 0.06);
            }

            // (B) 古风五声音阶编钟错落清击：D5 - E5 - A5 - B5 - D6 - F#6 (+ D7 晶莹点冠)
            const bells = [
                { t: 0.00, f: 587.33, a: 0.21, d: 1.35 },
                { t: 0.11, f: 659.25, a: 0.21, d: 1.38 },
                { t: 0.22, f: 880.00, a: 0.23, d: 1.50 },
                { t: 0.34, f: 987.77, a: 0.23, d: 1.58 },
                { t: 0.47, f: 1174.66, a: 0.26, d: 1.85 },
                { t: 0.62, f: 1479.98, a: 0.29, d: 2.15 },
                { t: 0.74, f: 2349.32, a: 0.12, d: 1.65 }
            ];

            for (let i = 0; i < bells.length; i++) {
                const b = bells[i];
                triggerMetalChime(audioCtx, bus, {
                    time: now + b.t,
                    freq: b.f,
                    amp: b.a,
                    decay: b.d,
                    modes: BIANZHONG_MODES,
                    detuneHz: 1.8,
                    clickLevel: i < 6 ? 0.11 : 0.05
                });
            }

            // (C) 清越龙吟剑鸣长韵（D6 + A6 + F#7 轻微颤音华光长鸣）
            const dragonStart = now + 0.48;
            const dragonEnd = now + 2.55;
            const vibLfo = audioCtx.createOscillator();
            vibLfo.type = 'sine';
            setParam(vibLfo.frequency, 5.4, dragonStart);

            const dragonTones = [
                { fStart: 1140, fEnd: 1174.66, a: 0.085, vib: 5.5 },
                { fStart: 1715, fEnd: 1760.00, a: 0.068, vib: 7.5 },
                { fStart: 2910, fEnd: 2959.96, a: 0.036, vib: 9.0 }
            ];
            for (let k = 0; k < dragonTones.length; k++) {
                const dt = dragonTones[k];
                const osc = audioCtx.createOscillator();
                const vibGain = audioCtx.createGain();
                const env = audioCtx.createGain();

                osc.type = 'sine';
                setParam(osc.frequency, dt.fStart, dragonStart);
                expRamp(osc.frequency, dt.fEnd, dragonStart + 0.24);

                vibGain.gain.value = dt.vib;
                vibLfo.connect(vibGain);
                vibGain.connect(osc.frequency);

                setParam(env.gain, 0.0001, dragonStart);
                linRamp(env.gain, dt.a, dragonStart + 0.26);
                expRamp(env.gain, dt.a * 0.48, dragonStart + 1.15);
                expRamp(env.gain, 0.0001, dragonEnd);

                osc.connect(env);
                env.connect(bus);
                osc.start(dragonStart);
                osc.stop(dragonEnd + 0.05);
            }
            vibLfo.start(dragonStart);
            vibLfo.stop(dragonEnd + 0.05);

            // 极轻清冽剑气光雾扫过
            const sheen = createNoiseSource(audioCtx, false, false);
            const sheenBP = audioCtx.createBiquadFilter();
            sheenBP.type = 'bandpass';
            sheenBP.Q.value = 4.0;
            setParam(sheenBP.frequency, 3200, now + 0.45);
            expRamp(sheenBP.frequency, 5800, now + 1.35);

            const sheenGain = audioCtx.createGain();
            setParam(sheenGain.gain, 0.0001, now + 0.45);
            linRamp(sheenGain.gain, 0.045, now + 0.72);
            expRamp(sheenGain.gain, 0.0001, now + 1.75);

            sheen.connect(sheenBP);
            sheenBP.connect(sheenGain);
            sheenGain.connect(bus);
            sheen.start(now + 0.45, Math.random() * 0.6, 1.35);
        });
    }

    function playRevealReroll() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.002;
            const bus = audioCtx.createGain();
            bus.gain.value = 1.0;
            routeWithReverb(audioCtx, bus, 0.90, 0.30);

            // 铭文重铸：细玉清铃快速五声琶音扫过
            const notes = [1318.51, 1479.98, 1760.0, 1975.53, 2349.32, 2637.02];
            for (let i = 0; i < notes.length; i++) {
                const t = now + i * 0.048;
                triggerMetalChime(audioCtx, bus, {
                    time: t,
                    freq: notes[i],
                    amp: 0.14 + i * 0.012,
                    decay: i === notes.length - 1 ? 0.56 : 0.28,
                    modes: [1.0, 2.756, 4.08],
                    detuneHz: 1.2,
                    clickLevel: 0.055
                });
            }
        });
    }

    function playTakeItem() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.002;
            const bus = audioCtx.createGain();
            bus.gain.value = 1.0;
            routeWithReverb(audioCtx, bus, 0.94, 0.18);

            // 极轻柔清脆玉石/兵刃入鞘双短音「叮咚」（约 0.25s）
            triggerMetalChime(audioCtx, bus, {
                time: now,
                freq: 1318.51,
                amp: 0.15,
                decay: 0.12,
                modes: [1.0, 2.0, 2.98],
                detuneHz: 1.0,
                clickLevel: 0.045
            });
            triggerMetalChime(audioCtx, bus, {
                time: now + 0.072,
                freq: 1760.0,
                amp: 0.175,
                decay: 0.18,
                modes: [1.0, 2.0, 3.01],
                detuneHz: 1.2,
                clickLevel: 0.04
            });
        });
    }

    function playSkipTap() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.001;
            const osc = audioCtx.createOscillator();
            const g = audioCtx.createGain();
            osc.type = 'sine';
            setParam(osc.frequency, 1568, now);
            expRamp(osc.frequency, 1175, now + 0.042);

            setParam(g.gain, 0.0001, now);
            linRamp(g.gain, 0.11, now + 0.002);
            expRamp(g.gain, 0.0001, now + 0.05);

            osc.connect(g);
            g.connect(preBus);
            osc.start(now);
            osc.stop(now + 0.058);

            const tick = createNoiseSource(audioCtx, false, false);
            const bp = audioCtx.createBiquadFilter();
            bp.type = 'bandpass';
            bp.frequency.value = 4200;
            bp.Q.value = 2.0;
            const tg = audioCtx.createGain();
            setParam(tg.gain, 0.0001, now);
            linRamp(tg.gain, 0.06, now + 0.001);
            expRamp(tg.gain, 0.0001, now + 0.008);

            tick.connect(bp);
            bp.connect(tg);
            tg.connect(preBus);
            tick.start(now, Math.random() * 0.8, 0.014);
        });
    }

    // -------------------------------------------------------------------------
    // 4. 锻造失败：「火焰爆燃 + 铁器断裂崩碎坠落 + 残火骤熄」(playRevealFail)
    // -------------------------------------------------------------------------

    function playRevealFail() {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const now = audioCtx.currentTime + 0.002;
            const nyquist = audioCtx.sampleRate * 0.5;

            const failBus = audioCtx.createGain();
            failBus.gain.value = 1.0;
            routeWithReverb(audioCtx, failBus, 0.94, 0.22);

            // 若用户提供的真实崩裂采样已解码：以真实轰裂碎塌为主体 + 叠加炉火爆燃与脆铁断口
            const hasRealBreak = Boolean(decodedSamples.breakSfx);
            if (hasRealBreak) {
                playDecodedSample(audioCtx, 'breakSfx', {
                    when: now,
                    rate: 1.04 + (Math.random() - 0.5) * 0.04,
                    gain: 1.12,
                    highpassHz: 75,
                    maxDuration: 2.75,
                    fadeOut: 0.52,
                    wet: 0.16
                });
                // 在崩裂起音叠加一记极短高音真钢砧尖脆断口，强化“铁器绷断”而非纯石头碎
                if (decodedSamples.hit2) {
                    playDecodedSample(audioCtx, 'hit2', {
                        when: now + 0.012,
                        rate: 1.72,
                        gain: 0.48,
                        highpassHz: 1100,
                        maxDuration: 0.16,
                        fadeOut: 0.08,
                        wet: 0.14
                    });
                }
            }

            // =================================================================
            // 层 A · 火焰爆燃 (0ms–520ms)：「呼轰！」猛烈爆燃 + 7 颗炽烈火星噼啪
            // =================================================================
            const fireNoise = createNoiseSource(audioCtx, false, false);

            // 主爆燃气流带通：140Hz -> 猛冲 1350Hz -> 回落 210Hz
            const fireBP = audioCtx.createBiquadFilter();
            fireBP.type = 'bandpass';
            fireBP.Q.value = 1.05;
            setParam(fireBP.frequency, 140, now);
            expRamp(fireBP.frequency, 1350, now + 0.095);
            expRamp(fireBP.frequency, 210, now + 0.49);

            // 辅助热浪低通：增强爆燃厚重热浪感
            const fireLP = audioCtx.createBiquadFilter();
            fireLP.type = 'lowpass';
            fireLP.Q.value = 1.25;
            setParam(fireLP.frequency, 320, now);
            expRamp(fireLP.frequency, 1850, now + 0.085);
            expRamp(fireLP.frequency, 240, now + 0.50);

            // 轻微饱和过载质感
            const fireDrive = audioCtx.createGain();
            fireDrive.gain.value = 1.75;
            const fireShaper = audioCtx.createWaveShaper();
            fireShaper.curve = warmClipCurve;
            fireShaper.oversample = '2x';

            const fireEnv = audioCtx.createGain();
            setParam(fireEnv.gain, 0.0001, now);
            linRamp(fireEnv.gain, hasRealBreak ? 0.36 : 0.44, now + 0.018);
            expRamp(fireEnv.gain, hasRealBreak ? 0.22 : 0.28, now + 0.16);
            expRamp(fireEnv.gain, 0.0001, now + 0.52);

            fireNoise.connect(fireBP);
            fireNoise.connect(fireLP);
            fireBP.connect(fireDrive);
            fireLP.connect(fireDrive);
            fireDrive.connect(fireShaper);
            fireShaper.connect(fireEnv);
            fireEnv.connect(failBus);
            fireNoise.start(now, Math.random() * 0.7, 0.55);

            // 7 颗密集炽烈爆燃火星噼啪声 (14ms–430ms)
            const crackleTimes = [0.014, 0.046, 0.088, 0.135, 0.195, 0.275, 0.385];
            for (let c = 0; c < crackleTimes.length; c++) {
                const ct = now + crackleTimes[c] + (Math.random() - 0.5) * 0.008;
                const pop = createNoiseSource(audioCtx, false, false);
                const popBP = audioCtx.createBiquadFilter();
                popBP.type = 'bandpass';
                popBP.frequency.value = 2800 + Math.random() * 3400;
                popBP.Q.value = 2.6 + Math.random() * 1.8;

                const popG = audioCtx.createGain();
                const peak = 0.16 + Math.random() * 0.16;
                const dur = 0.007 + Math.random() * 0.009;
                setParam(popG.gain, 0.0001, ct);
                linRamp(popG.gain, peak, ct + 0.0012);
                expRamp(popG.gain, 0.0001, ct + dur);

                pop.connect(popBP);
                popBP.connect(popG);
                popG.connect(failBus);
                pop.start(ct, Math.random() * 1.1, dur + 0.006);
            }

            // =================================================================
            // 层 B · 铁器断裂与崩碎坠落 (20ms–650ms)
            // =================================================================

            // B1 (20ms–110ms)：连续 3 记尖锐干脆的硬铁应力绷断声「咔嚓！崩！」
            // 有真实 forge_break.mp3 时按 0.45x 做清脆铁器断口点缀，不喧宾夺主
            const synthBreakScale = hasRealBreak ? 0.45 : 1.0;
            const snaps = [
                { t: 0.022, fSaw: 1920, fTri: 2680, fNoise: 5400, amp: 0.28 * synthBreakScale, twangStart: 1680, twangEnd: 820 },
                { t: 0.058, fSaw: 2280, fTri: 3190, fNoise: 6300, amp: 0.34 * synthBreakScale, twangStart: 2040, twangEnd: 940 },
                { t: 0.094, fSaw: 1640, fTri: 2410, fNoise: 4500, amp: 0.25 * synthBreakScale, twangStart: 1460, twangEnd: 680 }
            ];

            for (let s = 0; s < snaps.length; s++) {
                const sn = snaps[s];
                const st = now + sn.t;

                // 高通确保断裂声如淬火硬钢尖脆，不发闷
                const snapHP = audioCtx.createBiquadFilter();
                snapHP.type = 'highpass';
                snapHP.frequency.value = 1050;
                snapHP.connect(failBus);

                // 高频锯齿 + 三角失谐短爆
                const saw = audioCtx.createOscillator();
                const tri = audioCtx.createOscillator();
                const bodyG = audioCtx.createGain();
                saw.type = 'sawtooth';
                tri.type = 'triangle';
                setParam(saw.frequency, sn.fSaw, st);
                expRamp(saw.frequency, sn.fSaw * 0.62, st + 0.036);
                setParam(tri.frequency, sn.fTri, st);
                expRamp(tri.frequency, sn.fTri * 0.68, st + 0.032);

                setParam(bodyG.gain, 0.0001, st);
                linRamp(bodyG.gain, sn.amp * 0.55, st + 0.0012);
                expRamp(bodyG.gain, 0.0001, st + 0.038);

                saw.connect(bodyG);
                tri.connect(bodyG);
                bodyG.connect(snapHP);
                saw.start(st);
                tri.start(st);
                saw.stop(st + 0.044);
                tri.stop(st + 0.044);

                // 3200–7200Hz 尖锐瞬态断口爆裂
                const crackNoise = createNoiseSource(audioCtx, false, false);
                const crackBP = audioCtx.createBiquadFilter();
                crackBP.type = 'bandpass';
                crackBP.frequency.value = sn.fNoise;
                crackBP.Q.value = 1.4;

                const crackG = audioCtx.createGain();
                setParam(crackG.gain, 0.0001, st);
                linRamp(crackG.gain, sn.amp * 1.15, st + 0.001);
                expRamp(crackG.gain, 0.0001, st + 0.015);

                crackNoise.connect(crackBP);
                crackBP.connect(crackG);
                crackG.connect(failBus);
                crackNoise.start(st, Math.random() * 0.9, 0.022);

                // 短促降调弹性钢片崩断震颤（「崩！」）
                const twang = audioCtx.createOscillator();
                const twangMod = audioCtx.createOscillator();
                const twangModG = audioCtx.createGain();
                const twangG = audioCtx.createGain();

                twang.type = 'triangle';
                twangMod.type = 'sine';
                setParam(twang.frequency, sn.twangStart, st);
                expRamp(twang.frequency, sn.twangEnd, st + 0.068);
                setParam(twangMod.frequency, sn.twangStart * 1.63, st);
                setParam(twangModG.gain, 620, st);
                expRamp(twangModG.gain, 20, st + 0.055);

                setParam(twangG.gain, 0.0001, st);
                linRamp(twangG.gain, sn.amp * 0.45, st + 0.0018);
                expRamp(twangG.gain, 0.0001, st + 0.072);

                twangMod.connect(twangModG);
                twangModG.connect(twang.frequency);
                twang.connect(twangG);
                twangG.connect(snapHP);
                twangMod.start(st);
                twang.start(st);
                twangMod.stop(st + 0.08);
                twang.stop(st + 0.08);
            }

            // B2 (140ms–620ms)：5 颗碎裂铁渣叮当坠落铁砧与石台的重力加速二次弹跳声
            const shards = [
                { t0: 0.145, gap: 0.098, bounces: 3, baseF: 2360, ratios: [1.0, 1.62, 2.38], amp: 0.145 },
                { t0: 0.195, gap: 0.086, bounces: 3, baseF: 3210, ratios: [1.0, 1.53, 2.19], amp: 0.13 },
                { t0: 0.262, gap: 0.092, bounces: 3, baseF: 1960, ratios: [1.0, 1.71, 2.51], amp: 0.125 },
                { t0: 0.335, gap: 0.076, bounces: 3, baseF: 3940, ratios: [1.0, 1.49, 2.14], amp: 0.115 },
                { t0: 0.428, gap: 0.072, bounces: 3, baseF: 4580, ratios: [1.0, 1.61], amp: 0.10 }
            ];

            for (let sh = 0; sh < shards.length; sh++) {
                const shard = shards[sh];
                // 给每颗铁渣一点自然随机偏移
                const pitchJitter = 0.95 + Math.random() * 0.10;
                let bt = now + shard.t0 + (Math.random() - 0.5) * 0.012;
                let step = shard.gap;
                let bAmp = shard.amp;

                for (let b = 0; b < shard.bounces; b++) {
                    if (bt - now > 0.63) break;
                    const decay = Math.max(0.026, 0.068 - b * 0.015);

                    for (let r = 0; r < shard.ratios.length; r++) {
                        const rf = shard.baseF * pitchJitter * shard.ratios[r];
                        if (rf >= nyquist * 0.92) continue;
                        const osc = audioCtx.createOscillator();
                        const og = audioCtx.createGain();
                        osc.type = 'sine';
                        setParam(osc.frequency, rf, bt);
                        const ra = bAmp * (r === 0 ? 0.65 : (r === 1 ? 0.38 : 0.22));
                        setParam(og.gain, 0.0001, bt);
                        linRamp(og.gain, ra, bt + 0.0012);
                        expRamp(og.gain, 0.0001, bt + decay);
                        osc.connect(og);
                        og.connect(failBus);
                        osc.start(bt);
                        osc.stop(bt + decay + 0.012);
                    }

                    // 铁渣触砧石台的微清脆点撞
                    const clink = createNoiseSource(audioCtx, false, false);
                    const clinkBP = audioCtx.createBiquadFilter();
                    clinkBP.type = 'bandpass';
                    clinkBP.frequency.value = clamp(shard.baseF * 1.45, 2400, 6800);
                    clinkBP.Q.value = 3.0;
                    const clinkG = audioCtx.createGain();
                    setParam(clinkG.gain, 0.0001, bt);
                    linRamp(clinkG.gain, bAmp * 0.55, bt + 0.001);
                    expRamp(clinkG.gain, 0.0001, bt + 0.009);
                    clink.connect(clinkBP);
                    clinkBP.connect(clinkG);
                    clinkG.connect(failBus);
                    clink.start(bt, Math.random() * 0.9, 0.015);

                    // 模拟重力弹跳：间隔逐渐加快，振幅衰减
                    bt += step;
                    step *= 0.58;
                    bAmp *= 0.62;
                }
            }

            // =================================================================
            // 层 C · 残火焦烟骤熄 (280ms–780ms)：高通窄带衰减「滋——」尾气声
            // =================================================================
            const hissStart = now + 0.28;
            const hissEnd = now + 0.78;
            const hiss = createNoiseSource(audioCtx, false, false);
            const hissHP = audioCtx.createBiquadFilter();
            hissHP.type = 'highpass';
            hissHP.frequency.value = 2100;

            const hissBP = audioCtx.createBiquadFilter();
            hissBP.type = 'bandpass';
            hissBP.Q.value = 3.2;
            setParam(hissBP.frequency, 4600, hissStart);
            expRamp(hissBP.frequency, 2050, hissEnd);

            const hissG = audioCtx.createGain();
            setParam(hissG.gain, 0.0001, hissStart);
            linRamp(hissG.gain, 0.115, hissStart + 0.075);
            expRamp(hissG.gain, 0.0001, hissEnd);

            hiss.connect(hissHP);
            hissHP.connect(hissBP);
            hissBP.connect(hissG);
            hissG.connect(failBus);
            hiss.start(hissStart, Math.random() * 0.7, 0.54);
        });
    }

    // -------------------------------------------------------------------------
    // 5. 持续音：风箱鼓风 (playBellows) & 第 3 锤蓄势 (playChargeHum)
    // -------------------------------------------------------------------------

    function playBellows(durationSec) {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const dur = clamp(durationSec != null ? durationSec : 0.95, 0.22, 6.0);
            const now = audioCtx.currentTime + 0.003;
            const end = now + dur;
            const trackedNodes = [];

            const contGain = audioCtx.createGain();
            setParam(contGain.gain, 0.0001, now);
            linRamp(contGain.gain, 1.0, now + Math.min(0.08, dur * 0.2));
            setParam(contGain.gain, 1.0, Math.max(now + 0.09, end - 0.14));
            linRamp(contGain.gain, 0.0001, end);
            routeWithReverb(audioCtx, contGain, 0.95, 0.08);

            // (A) 清爽空气流动感风箱呼啸（高通 260Hz，彻底隔绝闷浊低频轰鸣）
            const airSrc = createNoiseSource(audioCtx, true, true);
            const airHP = audioCtx.createBiquadFilter();
            airHP.type = 'highpass';
            airHP.frequency.value = 260;

            const airBP = audioCtx.createBiquadFilter();
            airBP.type = 'bandpass';
            airBP.Q.value = 1.55;
            setParam(airBP.frequency, 480, now);
            expRamp(airBP.frequency, 1580, now + dur * 0.56);
            expRamp(airBP.frequency, 880, end);

            const airG = audioCtx.createGain();
            setParam(airG.gain, 0.0001, now);
            linRamp(airG.gain, 0.28, now + dur * 0.42);
            linRamp(airG.gain, 0.0001, end);

            airSrc.connect(airHP);
            airHP.connect(airBP);
            airBP.connect(airG);
            airG.connect(contGain);
            airSrc.start(now);
            airSrc.stop(end + 0.05);
            trackedNodes.push(airSrc);

            // 轻柔上层气流丝丝风声
            const breezeSrc = createNoiseSource(audioCtx, false, true);
            const breezeBP = audioCtx.createBiquadFilter();
            breezeBP.type = 'bandpass';
            breezeBP.frequency.value = 2750;
            breezeBP.Q.value = 1.3;
            const breezeG = audioCtx.createGain();
            setParam(breezeG.gain, 0.0001, now);
            linRamp(breezeG.gain, 0.075, now + dur * 0.5);
            linRamp(breezeG.gain, 0.0001, end);

            breezeSrc.connect(breezeBP);
            breezeBP.connect(breezeG);
            breezeG.connect(contGain);
            breezeSrc.start(now);
            breezeSrc.stop(end + 0.05);
            trackedNodes.push(breezeSrc);

            // (B) 清脆炭火噼啪声
            let ct = now + 0.05;
            while (ct < end - 0.06) {
                const pop = createNoiseSource(audioCtx, false, false);
                const popBP = audioCtx.createBiquadFilter();
                popBP.type = 'bandpass';
                popBP.frequency.value = 3000 + Math.random() * 3400;
                popBP.Q.value = 3.0 + Math.random() * 1.8;

                const progress = (ct - now) / dur;
                const intensity = 0.065 + Math.sin(Math.min(1, progress) * Math.PI) * 0.095;
                const popDur = 0.005 + Math.random() * 0.006;

                const popG = audioCtx.createGain();
                setParam(popG.gain, 0.0001, ct);
                linRamp(popG.gain, intensity, ct + 0.001);
                expRamp(popG.gain, 0.0001, ct + popDur);

                pop.connect(popBP);
                popBP.connect(popG);
                popG.connect(contGain);
                pop.start(ct, Math.random() * 1.1, popDur + 0.006);
                trackedNodes.push(pop);

                ct += 0.065 + Math.random() * 0.085;
            }

            registerContinuous(contGain, trackedNodes, end + 0.06);
        });
    }

    function playChargeHum(durationSec) {
        safeTry(() => {
            const audioCtx = readyToPlay();
            if (!audioCtx) return;

            const dur = clamp(durationSec != null ? durationSec : 0.85, 0.2, 5.0);
            const now = audioCtx.currentTime + 0.003;
            const end = now + dur;
            const trackedNodes = [];

            // 第 3 锤开锋彩蛋前：清亮上扬的金属剑鸣蓄势颤音（绝无低沉嗡嗡声）
            const contGain = audioCtx.createGain();
            setParam(contGain.gain, 0.0001, now);
            linRamp(contGain.gain, 0.92, now + dur * 0.86);
            linRamp(contGain.gain, 0.0001, end);

            const hp = audioCtx.createBiquadFilter();
            hp.type = 'highpass';
            hp.frequency.value = 650;
            contGain.connect(hp);
            routeWithReverb(audioCtx, hp, 0.88, 0.34);

            // 颤音 LFO（速率随蓄势加快：6Hz -> 14.5Hz）
            const lfo = audioCtx.createOscillator();
            lfo.type = 'sine';
            setParam(lfo.frequency, 6.0, now);
            expRamp(lfo.frequency, 14.5, end);
            lfo.start(now);
            lfo.stop(end + 0.05);
            trackedNodes.push(lfo);

            // 清亮双振子剑鸣主频上扬：880Hz -> 1390Hz（无缝衔接第 3 锤 1410Hz）
            const layers = [
                { f0: 880, f1: 1390, detune: -2.2, amp: 0.11, vib: 8.0 },
                { f0: 880, f1: 1390, detune: 2.2, amp: 0.11, vib: 8.0 },
                { f0: 1760, f1: 2780, detune: 0, amp: 0.072, vib: 14.0 },
                { f0: 2640, f1: 4170, detune: 0, amp: 0.038, vib: 18.0 }
            ];

            for (let i = 0; i < layers.length; i++) {
                const l = layers[i];
                const osc = audioCtx.createOscillator();
                const lg = audioCtx.createGain();
                const vibG = audioCtx.createGain();

                osc.type = 'sine';
                setParam(osc.frequency, l.f0 + l.detune, now);
                expRamp(osc.frequency, l.f1 + l.detune, end);

                setParam(vibG.gain, l.vib * 0.35, now);
                linRamp(vibG.gain, l.vib, end);
                lfo.connect(vibG);
                vibG.connect(osc.frequency);

                setParam(lg.gain, 0.0001, now);
                expRamp(lg.gain, l.amp, now + dur * 0.85);
                linRamp(lg.gain, 0.0001, end);

                osc.connect(lg);
                lg.connect(contGain);
                osc.start(now);
                osc.stop(end + 0.05);
                trackedNodes.push(osc);
            }

            // 极轻高频锋芒气旋上扫
            const air = createNoiseSource(audioCtx, false, true);
            const airBP = audioCtx.createBiquadFilter();
            airBP.type = 'bandpass';
            airBP.Q.value = 3.8;
            setParam(airBP.frequency, 2800, now);
            expRamp(airBP.frequency, 5900, end);

            const airG = audioCtx.createGain();
            setParam(airG.gain, 0.0001, now);
            linRamp(airG.gain, 0.042, now + dur * 0.85);
            linRamp(airG.gain, 0.0001, end);

            air.connect(airBP);
            airBP.connect(airG);
            airG.connect(contGain);
            air.start(now);
            air.stop(end + 0.05);
            trackedNodes.push(air);

            registerContinuous(contGain, trackedNodes, end + 0.06);
        });
    }

    // -------------------------------------------------------------------------
    // 导出 window.ForgeAudio
    // -------------------------------------------------------------------------

    const ForgeAudio = {
        preload: preload,
        unlock: unlock,
        syncMute: syncMute,
        fadeOutContinuous: fadeOutContinuous,
        playBellows: playBellows,
        playHammerHit: playHammerHit,
        playChargeHum: playChargeHum,
        playRevealOk: playRevealOk,
        playRevealUpgrade: playRevealUpgrade,
        playRevealLegendary: playRevealLegendary,
        playRevealReroll: playRevealReroll,
        playRevealFail: playRevealFail,
        playSkipTap: playSkipTap,
        playTakeItem: playTakeItem
    };

    if (root) {
        root.ForgeAudio = ForgeAudio;
    }
})(typeof window !== 'undefined' ? window : globalThis);
