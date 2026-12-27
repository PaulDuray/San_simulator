/*
 * 《三国演武场》博物馆级国风器物与锻炉矢量原画模块 (ForgeArt)
 * 纯原生 ES6 · 零外部依赖 · 全局唯一 SVG Defs ID (ffx-art-*)
 * 暴露全局接口：window.ForgeArt
 */
(function (global) {
  'use strict';

  /* ==========================================================================
   * 1. 双层古风青石砖砌铸剑炉 SVG（统一 viewBox="0 0 320 240"）
   *    拱口严格对齐：x=102..218 (宽 116), y=94..204 (高 110), 拱心 (160, 150)
   *    中间夹入 canvas.forge-fire-canvas 实时流体火焰
   * ========================================================================== */

  const FURNACE_BACK_SVG = `<svg class="furnace-svg furnace-back-svg" viewBox="0 0 320 240" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-fb-vault" cx="50%" cy="76%" r="64%">
      <stop offset="0%" stop-color="#3c170b"/>
      <stop offset="38%" stop-color="#210d07"/>
      <stop offset="72%" stop-color="#110907"/>
      <stop offset="100%" stop-color="#070504"/>
    </radialGradient>
    <linearGradient id="ffx-art-fb-soot" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#050404" stop-opacity="0.96"/>
      <stop offset="46%" stop-color="#0c0705" stop-opacity="0.58"/>
      <stop offset="100%" stop-color="#1c0a05" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="ffx-art-fb-glow" cx="50%" cy="84%" r="62%">
      <stop offset="0%" stop-color="#ff9a2e" stop-opacity="0.82"/>
      <stop offset="32%" stop-color="#e34d14" stop-opacity="0.58"/>
      <stop offset="68%" stop-color="#8c1f0c" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#260804" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ffx-art-fb-wall-l" cx="0%" cy="75%" r="72%">
      <stop offset="0%" stop-color="#d44b15" stop-opacity="0.42"/>
      <stop offset="65%" stop-color="#6e1d0b" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#1a0905" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ffx-art-fb-wall-r" cx="100%" cy="75%" r="72%">
      <stop offset="0%" stop-color="#d44b15" stop-opacity="0.42"/>
      <stop offset="65%" stop-color="#6e1d0b" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#1a0905" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="ffx-art-fb-bed" cx="50%" cy="56%" r="54%">
      <stop offset="0%" stop-color="#ffd561"/>
      <stop offset="34%" stop-color="#f26b1b"/>
      <stop offset="72%" stop-color="#9e250e"/>
      <stop offset="100%" stop-color="#2c0b06" stop-opacity="0.9"/>
    </radialGradient>
    <linearGradient id="ffx-art-fb-coal-dark" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#3c2017"/>
      <stop offset="48%" stop-color="#21100c"/>
      <stop offset="100%" stop-color="#120806"/>
    </linearGradient>
    <linearGradient id="ffx-art-fb-coal-hot" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#7c2812"/>
      <stop offset="55%" stop-color="#3a120a"/>
      <stop offset="100%" stop-color="#1b0906"/>
    </linearGradient>
    <linearGradient id="ffx-art-fb-coal-char" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#4e2416"/>
      <stop offset="55%" stop-color="#26110c"/>
      <stop offset="100%" stop-color="#120705"/>
    </linearGradient>
    <clipPath id="ffx-art-fb-clip">
      <path d="M96 208 L96 147 C96 110 124 88 160 88 C196 88 224 110 224 147 L224 208 Z"/>
    </clipPath>
  </defs>

  <g clip-path="url(#ffx-art-fb-clip)">
    <!-- 深邃炉膛拱室后壁 -->
    <rect x="94" y="86" width="132" height="124" fill="url(#ffx-art-fb-vault)"/>

    <!-- 炉膛弧面暗砖砌筑肌理（近大远小弧形灰缝） -->
    <g stroke="#080504" stroke-width="1.25" fill="none" opacity="0.88">
      <path d="M98 118 Q160 112 222 118"/>
      <path d="M96 132 Q160 127 224 132"/>
      <path d="M96 147 Q160 143 224 147"/>
      <path d="M96 162 Q160 159 224 162"/>
      <path d="M96 177 Q160 175 224 177"/>
      <path d="M96 191 Q160 190 224 191"/>
      <!-- 错缝立砖缝 -->
      <path d="M124 116 L123 130 M152 115 L152 129 M180 115 L181 129 M202 117 L203 131"/>
      <path d="M111 131 L110 146 M138 130 L138 145 M166 129 L166 144 M194 130 L195 145"/>
      <path d="M122 146 L122 161 M150 145 L150 160 M178 145 L178 160 M205 146 L205 161"/>
      <path d="M112 161 L112 176 M140 160 L140 175 M168 160 L168 175 M194 161 L194 176"/>
      <path d="M126 176 L126 190 M156 175 L156 190 M184 176 L184 190"/>
    </g>

    <!-- 砖面上沿微弱火光漫反射棱线 -->
    <g stroke="#8a3214" stroke-width="0.7" fill="none" opacity="0.34">
      <path d="M106 148.4 Q160 144.4 214 148.4"/>
      <path d="M104 163.4 Q160 160.4 216 163.4"/>
      <path d="M104 178.4 Q160 176.4 216 178.4"/>
    </g>

    <!-- 炉膛顶棚烟道熏黑罩层 -->
    <path d="M94 86 L226 86 L226 154 C206 138 184 128 160 128 C136 128 114 138 94 154 Z" fill="url(#ffx-art-fb-soot)"/>
    <!-- 深处排烟暗口 -->
    <ellipse cx="160" cy="106" rx="28" ry="11" fill="#040303" opacity="0.78"/>

    <!-- 拱膛受热红橙反光层（由状态动画驱动明暗） -->
    <g class="furnace-cavity-glow">
      <path d="M96 208 L96 147 C96 110 124 88 160 88 C196 88 224 110 224 147 L224 208 Z" fill="url(#ffx-art-fb-glow)"/>
      <path d="M96 204 L96 138 L128 148 L124 204 Z" fill="url(#ffx-art-fb-wall-l)"/>
      <path d="M224 204 L224 138 L192 148 L196 204 Z" fill="url(#ffx-art-fb-wall-r)"/>
      <!-- 拱顶内壁赤橙弧光 -->
      <path d="M108 148 C108 118 131 99 160 99 C189 99 212 118 212 148" fill="none" stroke="#ff6c22" stroke-width="2.4" stroke-opacity="0.26"/>
    </g>

    <!-- 炉底错落灼红炭块堆（16 块不规则立体炭块 + 炽热炭缝火芯） -->
    <g class="furnace-coals">
      <!-- 底层熔融炭床红晕 -->
      <ellipse cx="160" cy="198" rx="60" ry="15" fill="url(#ffx-art-fb-bed)"/>

      <!-- 后排深红炽热炭块（5 块） -->
      <polygon points="103,195 112,184 126,186 130,196 112,199" fill="url(#ffx-art-fb-coal-hot)" stroke="#d84716" stroke-width="0.9"/>
      <polygon points="124,191 135,179 150,181 153,193 134,196" fill="url(#ffx-art-fb-coal-hot)" stroke="#f56e1e" stroke-width="1"/>
      <polygon points="148,189 161,176 176,180 177,192 157,195" fill="url(#ffx-art-fb-coal-hot)" stroke="#ff8e2b" stroke-width="1.1"/>
      <polygon points="173,191 186,179 200,183 201,195 182,197" fill="url(#ffx-art-fb-coal-hot)" stroke="#ef631a" stroke-width="1"/>
      <polygon points="196,195 207,185 219,188 221,199 204,200" fill="url(#ffx-art-fb-coal-hot)" stroke="#c73d14" stroke-width="0.9"/>

      <!-- 中排棱角炭块（6 块） -->
      <polygon points="99,202 107,190 121,192 125,202 110,206" fill="url(#ffx-art-fb-coal-char)" stroke="#b33412" stroke-width="0.85"/>
      <polygon points="118,200 129,187 144,188 148,200 131,204" fill="url(#ffx-art-fb-coal-dark)" stroke="#e65819" stroke-width="0.95"/>
      <polygon points="141,198 153,184 169,186 172,198 154,203" fill="url(#ffx-art-fb-coal-char)" stroke="#ff8826" stroke-width="1.05"/>
      <polygon points="165,199 178,185 193,189 194,201 176,204" fill="url(#ffx-art-fb-coal-dark)" stroke="#ec601a" stroke-width="0.95"/>
      <polygon points="188,201 199,189 213,192 216,202 199,206" fill="url(#ffx-art-fb-coal-char)" stroke="#c43d14" stroke-width="0.85"/>
      <polygon points="151,191 160,182 168,189 162,196" fill="#4f1a0d" stroke="#ffae3d" stroke-width="0.9"/>

      <!-- 前排黑褐龟裂炭壳（5 块） -->
      <polygon points="106,206 116,196 131,198 135,206" fill="url(#ffx-art-fb-coal-dark)" stroke="#75210d" stroke-width="0.8"/>
      <polygon points="130,206 142,194 157,196 161,206" fill="url(#ffx-art-fb-coal-dark)" stroke="#b83a14" stroke-width="0.85"/>
      <polygon points="154,206 165,193 181,195 184,206" fill="url(#ffx-art-fb-coal-dark)" stroke="#c74315" stroke-width="0.85"/>
      <polygon points="178,206 190,195 204,197 208,206" fill="url(#ffx-art-fb-coal-dark)" stroke="#8c2910" stroke-width="0.8"/>
      <polygon points="199,206 208,197 219,199 221,206" fill="#1b0a07" stroke="#631b0b" stroke-width="0.75"/>

      <!-- 炭块表面龟裂暗纹 -->
      <g stroke="#0e0504" stroke-width="0.8" fill="none" opacity="0.85">
        <path d="M126 194 L132 198 L138 195"/>
        <path d="M148 192 L156 197 L164 194"/>
        <path d="M174 193 L182 198 L188 194"/>
        <path d="M113 199 L121 202 M195 198 L202 202"/>
      </g>

      <!-- 炽橙白热炭缝火芯（呼吸闪烁层） -->
      <g class="coal-embers">
        <g fill="none" stroke-linecap="round" stroke-linejoin="round">
          <path d="M114 196 L123 190 L133 194 L144 185 L156 191 L169 183 L182 192 L195 187 L206 195"
                stroke="#ff6a18" stroke-width="2.4" stroke-opacity="0.72"/>
          <path d="M121 202 L134 195 L146 201 L160 193 L175 200 L189 195 L201 202"
                stroke="#ff8c24" stroke-width="1.7" stroke-opacity="0.78"/>
          <path d="M135 191 L144 185 L156 191 L168 184 L179 191"
                stroke="#ffe68a" stroke-width="1.15" stroke-opacity="0.92"/>
          <path d="M149 197 L160 193 L171 197"
                stroke="#fff7cf" stroke-width="0.95" stroke-opacity="0.94"/>
        </g>
        <!-- 炽白火芯点缀 -->
        <polygon points="139,189 144,184 148,189 143,192" fill="#ffd96b" opacity="0.92"/>
        <polygon points="156,186 161,181 166,187 160,190" fill="#fff5c7" opacity="0.96"/>
        <polygon points="172,189 178,184 182,190 176,192" fill="#ffbe4a" opacity="0.9"/>
        <circle cx="127" cy="193" r="1.5" fill="#ffb845" opacity="0.88"/>
        <circle cx="151" cy="195" r="1.8" fill="#fff4c4" opacity="0.94"/>
        <circle cx="169" cy="194" r="1.6" fill="#ffdf7a" opacity="0.9"/>
        <circle cx="192" cy="192" r="1.4" fill="#ffa336" opacity="0.85"/>
        <circle cx="160" cy="189" r="1.2" fill="#ffffff" opacity="0.92"/>
      </g>
    </g>
  </g>
</svg>`;

  const FURNACE_FRONT_SVG = `<svg class="furnace-svg furnace-front-svg" viewBox="0 0 320 240" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
  <defs>
    <linearGradient id="ffx-art-ff-stone" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#4e463e"/>
      <stop offset="32%" stop-color="#3a332d"/>
      <stop offset="72%" stop-color="#26211d"/>
      <stop offset="100%" stop-color="#171411"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-stone-side" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#221e1a"/>
      <stop offset="48%" stop-color="#3d362f"/>
      <stop offset="100%" stop-color="#1c1814"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-voussoir" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#695e52"/>
      <stop offset="48%" stop-color="#453d35"/>
      <stop offset="100%" stop-color="#25201c"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-keystone" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#7c6f60"/>
      <stop offset="55%" stop-color="#52483e"/>
      <stop offset="100%" stop-color="#302822"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-iron" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#4b453f"/>
      <stop offset="42%" stop-color="#292521"/>
      <stop offset="100%" stop-color="#13110f"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-bronze" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#695130"/>
      <stop offset="28%" stop-color="#b58f54"/>
      <stop offset="50%" stop-color="#dec082"/>
      <stop offset="74%" stop-color="#a88248"/>
      <stop offset="100%" stop-color="#5e4728"/>
    </linearGradient>
    <radialGradient id="ffx-art-ff-rivet" cx="35%" cy="32%" r="65%">
      <stop offset="0%" stop-color="#f0d599"/>
      <stop offset="55%" stop-color="#9c7942"/>
      <stop offset="100%" stop-color="#402e16"/>
    </radialGradient>
    <linearGradient id="ffx-art-ff-jamb-l" x1="100%" y1="50%" x2="0%" y2="50%">
      <stop offset="0%" stop-color="#ff6e1f" stop-opacity="0.48"/>
      <stop offset="45%" stop-color="#b83b12" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-jamb-r" x1="0%" y1="50%" x2="100%" y2="50%">
      <stop offset="0%" stop-color="#ff6e1f" stop-opacity="0.48"/>
      <stop offset="45%" stop-color="#b83b12" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-sill-glow" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#7a2c12" stop-opacity="0.1"/>
      <stop offset="25%" stop-color="#e3641e" stop-opacity="0.65"/>
      <stop offset="50%" stop-color="#ffbe57" stop-opacity="0.88"/>
      <stop offset="75%" stop-color="#e3641e" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="#7a2c12" stop-opacity="0.1"/>
    </linearGradient>
    <linearGradient id="ffx-art-ff-grate" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#5e2a16"/>
      <stop offset="32%" stop-color="#1d1815"/>
      <stop offset="68%" stop-color="#14110f"/>
      <stop offset="100%" stop-color="#6b3018"/>
    </linearGradient>
  </defs>

  <!-- 1. 顶部重檐烟囱与玄铁压板 -->
  <g class="furnace-hood">
    <!-- 烟囱石颈 -->
    <path d="M104 54 L112 22 L208 22 L216 54 Z" fill="url(#ffx-art-ff-stone)" stroke="#0d0a08" stroke-width="1.5"/>
    <!-- 烟囱石缝 -->
    <path d="M109 36 L211 36 M106 46 L214 46" stroke="#110e0b" stroke-width="1.2" opacity="0.85"/>
    <path d="M138 22 L136 36 M182 22 L184 36 M124 36 L122 46 M160 36 L160 46 M196 36 L198 46" stroke="#110e0b" stroke-width="1.1" opacity="0.78"/>
    <!-- 顶檐玄铁压板（微翘重檐造型） -->
    <path d="M98 20 L106 12 L214 12 L222 20 L218 25 L102 25 Z" fill="url(#ffx-art-ff-iron)" stroke="#0c0907" stroke-width="1.5" stroke-linejoin="round"/>
    <path d="M108 14 L212 14" stroke="#857867" stroke-width="1" opacity="0.52"/>
    <!-- 重檐古铜额条与铆钉 -->
    <rect x="112" y="18.2" width="96" height="3.2" rx="1" fill="url(#ffx-art-ff-bronze)" opacity="0.82"/>
    <circle cx="120" cy="19.8" r="1.5" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="140" cy="19.8" r="1.5" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="160" cy="19.8" r="1.8" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="180" cy="19.8" r="1.5" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="200" cy="19.8" r="1.5" fill="url(#ffx-art-ff-rivet)"/>
    <!-- 顶脊云头压兽 -->
    <path d="M148 12 L153 6 L167 6 L172 12 Z" fill="url(#ffx-art-ff-iron)" stroke="#0d0a08" stroke-width="1.2"/>
    <path d="M154 9 L166 9" stroke="url(#ffx-art-ff-bronze)" stroke-width="1.2"/>

    <!-- 下层玄铁出檐压盖 -->
    <path d="M62 56 L74 46 L246 46 L258 56 L254 63 L66 63 Z" fill="url(#ffx-art-ff-iron)" stroke="#0c0907" stroke-width="1.6" stroke-linejoin="round"/>
    <path d="M76 48.2 L244 48.2" stroke="#8e7f6c" stroke-width="1.1" opacity="0.48"/>
    <rect x="76" y="54.2" width="168" height="3.8" rx="1.2" fill="url(#ffx-art-ff-bronze)" opacity="0.72"/>
    <circle cx="84" cy="56.1" r="1.7" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="114" cy="56.1" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="160" cy="56.1" r="2" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="206" cy="56.1" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="236" cy="56.1" r="1.7" fill="url(#ffx-art-ff-rivet)"/>
  </g>

  <!-- 2. 主青石炉体（evenodd 完全镂空中央拱口，供流体火焰透出） -->
  <path fill-rule="evenodd"
        d="M42 214 L52 72 C53 64 60 61 70 61 L250 61 C260 61 267 64 268 72 L278 214 Z
           M102 204 L102 148 C102 114 128 94 160 94 C192 94 218 114 218 148 L218 204 Z"
        fill="url(#ffx-art-ff-stone)" stroke="#0d0a08" stroke-width="1.8" stroke-linejoin="round"/>

  <!-- 3. 错缝青石砖块、色差贴面与风化微裂纹 -->
  <g class="furnace-masonry">
    <!-- 微妙砖块色差，增加沧桑手工质感 -->
    <polygon points="52,78 92,78 91,98 51,98" fill="#473f37" opacity="0.48"/>
    <polygon points="228,78 268,78 269,98 229,98" fill="#463e36" opacity="0.45"/>
    <polygon points="48,120 84,120 83,144 47,144" fill="#322c26" opacity="0.55"/>
    <polygon points="236,120 272,120 273,144 237,144" fill="#302a24" opacity="0.55"/>
    <polygon points="50,168 88,168 88,192 48,192" fill="#413931" opacity="0.42"/>
    <polygon points="232,168 270,168 272,192 232,192" fill="#3f372f" opacity="0.42"/>
    <polygon points="74,62 112,62 110,78 72,78" fill="#52483f" opacity="0.36"/>
    <polygon points="208,62 246,62 248,78 210,78" fill="#4d443b" opacity="0.36"/>

    <!-- 横向灰缝暗线（避开拱口） -->
    <g stroke="#110e0b" stroke-width="1.45" opacity="0.88" fill="none">
      <path d="M52 78 L142 78 M178 78 L268 78"/>
      <path d="M51 98 L108 98 M212 98 L269 98"/>
      <path d="M49 120 L94 120 M226 120 L271 120"/>
      <path d="M47 144 L89 144 M231 144 L273 144"/>
      <path d="M46 168 L90 168 M230 168 L274 168"/>
      <path d="M44 192 L90 192 M230 192 L276 192"/>
    </g>

    <!-- 纵向错缝暗线 -->
    <g stroke="#110e0b" stroke-width="1.25" opacity="0.82" fill="none">
      <path d="M88 61 L87 78 M124 61 L123 78 M196 61 L197 78 M232 61 L233 78"/>
      <path d="M72 78 L71 98 M104 78 L103 96 M216 78 L217 96 M248 78 L249 98"/>
      <path d="M64 98 L63 120 M86 98 L85 120 M234 98 L235 120 M256 98 L257 120"/>
      <path d="M76 120 L75 144 M244 120 L245 144"/>
      <path d="M62 144 L61 168 M258 144 L259 168"/>
      <path d="M78 168 L77 192 M242 168 L243 192"/>
      <path d="M65 192 L64 214 M255 192 L256 214"/>
    </g>

    <!-- 石砖上缘微弱受光棱线与风化裂纹 -->
    <g stroke="#857869" stroke-width="0.7" opacity="0.28" fill="none">
      <path d="M53 79.4 L140 79.4 M180 79.4 L267 79.4"/>
      <path d="M52 99.4 L106 99.4 M214 99.4 L268 99.4"/>
      <path d="M50 121.4 L92 121.4 M228 121.4 L270 121.4"/>
      <path d="M48 145.4 L88 145.4 M232 145.4 L272 145.4"/>
      <path d="M47 169.4 L88 169.4 M232 169.4 L273 169.4"/>
    </g>
    <g stroke="#0e0b09" stroke-width="0.85" opacity="0.65" fill="none" stroke-linecap="round">
      <path d="M77 83 L81 89 L79 94"/>
      <path d="M242 84 L238 91 L241 96"/>
      <path d="M58 152 L64 156 L62 162"/>
      <path d="M262 174 L256 179 L259 185"/>
    </g>

    <!-- 炉口内侧石壁火光映射反光 -->
    <path d="M88 148 L102 148 L102 204 L88 204 Z" fill="url(#ffx-art-ff-jamb-l)"/>
    <path d="M218 148 L232 148 L232 204 L218 204 Z" fill="url(#ffx-art-ff-jamb-r)"/>
  </g>

  <!-- 4. 双层石砌楔形拱券石（11 块放射状券砖 + 雕纹顶石 Keystone） -->
  <g class="furnace-arch-stones">
    <!-- 外券阴刻眉框 -->
    <path d="M84 206 L84 147 C84 103 117 76 160 76 C203 76 236 103 236 147 L236 206 L229 206 L229 147 C229 107 199 83 160 83 C121 83 91 107 91 147 L91 206 Z"
          fill="#2d2722" stroke="#0e0b08" stroke-width="1.3"/>

    <!-- 主拱券石环（evenodd 中空） -->
    <path fill-rule="evenodd"
          d="M89 205 L89 148 C89 106 120 81 160 81 C200 81 231 106 231 148 L231 205 Z
             M102 205 L102 148 C102 114 128 94 160 94 C192 94 218 114 218 148 L218 205 Z"
          fill="url(#ffx-art-ff-voussoir)" stroke="#0e0b08" stroke-width="1.5" stroke-linejoin="round"/>

    <!-- 左右立券石块横缝 -->
    <g stroke="#120e0b" stroke-width="1.35">
      <line x1="89" y1="166" x2="102" y2="166"/>
      <line x1="89" y1="185" x2="102" y2="185"/>
      <line x1="218" y1="166" x2="231" y2="166"/>
      <line x1="218" y1="185" x2="231" y2="185"/>
      <!-- 放射状楔形券砖接缝（左 5 缝，右 5 缝） -->
      <line x1="89" y1="148" x2="102" y2="148"/>
      <line x1="92" y1="129" x2="105" y2="133"/>
      <line x1="100" y1="111" x2="112" y2="119"/>
      <line x1="113" y1="96" x2="123" y2="107"/>
      <line x1="131" y1="86" x2="138" y2="98"/>
      <line x1="231" y1="148" x2="218" y2="148"/>
      <line x1="228" y1="129" x2="215" y2="133"/>
      <line x1="220" y1="111" x2="208" y2="119"/>
      <line x1="207" y1="96" x2="197" y2="107"/>
      <line x1="189" y1="86" x2="182" y2="98"/>
    </g>

    <!-- 楔形拱券石明暗受光面微调 -->
    <polygon points="101,111 113,97 122,107 112,118" fill="#6b5e50" opacity="0.32"/>
    <polygon points="219,111 207,97 198,107 208,118" fill="#5e5246" opacity="0.28"/>
    <polygon points="131,86 148,82 150,95 138,98" fill="#706253" opacity="0.35"/>
    <polygon points="189,86 172,82 170,95 182,98" fill="#635648" opacity="0.3"/>

    <!-- 拱口内缘受火暖橙反光唇线 -->
    <path d="M102.6 203 L102.6 148 C102.6 114.6 128.4 94.6 160 94.6 C191.6 94.6 217.4 114.6 217.4 148 L217.4 203"
          fill="none" stroke="#ff7c29" stroke-width="1.35" stroke-opacity="0.45"/>

    <!-- 中央突出楔形顶石（Keystone）与回纹雕饰 -->
    <path d="M147 73 L173 73 L170 96 L150 96 Z" fill="url(#ffx-art-ff-keystone)" stroke="#0d0a08" stroke-width="1.5" stroke-linejoin="round"/>
    <path d="M149 75 L171 75" stroke="#a69580" stroke-width="1" opacity="0.55"/>
    <path d="M154 81 L166 81 L164 90 L156 90 Z" fill="none" stroke="url(#ffx-art-ff-bronze)" stroke-width="1" opacity="0.78"/>
    <circle cx="160" cy="85.5" r="2" fill="url(#ffx-art-ff-rivet)"/>
  </g>

  <!-- 5. 两侧立柱石墩、锻铁束箍与古铜拉环 -->
  <g class="furnace-buttresses">
    <!-- 左石墩与铁箍 -->
    <path d="M30 214 L38 112 L52 104 L54 214 Z" fill="url(#ffx-art-ff-stone-side)" stroke="#0d0a08" stroke-width="1.5" stroke-linejoin="round"/>
    <line x1="36" y1="146" x2="53" y2="146" stroke="#110e0b" stroke-width="1.3"/>
    <line x1="33" y1="180" x2="54" y2="180" stroke="#110e0b" stroke-width="1.3"/>
    <rect x="33" y="138" width="54" height="7" rx="1.2" fill="url(#ffx-art-ff-iron)" stroke="#0c0907" stroke-width="1.2"/>
    <circle cx="42" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="62" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="80" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <!-- 左侧古铜兽衔铁环 -->
    <circle cx="71" cy="112" r="5.5" fill="url(#ffx-art-ff-iron)" stroke="#0e0b08" stroke-width="1.2"/>
    <circle cx="71" cy="112" r="2.2" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="71" cy="121" r="6.8" fill="none" stroke="#85683d" stroke-width="2.1"/>
    <circle cx="71" cy="121" r="6.8" fill="none" stroke="#d4b374" stroke-width="0.7" stroke-dasharray="9 14" opacity="0.68"/>

    <!-- 右石墩与铁箍 -->
    <path d="M290 214 L282 112 L268 104 L266 214 Z" fill="url(#ffx-art-ff-stone-side)" stroke="#0d0a08" stroke-width="1.5" stroke-linejoin="round"/>
    <line x1="267" y1="146" x2="284" y2="146" stroke="#110e0b" stroke-width="1.3"/>
    <line x1="266" y1="180" x2="287" y2="180" stroke="#110e0b" stroke-width="1.3"/>
    <rect x="233" y="138" width="54" height="7" rx="1.2" fill="url(#ffx-art-ff-iron)" stroke="#0c0907" stroke-width="1.2"/>
    <circle cx="240" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="258" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="278" cy="141.5" r="1.6" fill="url(#ffx-art-ff-rivet)"/>
    <!-- 右侧古铜兽衔铁环 -->
    <circle cx="249" cy="112" r="5.5" fill="url(#ffx-art-ff-iron)" stroke="#0e0b08" stroke-width="1.2"/>
    <circle cx="249" cy="112" r="2.2" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="249" cy="121" r="6.8" fill="none" stroke="#85683d" stroke-width="2.1"/>
    <circle cx="249" cy="121" r="6.8" fill="none" stroke="#d4b374" stroke-width="0.7" stroke-dasharray="9 14" opacity="0.68"/>
  </g>

  <!-- 6. 炉膛下缘低矮锻铁护栏 / 半高炉栅（不遮挡火焰主体，强化景深） -->
  <g class="furnace-grate">
    <!-- 细横铁档 -->
    <rect x="101" y="191" width="118" height="3.2" rx="1" fill="#181310" stroke="#090706" stroke-width="0.9"/>
    <line x1="103" y1="191.6" x2="217" y2="191.6" stroke="#c9511a" stroke-width="0.7" opacity="0.52"/>
    <!-- 4 根立式锻铁栅条 -->
    <path d="M122 204 L122 182 L124 178 L126 182 L126 204 Z" fill="url(#ffx-art-ff-grate)" stroke="#0a0807" stroke-width="0.9"/>
    <path d="M146 204 L146 180 L148 176 L150 180 L150 204 Z" fill="url(#ffx-art-ff-grate)" stroke="#0a0807" stroke-width="0.9"/>
    <path d="M170 204 L170 180 L172 176 L174 180 L174 204 Z" fill="url(#ffx-art-ff-grate)" stroke="#0a0807" stroke-width="0.9"/>
    <path d="M194 204 L194 182 L196 178 L198 182 L198 204 Z" fill="url(#ffx-art-ff-grate)" stroke="#0a0807" stroke-width="0.9"/>
  </g>

  <!-- 7. 炉口下沿锻铁托台与厚重青石基座 -->
  <g class="furnace-hearth-base">
    <!-- 炉口锻铁托台唇板 -->
    <path d="M88 203 L232 203 L238 214 L82 214 Z" fill="url(#ffx-art-ff-iron)" stroke="#0c0907" stroke-width="1.5" stroke-linejoin="round"/>
    <line x1="94" y1="204.5" x2="226" y2="204.5" stroke="url(#ffx-art-ff-sill-glow)" stroke-width="1.8"/>
    <circle cx="96" cy="209" r="1.5" fill="url(#ffx-art-ff-rivet)"/>
    <circle cx="224" cy="209" r="1.5" fill="url(#ffx-art-ff-rivet)"/>

    <!-- 阶梯青石炉座 -->
    <path d="M18 214 L302 214 L306 232 L14 232 Z" fill="url(#ffx-art-ff-stone)" stroke="#0c0907" stroke-width="1.6" stroke-linejoin="round"/>
    <path d="M22 216 L298 216" stroke="#7c6e5c" stroke-width="0.9" opacity="0.34"/>
    <path d="M74 214 L73 232 M132 214 L132 232 M188 214 L188 232 M246 214 L247 232" stroke="#110e0b" stroke-width="1.3" opacity="0.82"/>
    <!-- 基座接地暗影 -->
    <ellipse cx="160" cy="235" rx="146" ry="4.5" fill="#060504" opacity="0.68"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 2. 传统雕塑感玄铁锻造铁砧与老榆木墩台 SVG（viewBox="0 0 280 120"）
   * ========================================================================== */

  const ANVIL_SVG = `<svg class="forge-anvil-svg anvil-svg" viewBox="0 0 280 120" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-anv-shadow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#050403" stop-opacity="0.86"/>
      <stop offset="68%" stop-color="#080605" stop-opacity="0.52"/>
      <stop offset="100%" stop-color="#080605" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ffx-art-anv-wood" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#22170e"/>
      <stop offset="22%" stop-color="#45301f"/>
      <stop offset="52%" stop-color="#543b25"/>
      <stop offset="82%" stop-color="#332215"/>
      <stop offset="100%" stop-color="#19100a"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-hoop" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#1a1714"/>
      <stop offset="30%" stop-color="#4d453d"/>
      <stop offset="55%" stop-color="#695e52"/>
      <stop offset="82%" stop-color="#302b26"/>
      <stop offset="100%" stop-color="#14110f"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-face" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#696056"/>
      <stop offset="22%" stop-color="#9c9080"/>
      <stop offset="48%" stop-color="#c4b59e"/>
      <stop offset="76%" stop-color="#877b6d"/>
      <stop offset="100%" stop-color="#4d463e"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-horn" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#b0a28e"/>
      <stop offset="30%" stop-color="#6e6459"/>
      <stop offset="66%" stop-color="#332e29"/>
      <stop offset="100%" stop-color="#151210"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-body" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#4f4840"/>
      <stop offset="22%" stop-color="#36302b"/>
      <stop offset="58%" stop-color="#211d1a"/>
      <stop offset="100%" stop-color="#12100e"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-waist-sheen" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#d4682a" stop-opacity="0.28"/>
      <stop offset="26%" stop-color="#857869" stop-opacity="0.22"/>
      <stop offset="55%" stop-color="#12100e" stop-opacity="0"/>
      <stop offset="86%" stop-color="#706253" stop-opacity="0.18"/>
      <stop offset="100%" stop-color="#0d0b09" stop-opacity="0.35"/>
    </linearGradient>
    <linearGradient id="ffx-art-anv-edge" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#a69884" stop-opacity="0.2"/>
      <stop offset="35%" stop-color="#fff0cc" stop-opacity="0.82"/>
      <stop offset="68%" stop-color="#e3c694" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="#8f806b" stop-opacity="0.2"/>
    </linearGradient>
    <radialGradient id="ffx-art-anv-rivet" cx="35%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#edd095"/>
      <stop offset="58%" stop-color="#91703e"/>
      <stop offset="100%" stop-color="#3a2a14"/>
    </radialGradient>
  </defs>

  <!-- 1. 柔和接地投影 -->
  <ellipse cx="144" cy="113" rx="112" ry="6.5" fill="url(#ffx-art-anv-shadow)"/>

  <!-- 2. 老榆木锻砧墩台与铁箍包边 -->
  <g class="anvil-stump">
    <!-- 墩台木体 -->
    <path d="M64 85 L224 85 L233 111 C204 116 84 116 55 111 Z"
          fill="url(#ffx-art-anv-wood)" stroke="#0f0a06" stroke-width="1.6" stroke-linejoin="round"/>
    <!-- 墩台顶斜面 -->
    <path d="M64 85 L74 80 L214 80 L224 85 Z" fill="#5e432b" stroke="#140d07" stroke-width="1.2"/>
    <!-- 老榆木天然竖纹与干裂纹 -->
    <g stroke="#1b1109" stroke-width="1.05" fill="none" opacity="0.72" stroke-linecap="round">
      <path d="M84 86 C83 95 81 103 80 112"/>
      <path d="M104 86 C105 94 103 104 104 113"/>
      <path d="M126 86 C125 96 127 104 126 114"/>
      <path d="M150 86 C152 95 149 105 151 114"/>
      <path d="M174 86 C173 96 175 104 176 113"/>
      <path d="M198 86 C200 94 201 103 203 112"/>
      <!-- 沧桑干裂 -->
      <path d="M114 96 L116 105 L115 111" stroke-width="1.35" opacity="0.88"/>
      <path d="M186 92 L188 101" stroke-width="1.2" opacity="0.82"/>
    </g>
    <g stroke="#78583b" stroke-width="0.7" fill="none" opacity="0.34">
      <path d="M94 87 L93 111 M138 87 L138 113 M162 87 L163 113 M210 87 L212 110"/>
    </g>
    <!-- 双道锻铁包箍与古铜铆钉 -->
    <path d="M62 91 C106 94.5 182 94.5 226 91 L228 96.5 C182 100 106 100 60 96.5 Z"
          fill="url(#ffx-art-anv-hoop)" stroke="#0d0b09" stroke-width="1.2"/>
    <path d="M58 103.5 C106 107 182 107 230 103.5 L232 108.5 C182 112 106 112 56 108.5 Z"
          fill="url(#ffx-art-anv-hoop)" stroke="#0d0b09" stroke-width="1.2"/>
    <circle cx="88" cy="94.8" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="144" cy="96.1" r="1.7" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="200" cy="94.8" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="84" cy="107.2" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="144" cy="108.4" r="1.7" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="204" cy="107.2" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
  </g>

  <!-- 3. 厚重收腰玄铁砧身与阶梯基座 -->
  <g class="anvil-body">
    <!-- 整体铁砧剪影（含左锥角、收腰躯干、右砧尾、阶梯基座） -->
    <path d="M14 29 C30 24 47 22 64 22 L236 22 L245 27 L240 36 L202 38 C189 41 182 51 186 64 L208 75 L212 85 L76 85 L80 75 L102 64 C106 51 98 42 82 39 C58 39 36 37 14 29 Z"
          fill="url(#ffx-art-anv-body)" stroke="#0c0a08" stroke-width="1.9" stroke-linejoin="round"/>

    <!-- 左侧微翘锥形砧角（Horn）立体圆柱过渡 -->
    <path d="M14 29 C30 24 47 22 64 22 L70 39 C52 39 32 36 14 29 Z"
          fill="url(#ffx-art-anv-horn)" stroke="#120f0c" stroke-width="1.1"/>
    <path d="M18 28.4 C33 25 48 23.6 64 23.6" fill="none" stroke="#e0d2ba" stroke-width="1.1" opacity="0.62"/>

    <!-- 切料阶台（Cutting Table） -->
    <path d="M58 24 L76 24 L76 34 L62 34 Z" fill="#463f38" stroke="#14110e" stroke-width="1"/>

    <!-- 收腰凹弧立体反光与炉火漫反射 -->
    <path d="M98 40 L188 40 C180 51 182 62 198 73 L90 73 C106 62 108 51 98 40 Z"
          fill="url(#ffx-art-anv-waist-sheen)"/>
    <!-- 砧腰中央古铸铭印 -->
    <path d="M144 48 L151 54 L144 60 L137 54 Z" fill="none" stroke="#5e5243" stroke-width="1" opacity="0.58"/>
    <circle cx="144" cy="54" r="1.6" fill="#6b5d4c" opacity="0.55"/>

    <!-- 阶梯铁基座细节与古铜固定钉 -->
    <path d="M80 75 L208 75" stroke="#595046" stroke-width="1.2" opacity="0.72"/>
    <path d="M102 64 L186 64" stroke="#0d0b09" stroke-width="1.5" opacity="0.82"/>
    <path d="M104 65.4 L184 65.4" stroke="#5c5247" stroke-width="0.75" opacity="0.4"/>
    <rect x="82" y="79" width="124" height="2.4" rx="1" fill="#3b342d" opacity="0.7"/>
    <!-- 固定铆钉 -->
    <circle cx="96" cy="79.5" r="1.8" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="118" cy="79.5" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="170" cy="79.5" r="1.6" fill="url(#ffx-art-anv-rivet)"/>
    <circle cx="192" cy="79.5" r="1.8" fill="url(#ffx-art-anv-rivet)"/>

    <!-- 顶部宽厚平直淬火钢砧面（x≈56..238, y≈22..34） -->
    <path d="M62 22 L236 22 L245 27 L66 27 Z" fill="url(#ffx-art-anv-face)" stroke="#151210" stroke-width="1.15" stroke-linejoin="round"/>
    <!-- 淬火钢立沿（焊合钢面层） -->
    <path d="M66 27 L245 27 L242 33.5 L68 33.5 Z" fill="#3a342e" stroke="#110e0c" stroke-width="1"/>
    <!-- 砧面前沿锐利金属反光高光线 -->
    <line x1="65" y1="26.4" x2="243" y2="26.4" stroke="url(#ffx-art-anv-edge)" stroke-width="1.5"/>
    <line x1="68" y1="33.4" x2="240" y2="33.4" stroke="#0f0c0a" stroke-width="1.2"/>

    <!-- 手工锤击微斑痕肌理 -->
    <g fill="#574e45" opacity="0.45">
      <ellipse cx="118" cy="24.2" rx="4.2" ry="0.9"/>
      <ellipse cx="134" cy="24.8" rx="5" ry="1"/>
      <ellipse cx="152" cy="24.1" rx="4.6" ry="0.95"/>
      <ellipse cx="168" cy="24.9" rx="3.8" ry="0.85"/>
      <ellipse cx="182" cy="24.3" rx="3.2" ry="0.8"/>
    </g>
    <g stroke="#fff2d6" stroke-width="0.6" opacity="0.38" fill="none">
      <path d="M126 23.6 L138 23.6 M146 23.4 L162 23.4 M174 23.8 L186 23.8"/>
    </g>

    <!-- 砧尾方孔（Hardy Hole）与圆孔（Pritchel Hole） -->
    <polygon points="205,23.1 215,23.1 216.5,25.5 206.5,25.5" fill="#120f0c" stroke="#6b6054" stroke-width="0.6"/>
    <ellipse cx="226" cy="24.4" rx="2.6" ry="1.1" fill="#120f0c" stroke="#6b6054" stroke-width="0.55"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 3. 三阶段锻打形变红热毛坯 SVG（viewBox="0 0 124 38"）
   *    .billet-stage-0 / .billet-stage-1 / .billet-stage-2 + .billet-core
   * ========================================================================== */

  const BILLET_SVG = `<svg class="billet-svg" viewBox="0 0 124 38" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <linearGradient id="ffx-art-bil-s0" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#ffd56b"/>
      <stop offset="28%" stop-color="#f26b1d"/>
      <stop offset="70%" stop-color="#a82610"/>
      <stop offset="100%" stop-color="#3d0f09"/>
    </linearGradient>
    <radialGradient id="ffx-art-bil-c0" cx="50%" cy="46%" r="52%">
      <stop offset="0%" stop-color="#fffce6"/>
      <stop offset="45%" stop-color="#ffca57" stop-opacity="0.92"/>
      <stop offset="100%" stop-color="#e34d14" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ffx-art-bil-s1" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#fff0b5"/>
      <stop offset="32%" stop-color="#ff8c29"/>
      <stop offset="72%" stop-color="#c93614"/>
      <stop offset="100%" stop-color="#4d140a"/>
    </linearGradient>
    <radialGradient id="ffx-art-bil-c1" cx="50%" cy="48%" r="54%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="42%" stop-color="#ffe180" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#f2661b" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="ffx-art-bil-s2" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#c43814"/>
      <stop offset="24%" stop-color="#ff9933"/>
      <stop offset="56%" stop-color="#fff4c4"/>
      <stop offset="86%" stop-color="#ffcf5c"/>
      <stop offset="100%" stop-color="#ff7a22"/>
    </linearGradient>
    <radialGradient id="ffx-art-bil-c2" cx="56%" cy="50%" r="54%">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="48%" stop-color="#fff1b8" stop-opacity="0.96"/>
      <stop offset="100%" stop-color="#ff8a24" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- 阶段 0：初落厚实不规则红热锻铁块（带氧化黑皮与龟裂灼芯） -->
  <g class="billet-stage-0">
    <path d="M26 30 L22 22 L28 11 L43 8 L82 9 L96 13 L102 22 L97 31 L76 32 L42 32 Z"
          fill="url(#ffx-art-bil-s0)" stroke="#330d07" stroke-width="1.6" stroke-linejoin="round"/>
    <!-- 白热流动内芯 -->
    <g class="billet-core">
      <ellipse cx="62" cy="19" rx="28" ry="8.5" fill="url(#ffx-art-bil-c0)"/>
      <path d="M35 16 Q62 12 89 17" fill="none" stroke="#fff9db" stroke-width="1.8" stroke-linecap="round" opacity="0.88"/>
      <path d="M44 23 Q64 20 82 24" fill="none" stroke="#ffd873" stroke-width="1.2" stroke-linecap="round" opacity="0.8"/>
    </g>
    <!-- 表面龟裂氧化黑皮块 -->
    <g fill="#2b120c" opacity="0.72">
      <polygon points="29,14 40,12 37,20 27,21"/>
      <polygon points="52,10 66,11 63,16 50,15"/>
      <polygon points="81,13 94,15 92,22 83,20"/>
      <polygon points="43,25 57,26 54,30 41,29"/>
      <polygon points="72,24 88,25 85,30 70,29"/>
    </g>
    <!-- 龟裂炽红缝隙 -->
    <path d="M39 14 L46 21 L42 28 M65 12 L68 20 L63 29 M81 16 L76 23"
          fill="none" stroke="#ffe180" stroke-width="0.9" stroke-linecap="round" opacity="0.82"/>
  </g>

  <!-- 阶段 1：第 1 锤砸扁延展，中段宽扁红热胚体 -->
  <g class="billet-stage-1">
    <path d="M14 29 L17 19 L29 14 L52 12 L78 13 L98 15 L109 20 L107 29 L84 31 L38 31 Z"
          fill="url(#ffx-art-bil-s1)" stroke="#471309" stroke-width="1.5" stroke-linejoin="round"/>
    <g class="billet-core">
      <ellipse cx="62" cy="21" rx="38" ry="7.2" fill="url(#ffx-art-bil-c1)"/>
      <path d="M26 19 Q62 15.5 98 19.5" fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" opacity="0.92"/>
      <path d="M36 25 Q62 23 89 25" fill="none" stroke="#ffe082" stroke-width="1.3" stroke-linecap="round" opacity="0.86"/>
    </g>
    <!-- 砸击飞脱残余氧化皮与锤印 -->
    <g fill="#3a160d" opacity="0.58">
      <polygon points="20,19 30,17 28,22 19,23"/>
      <polygon points="94,18 105,20 103,24 93,23"/>
      <polygon points="56,26 68,26 66,29 55,29"/>
    </g>
    <path d="M44 15 Q52 18 60 15 M66 15 Q74 18 82 15" fill="none" stroke="#b83412" stroke-width="0.9" opacity="0.58"/>
  </g>

  <!-- 阶段 2：第 2 锤拉长收锋、隐现长锋轮廓的炽白高热胚体 -->
  <g class="billet-stage-2">
    <path d="M6 25 L16 20 L25 18 L34 15 L78 14 C94 14 108 16 118 21 C108 26 92 28 74 28 L32 28 L23 26 L8 27 Z"
          fill="url(#ffx-art-bil-s2)" stroke="#6e1e0c" stroke-width="1.4" stroke-linejoin="round"/>
    <g class="billet-core">
      <ellipse cx="68" cy="21" rx="44" ry="5.5" fill="url(#ffx-art-bil-c2)"/>
      <path d="M22 21 L111 21" fill="none" stroke="#ffffff" stroke-width="2.1" stroke-linecap="round" opacity="0.95"/>
      <path d="M38 17.5 C64 16.5 88 17.5 107 20.5" fill="none" stroke="#fff8d6" stroke-width="1.1" opacity="0.85"/>
    </g>
    <!-- 锻脊与初现器锋折光 -->
    <path d="M34 18 L86 17.5 L112 21" fill="none" stroke="#ff962b" stroke-width="0.9" opacity="0.7"/>
    <circle cx="114" cy="21" r="2.2" fill="#ffffff" opacity="0.88"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 4. 匠作八角玄铁重锤 SVG（viewBox="0 0 190 170"）
   *    柄尾落在 (165, 145) 附近，贴合 transform-origin: 86% 84%
   * ========================================================================== */

  const HAMMER_HTML = '<img class="forge-hammer-img hammer-svg" src="/forge_hammer.png" alt="" draggable="false" aria-hidden="true">';

  const HAMMER_SVG = `<svg class="forge-hammer-svg hammer-svg" viewBox="0 0 190 170" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <linearGradient id="ffx-art-hm-wood" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#6b4a2e"/>
      <stop offset="45%" stop-color="#472f1c"/>
      <stop offset="100%" stop-color="#22150c"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-bronze" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#6a5e52"/>
      <stop offset="50%" stop-color="#3c352f"/>
      <stop offset="100%" stop-color="#1b1815"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-top" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#5a534c"/>
      <stop offset="45%" stop-color="#756b60"/>
      <stop offset="100%" stop-color="#3d3731"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-mid" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#433d37"/>
      <stop offset="52%" stop-color="#292420"/>
      <stop offset="100%" stop-color="#151210"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-bot" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#1c1916"/>
      <stop offset="50%" stop-color="#120f0d"/>
      <stop offset="100%" stop-color="#0a0807"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-face" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#aba092"/>
      <stop offset="38%" stop-color="#766d63"/>
      <stop offset="76%" stop-color="#46403a"/>
      <stop offset="100%" stop-color="#221e1b"/>
    </linearGradient>
    <radialGradient id="ffx-art-hm-rivet" cx="35%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#8b7d6c"/>
      <stop offset="60%" stop-color="#4b4238"/>
      <stop offset="100%" stop-color="#1e1a16"/>
    </radialGradient>
  </defs>

  <!-- 1. 纹理老榆木长柄（尾端至 (165, 145)） -->
  <g class="hammer-handle">
    <path d="M54 53 L64 43 L169 138 C172 141 171 146 167 149 C163 152 158 151 155 148 Z"
          fill="url(#ffx-art-hm-wood)" stroke="#140d07" stroke-width="1.8" stroke-linejoin="round"/>
    <!-- 木柄高光脊与老木纹理 -->
    <path d="M64 47 L158 133" stroke="#cca06e" stroke-width="1.15" opacity="0.45" stroke-linecap="round"/>
    <g stroke="#2c190c" stroke-width="0.9" fill="none" opacity="0.58" stroke-linecap="round">
      <path d="M74 63 C88 73 102 88 118 100"/>
      <path d="M80 58 C95 72 110 85 124 97"/>
      <path d="M68 62 C82 77 96 90 112 104"/>
    </g>

    <!-- 交叉缠麻防滑握把 -->
    <path d="M118 96 L128 87 L164 121 L154 131 Z" fill="#2c2219" stroke="#140e09" stroke-width="1.3" stroke-linejoin="round"/>
    <g stroke="#856b4b" stroke-width="1.25" stroke-linecap="round" opacity="0.88">
      <path d="M121 98 L130 89 M126 103 L135 94 M131 108 L140 99 M136 113 L145 104 M141 118 L150 109 M146 123 L155 114 M151 128 L160 119"/>
    </g>
    <g stroke="#4f3d28" stroke-width="1" stroke-linecap="round" opacity="0.75">
      <path d="M122 93 L158 126 M127 89 L161 121"/>
    </g>

    <!-- 尾端古铜底箍 -->
    <path d="M153 134 L164 124 L170 135 C172 141 169 147 164 150 C159 152 154 149 152 144 Z"
          fill="url(#ffx-art-hm-bronze)" stroke="#1b1309" stroke-width="1.4" stroke-linejoin="round"/>
    <circle cx="163" cy="142" r="2.2" fill="#2b1e0e" stroke="#e6c88a" stroke-width="0.7"/>

    <!-- 双鎏金古铜箍环与铆钉 -->
    <path d="M61 60 L72 49 L79 55 L68 66 Z" fill="url(#ffx-art-hm-bronze)" stroke="#1b1309" stroke-width="1.3" stroke-linejoin="round"/>
    <circle cx="70" cy="57.5" r="1.6" fill="url(#ffx-art-hm-rivet)"/>
    <path d="M72 70 L83 59 L88 64 L77 75 Z" fill="url(#ffx-art-hm-bronze)" stroke="#1b1309" stroke-width="1.2" stroke-linejoin="round"/>
    <circle cx="80" cy="67" r="1.4" fill="url(#ffx-art-hm-rivet)"/>
  </g>

  <!-- 2. 厚重立体八角玄铁锤头（顶面/正面/暗底面三面分明） -->
  <g class="hammer-head" transform="rotate(-44 57 49)">
    <!-- 锤头总轮廓（八角倒角重锤） -->
    <path d="M17 24 L97 24 L106 32 L106 66 L97 74 L17 74 L8 66 L8 32 Z"
          fill="url(#ffx-art-hm-iron-mid)" stroke="#0d0b09" stroke-width="2.1" stroke-linejoin="round"/>

    <!-- 顶面受光斜棱面 -->
    <polygon points="18,25 96,25 93,36 21,36" fill="url(#ffx-art-hm-iron-top)"/>
    <!-- 中间主侧面 -->
    <polygon points="21,36 93,36 93,61 21,61" fill="url(#ffx-art-hm-iron-mid)"/>
    <!-- 底部暗面斜棱 -->
    <polygon points="21,61 93,61 96,73 18,73" fill="url(#ffx-art-hm-iron-bot)"/>

    <!-- 两端淬火亮钢锤面 -->
    <path d="M9 33 L18 26 L21 36 L21 61 L18 72 L9 65 Z" fill="url(#ffx-art-hm-face)" stroke="#151210" stroke-width="1.2" stroke-linejoin="round"/>
    <path d="M105 33 L96 26 L93 36 L93 61 L96 72 L105 65 Z" fill="url(#ffx-art-hm-face)" stroke="#151210" stroke-width="1.2" stroke-linejoin="round" opacity="0.82"/>

    <!-- 八角锐利折光棱线 -->
    <line x1="21" y1="36" x2="93" y2="36" stroke="#c9b89d" stroke-width="1.25" opacity="0.68"/>
    <line x1="21" y1="61" x2="93" y2="61" stroke="#0c0a08" stroke-width="1.5" opacity="0.88"/>
    <line x1="18" y1="26.5" x2="96" y2="26.5" stroke="#efe2ca" stroke-width="0.9" opacity="0.45"/>

    <!-- 锤身中央加强鼓腹与铸铁肌理 -->
    <path d="M46 36 L68 36 L71 49 L68 61 L46 61 L43 49 Z" fill="#3a342e" stroke="#181512" stroke-width="1.1"/>
    <path d="M50 42 L64 42 L64 55 L50 55 Z" fill="none" stroke="url(#ffx-art-hm-bronze)" stroke-width="0.9" opacity="0.62"/>
    <!-- 锤头顶部嵌入木楔细节 -->
    <rect x="52" y="27.5" width="10" height="4.8" rx="1" fill="#634022" stroke="#171009" stroke-width="0.9"/>
    <!-- 铸铁锻痕与锤面微划痕 -->
    <g stroke="#6b6155" stroke-width="0.7" opacity="0.48" fill="none">
      <path d="M28 44 L36 44 M78 46 L86 46 M30 53 L39 53 M76 54 L84 54"/>
      <path d="M13 40 L17 42 M12 52 L17 50" stroke="#fff3db" opacity="0.65"/>
    </g>
  </g>
</svg>`;

  /* ==========================================================================
   * 5. 145 件装备 → 17 套合法器型 Key 映射（零退化覆盖 113 具名 + 32 草稿）
   * ========================================================================== */

  const SILHOUETTE_KEYS = Object.freeze([
    'weapon_blade',
    'weapon_sword',
    'weapon_halberd',
    'weapon_spear',
    'weapon_bow',
    'weapon_fan',
    'weapon_staff',
    'armor_helm',
    'armor_robe',
    'armor_mirror',
    'armor_plate',
    'mount_chariot',
    'mount_horse',
    'treasure_scroll',
    'treasure_jade',
    'treasure_vessel',
    'treasure_talisman',
  ]);

  function getSilhouetteKey(type, name) {
    const t = String(type || '').toLowerCase();
    const n = String(name || '').trim();

    if (t === 'weapon') {
      if (/刀|刃/.test(n)) return 'weapon_blade';
      if (/戟/.test(n)) return 'weapon_halberd';
      if (/枪|矛|槊/.test(n)) return 'weapon_spear';
      if (/弓|箭/.test(n)) return 'weapon_bow';
      if (/扇|瑟/.test(n)) return 'weapon_fan';
      if (/杖|锤/.test(n)) return 'weapon_staff';
      if (/剑/.test(n)) return 'weapon_sword';
      return 'weapon_sword';
    }

    if (t === 'armor') {
      if (/盔/.test(n)) return 'armor_helm';
      if (/镜/.test(n)) return 'armor_mirror';
      if (/袍|衣|裘|披/.test(n)) return 'armor_robe';
      if (/甲|铠/.test(n)) return 'armor_plate';
      return 'armor_plate';
    }

    if (t === 'mount') {
      if (/车/.test(n)) return 'mount_chariot';
      return 'mount_horse';
    }

    if (t === 'treasure') {
      if (/书|兵法|简|牍|传|策|记|经|道|论|术|谱|文|韬|略|子|图/.test(n)) return 'treasure_scroll';
      if (/璧|玉|镜|钱|簪|囊/.test(n)) return 'treasure_jade';
      if (/鼎|炉|角|盒|砚/.test(n)) return 'treasure_vessel';
      if (/符/.test(n)) return 'treasure_talisman';
      return 'treasure_talisman';
    }

    return 'weapon_sword';
  }

  /* ==========================================================================
   * 6. 17 套博物馆级极简平涂象牙白剪影原画（统一 viewBox="0 0 120 120"）
   *    纯平象牙白 (#faf5ea) + 锐利负空间镂空（evenodd / 独立分件）
   *    零杂乱渐变 · 零细碎描边 · 适配暗色画意锻炉与品质背光神光束
   * ========================================================================== */

  function wrapFlatSilhouette(innerMarkup, groupAttrs) {
    const attrs = groupAttrs ? ' ' + groupAttrs : '';
    return `<g class="sil-flat" fill="#faf5ea" stroke="none"${attrs}>${innerMarkup}</g>`;
  }

  const SILHOUETTES = {
    /* 1. 青龙偃月刀（-42° 斜挥 · 弯月大刃 + 刀背倒钩 + 弧形血槽镂空 + 吞口 + 长杆鐏尾） */
    weapon_blade: wrapFlatSilhouette(
      '<path d="M-2 60 L7 56.5 L9 60 L7 63.5 Z"/>' +
      '<rect x="11.5" y="57.6" width="44.5" height="4.8" rx="1"/>' +
      '<path d="M58.5 54.5 L63 52.5 L66.5 54.5 L66.5 65.5 L63 67.5 L58.5 65.5 Z"/>' +
      '<path fill-rule="evenodd" d="M68.5 56 Q82 54 91 49.5 L94 46.5 L89 43.5 Q97 42.5 103 46.5 Q112 48.5 121 47 C115 62 103 73.5 85 73.5 C77 73.5 72 69.5 68.5 65 Z M75 60.5 C86 59 99 55.5 110 51.5 C101 58 88 62 75 62.8 Z"/>',
      'transform="rotate(-42 60 60)"'
    ),

    /* 2. 八面古汉剑（-42° 斜指 · 宽直双刃 + 中央剑脊血槽镂空 + 宽方汉格 + 缠绳槽柄 + 阔剑首） */
    weapon_sword: wrapFlatSilhouette(
      '<path d="M0 53 L8 55.5 L9.5 60 L8 64.5 L0 67 L2 60 Z"/>' +
      '<path d="M12 56.5 L16.5 56.5 L17.5 58 L18.5 56.5 L23 56.5 L24 58 L25 56.5 L29.5 56.5 L30.5 58 L31.5 56.5 L35.5 56.5 L35.5 63.5 L31.5 63.5 L30.5 62 L29.5 63.5 L25 63.5 L24 62 L23 63.5 L18.5 63.5 L17.5 62 L16.5 63.5 L12 63.5 Z"/>' +
      '<path d="M38 41 L45 43 L46.5 60 L45 77 L38 79 L39.5 60 Z"/>' +
      '<path fill-rule="evenodd" d="M49 52 L105 53.8 L122 60 L105 66.2 L49 68 Z M54.5 58.6 L104 59.1 L109 60 L104 60.9 L54.5 61.4 Z"/>',
      'transform="rotate(-42 60 60)"'
    ),

    /* 3. 方天画戟（-42° 斜举 · 中央枪尖 + 对称双月牙侧刃及耳孔镂空 + 束箍 + 长杆） */
    weapon_halberd: wrapFlatSilhouette(
      '<path d="M-2 60 L7 56.5 L9 60 L7 63.5 Z"/>' +
      '<rect x="11.5" y="57.7" width="60.5" height="4.6" rx="1"/>' +
      '<rect x="74.5" y="54.5" width="5" height="11" rx="1.2"/>' +
      '<path fill-rule="evenodd" d="M82 55.2 L94 53.5 L122 60 L94 66.5 L82 64.8 Z M86 58.9 L106 59.4 L110 60 L106 60.6 L86 61.1 Z"/>' +
      '<path fill-rule="evenodd" d="M74 52 C73 45 70 39 64 33 C74 28 89 27 101 33 C93 36 87 43 85 52 Z M79.5 37.3 A2.7 2.7 0 1 0 79.5 42.7 A2.7 2.7 0 1 0 79.5 37.3 Z"/>' +
      '<path fill-rule="evenodd" d="M74 68 C73 75 70 81 64 87 C74 92 89 93 101 87 C93 84 87 77 85 68 Z M79.5 77.3 A2.7 2.7 0 1 0 79.5 82.7 A2.7 2.7 0 1 0 79.5 77.3 Z"/>',
      'transform="rotate(-42 60 60)"'
    ),

    /* 4. 红缨长枪（-42° 突刺 · 菱叶枪尖及脊槽镂空 + 阔缨座与双翼飘缨 + 长杆鐏尾） */
    weapon_spear: wrapFlatSilhouette(
      '<path d="M-2 60 L7 56.5 L9 60 L7 63.5 Z"/>' +
      '<rect x="11.5" y="57.7" width="53.5" height="4.6" rx="1"/>' +
      '<path d="M67.5 55 L74 52.5 L75.5 60 L74 67.5 L67.5 65 Z"/>' +
      '<path d="M67 53 C61 48 53 47 45 48 C51 51 58 53.5 65 55 Z"/>' +
      '<path d="M67 67 C61 72 53 73 45 72 C51 69 58 66.5 65 65 Z"/>' +
      '<path fill-rule="evenodd" d="M78 56.5 C83 51.5 89 49 95 49.5 C104 51 113 55 123 60 C113 65 104 69 95 70.5 C89 71 83 68.5 78 63.5 Z M83 60 L92 57.6 L112 60 L92 62.4 Z"/>',
      'transform="rotate(-42 60 60)"'
    ),

    /* 5. 汉代反曲角弓（双曲弓臂 + 张满弓弦 + 贯穿羽箭与三棱箭簇） */
    weapon_bow: wrapFlatSilhouette(
      '<path d="M44 13 C58 11 72 18 78 30 C82 38 82 44 79 48.5 L72 48.5 C74 44 74 38 71 32 C66 23 56 18 46 19 C43 19.3 41 16 44 13 Z"/>' +
      '<path d="M44 107 C58 109 72 102 78 90 C82 82 82 76 79 71.5 L72 71.5 C74 76 74 82 71 88 C66 97 56 102 46 101 C43 100.7 41 104 44 107 Z"/>' +
      '<path d="M71.5 51 L80 51 L80 56.5 L71.5 56.5 Z M71.5 63.5 L80 63.5 L80 69 L71.5 69 Z"/>' +
      '<path d="M45.5 20.5 L48.2 21.8 L25.5 57.5 L22.5 57.5 Z M22.5 62.5 L25.5 62.5 L48.2 98.2 L45.5 99.5 Z"/>' +
      '<path d="M12 52 L22 52 L28 57.8 L18 57.8 Z M12 68 L22 68 L28 62.2 L18 62.2 Z"/>' +
      '<rect x="21" y="58.3" width="71" height="3.4" rx="1"/>' +
      '<path fill-rule="evenodd" d="M89 52 L110 60 L89 68 L93.5 60 Z M95.5 58.4 L103 60 L95.5 61.6 Z"/>'
    ),

    /* 6. 诸葛羽扇（五片放射大雕羽 + 负空间羽隙与羽轴镂空 + 扇托与玉骨柄） */
    weapon_fan: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M60 12 C66.5 21 68.5 39 63.5 66 L56.5 66 C51.5 39 53.5 21 60 12 Z M59 25 L61 25 L60.8 57 L59.2 57 Z"/>' +
      '<path fill-rule="evenodd" d="M60 15 C66 24 68 40 63.2 66 L56.8 66 C52 40 54 24 60 15 Z M59.1 28 L60.9 28 L60.7 57 L59.3 57 Z" transform="rotate(-26 60 74)"/>' +
      '<path fill-rule="evenodd" d="M60 15 C66 24 68 40 63.2 66 L56.8 66 C52 40 54 24 60 15 Z M59.1 28 L60.9 28 L60.7 57 L59.3 57 Z" transform="rotate(26 60 74)"/>' +
      '<path fill-rule="evenodd" d="M60 20 C65.5 28 67.2 42 63 66 L57 66 C52.8 42 54.5 28 60 20 Z M59.1 32 L60.9 32 L60.7 57 L59.3 57 Z" transform="rotate(-52 60 74)"/>' +
      '<path fill-rule="evenodd" d="M60 20 C65.5 28 67.2 42 63 66 L57 66 C52.8 42 54.5 28 60 20 Z M59.1 32 L60.9 32 L60.7 57 L59.3 57 Z" transform="rotate(52 60 74)"/>' +
      '<path d="M46 72 C53 68 67 68 74 72 L70 79 L50 79 Z"/>' +
      '<path d="M55.5 81.5 L64.5 81.5 L63 101 L57 101 Z"/>' +
      '<path d="M55.5 103.5 L64.5 103.5 L60 109.5 Z"/>'
    ),

    /* 7. 古龙首拐杖 / 战杖（曲颈龙首弯杖 + 束箍 + 双垂叶饰） */
    weapon_staff: wrapFlatSilhouette(
      '<path d="M15 108 L20 99.5 L25 103.5 Z"/>' +
      '<path d="M22.5 96.5 L45 68.5 L50 72.5 L27.5 100.5 Z"/>' +
      '<path d="M47 66 L50 62.2 L55 66.2 L52 70 Z"/>' +
      '<path fill-rule="evenodd" d="M52 60 L68 38 C71 26 78 16 88 14 L89 17.5 C95 16 101 19 103 25 C105 31 103 37 96 41 L87 37 C91 34 92 29 88 26 C84 24 79 27 75 35 L57 64 Z M94.5 24.8 A2.1 2.1 0 1 0 94.5 29 A2.1 2.1 0 1 0 94.5 24.8 Z"/>' +
      '<path d="M84 44 C80 51 80 58 84 65 C88 58 88 51 84 44 Z"/>' +
      '<path d="M96 45 C92 52 92 59 96 66 C100 59 100 52 96 45 Z"/>'
    ),

    /* 8. 明光战甲（高V立领 + 飞翼双层披膊 + 胸甲中缝负空间 + 束腰革带 + 层叠垂裙札甲，无双圆孔） */
    armor_plate: wrapFlatSilhouette(
      '<path d="M46 13 L51 13 L60 23 L69 13 L74 13 L77 22 L60 28.5 L43 22 Z"/>' +
      '<path d="M40 23 C28 24 18 30 13 39 L36 42 L39 32 Z"/>' +
      '<path d="M14 42.5 L35.5 45 L34.5 54.5 L18 53 C15.5 50 14 46.5 14 42.5 Z"/>' +
      '<path d="M80 23 C92 24 102 30 107 39 L84 42 L81 32 Z"/>' +
      '<path d="M106 42.5 L84.5 45 L85.5 54.5 L102 53 C104.5 50 106 46.5 106 42.5 Z"/>' +
      '<path d="M42 25.5 L58.4 31.5 L58.4 63 L43.5 63 L39.5 44 Z"/>' +
      '<path d="M78 25.5 L61.6 31.5 L61.6 63 L76.5 63 L80.5 44 Z"/>' +
      '<path d="M41.5 66 L54.5 66 L54.5 72 L41.5 72 Z M56.8 65.5 L63.2 65.5 L63.2 72.5 L56.8 72.5 Z M65.5 66 L78.5 66 L78.5 72 L65.5 72 Z"/>' +
      '<path d="M41 75 L58.4 75 L58.4 84 L37.5 84 Z"/>' +
      '<path d="M36.5 86.8 L58.4 86.8 L58.4 95.5 L33 95.5 Z"/>' +
      '<path d="M32 98.3 L58.4 98.3 L55 107 L29 105 Z"/>' +
      '<path d="M79 75 L61.6 75 L61.6 84 L82.5 84 Z"/>' +
      '<path d="M83.5 86.8 L61.6 86.8 L61.6 95.5 L87 95.5 Z"/>' +
      '<path d="M88 98.3 L61.6 98.3 L65 107 L91 105 Z"/>'
    ),

    /* 9. 兜鍪战盔（高耸飘逸马尾缨 + 盔顶眉脊镂空 + 双护颊 + 翼展顿项护颈） */
    armor_helm: wrapFlatSilhouette(
      '<path d="M56.5 28 L60 19 L63.5 28 Z"/>' +
      '<path d="M58 21 C53 14 60 9 72 11 C86 13 98 22 103 34 C94 28 84 24 72 24 C67 24 63 23 58 21 Z"/>' +
      '<path d="M30 55 C30 37 43 29 60 29 C77 29 90 37 90 55 C79 51 69 49.5 60 49.5 C51 49.5 41 51 30 55 Z"/>' +
      '<path d="M27 59 C39 54 50 52.5 60 52.5 C70 52.5 81 54 93 59 L91 65.5 C80 61.5 69 60 60 66 C51 60 40 61.5 29 65.5 Z"/>' +
      '<path d="M31 68.5 L45 66.5 L46 86 L53 98 L44 103 L32 88 Z"/>' +
      '<path d="M89 68.5 L75 66.5 L74 86 L67 98 L76 103 L88 88 Z"/>' +
      '<path d="M28 69 L20 77 L28 79 Z M29 81.5 L17 90 L30 93 Z"/>' +
      '<path d="M92 69 L100 77 L92 79 Z M91 81.5 L103 90 L90 93 Z"/>'
    ),

    /* 10. 汉晋谋士鹤氅/锦袍（宽袍大袖 + 交领右衽Y形负空间 + 束腰玉带 + 飘逸下摆垂绶） */
    armor_robe: wrapFlatSilhouette(
      '<path d="M48 14 L37 19 L17 30 L11 65 L27 72 L39 49 L37 56.5 L64 56.5 Z"/>' +
      '<path d="M72 14 L83 19 L103 30 L109 65 L93 72 L81 49 L83 56.5 L67.5 56.5 L57.5 31 Z"/>' +
      '<rect x="36" y="59.5" width="48" height="5" rx="1"/>' +
      '<path d="M36 67.5 L53.5 67.5 L51 107 L25 104 Z"/>' +
      '<path d="M56.5 67.5 L63.5 67.5 L65 97 L60 103 L55 97 Z"/>' +
      '<path d="M66.5 67.5 L84 67.5 L95 104 L69 107 Z"/>'
    ),

    /* 11. 青铜护心宝镜 / 军盾（纹章尖盾轮廓 + 利落内框负空间 + 中心菱形镜钮） */
    armor_mirror: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M60 11 C74 17 89 21 102 22 L102 52 C102 78 85 97 60 109 C35 97 18 78 18 52 L18 22 C31 21 46 17 60 11 Z M60 19 C71.5 24 84 27 94.5 28 L94.5 52 C94.5 73.5 80 89.5 60 100 C40 89.5 25.5 73.5 25.5 52 L25.5 28 C36 27 48.5 24 60 19 Z"/>' +
      '<path fill-rule="evenodd" d="M60 23.5 C70.5 28 81.5 30.8 90.5 31.8 L90.5 52 C90.5 71 77.5 85.5 60 95 C42.5 85.5 29.5 71 29.5 52 L29.5 31.8 C38.5 30.8 49.5 28 60 23.5 Z M60 36 L78 58 L60 80 L42 58 Z"/>' +
      '<polygon points="60,41.5 73.5,58 60,74.5 46.5,58"/>'
    ),

    /* 12. 昂首战马（雕塑感战马头颈剪影 + 疾风长鬃负空间切线 + 笼头缰绳与骏目镂空） */
    mount_horse: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M24 107 C18 86 21 60 31 38 C37 29 44 23 49 20 L55 11 L61 19 L66 13 L69 22 C79 29 90 39 98 49 L105 56 C105 61 101 65 95 65 L88 64 L85 60 L74 58 C69 62 68 68 72 74 C78 83 83 94 85 107 Q55 103 24 107 Z ' +
      'M37 38 C41 33 45 29 50 26 L51.5 29 C46.5 32 42.5 36 39 41 Z ' +
      'M30 56 C35 50 40 45 46 41 L47.5 44 C42 48 37 53 32.5 59 Z ' +
      'M26 76 C31 70 36 64 42 59 L43.8 62 C38 67 33 73 28.5 79 Z ' +
      'M27 94 C32 88 37 83 43 79 L44.8 82 C39 86 34 91 29.5 97 Z ' +
      'M71 34.5 L78.5 36.8 L72.5 39.2 Z ' +
      'M63.5 27.5 L66 26 L80.5 44 L78 45.8 Z ' +
      'M89 44 L91 46.2 L82.5 54.5 L80.5 52.3 Z ' +
      'M67 64 L69 66.5 L51 86 L48.8 83.5 Z"/>'
    ),

    /* 13. 汉代战车（多辐车轮镂空 + 曲栏车舆 + 曲木车辕 + 飘扬燕尾战旗） */
    mount_chariot: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M44 54 A25 25 0 1 0 44 104 A25 25 0 1 0 44 54 Z M44 59.5 A19.5 19.5 0 1 1 44 98.5 A19.5 19.5 0 1 1 44 59.5 Z"/>' +
      '<rect x="42.2" y="58" width="3.6" height="42"/>' +
      '<rect x="42.2" y="58" width="3.6" height="42" transform="rotate(60 44 79)"/>' +
      '<rect x="42.2" y="58" width="3.6" height="42" transform="rotate(120 44 79)"/>' +
      '<path fill-rule="evenodd" d="M44 72.5 A6.5 6.5 0 1 0 44 85.5 A6.5 6.5 0 1 0 44 72.5 Z M44 76.5 A2.5 2.5 0 1 1 44 81.5 A2.5 2.5 0 1 1 44 76.5 Z"/>' +
      '<path fill-rule="evenodd" d="M21 44 C34 40 58 40 72 46 L72 67 L68 67 A27.5 27.5 0 0 0 21 63 Z M27 48 L43 46.5 L43 53 A27 27 0 0 0 27 56 Z M48 46.5 L66 49 L66 59 A27 27 0 0 0 48 52.5 Z"/>' +
      '<path d="M72 62 C85 62 96 58 106 51 L108.5 54.5 C98 62.5 86 67 72 67 Z"/>' +
      '<path d="M102 47 L106 46 L110 58 L106 59 Z"/>' +
      '<path d="M25 42 L25 14 L27 10.5 L29 14 L29 42 Z"/>' +
      '<path d="M31.5 16 C45 13 60 19 77 17 L66 25 L76 33 C59 35 45 29 31.5 32 Z"/>'
    ),

    /* 14. 兵书古卷（双端卷轴玉头 + 展开卷面 + 竖排古籍行文与印鉴负空间镂空） */
    treasure_scroll: wrapFlatSilhouette(
      '<rect x="15.5" y="16" width="6" height="6" rx="1.5"/>' +
      '<rect x="12" y="24" width="13" height="72" rx="5"/>' +
      '<rect x="15.5" y="98" width="6" height="6" rx="1.5"/>' +
      '<rect x="98.5" y="16" width="6" height="6" rx="1.5"/>' +
      '<rect x="95" y="24" width="13" height="72" rx="5"/>' +
      '<rect x="98.5" y="98" width="6" height="6" rx="1.5"/>' +
      '<path fill-rule="evenodd" d="M28 29 L92 29 L92 91 L28 91 Z ' +
      'M80 38 L83.2 38 L83.2 80 L80 80 Z ' +
      'M69 38 L72.2 38 L72.2 74 L69 74 Z ' +
      'M58 38 L61.2 38 L61.2 82 L58 82 Z ' +
      'M47 38 L50.2 38 L50.2 71 L47 71 Z ' +
      'M36 38 L39.2 38 L39.2 62 L36 62 Z ' +
      'M34.5 71 L41 71 L41 79 L34.5 79 Z"/>'
    ),

    /* 15. 传国玉玺（蟠螭瑞兽钮及穿绶拱孔镂空 + 斜面双层方印台） */
    treasure_jade: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M31 55 C28 45 28 36 33 28 C38 29 39 34 39 37 C43 24 53 15 64 15 C73 15 80 20 88 28 L86 35 L78 36 C83 41 87 47 89 55 Z ' +
      'M44 52 C44 38 51 31 60 31 C69 31 75 38 75 52 Z ' +
      'M74 23 A2 2 0 1 0 74 27 A2 2 0 1 0 74 23 Z"/>' +
      '<path d="M27 58.5 L93 58.5 L101 68 L19 68 Z"/>' +
      '<path fill-rule="evenodd" d="M19 71 L101 71 L101 102 L97 106 L23 106 L19 102 Z M31 80 L89 80 L89 83.2 L31 83.2 Z M31 94 L89 94 L89 97.2 L31 97.2 Z"/>'
    ),

    /* 16. 青铜礼鼎（双直立镂空方耳 + 折唇鼎沿 + 饕餮回纹带负空间 + 稳健三柱足） */
    treasure_vessel: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M28 35 L28 15 L43 15 L43 35 Z M32.5 31 L32.5 19.5 L38.5 19.5 L38.5 31 Z"/>' +
      '<path fill-rule="evenodd" d="M77 35 L77 15 L92 15 L92 35 Z M81.5 31 L81.5 19.5 L87.5 19.5 L87.5 31 Z"/>' +
      '<path d="M16 37 L104 37 L100 44 L20 44 Z"/>' +
      '<path fill-rule="evenodd" d="M21 47 L99 47 C99 69 84 82 60 82 C36 82 21 69 21 47 Z ' +
      'M30 53.5 L56.5 53.5 L56.5 61.5 L49 61.5 L49 58.2 L53 58.2 L53 56.7 L33.5 56.7 L33.5 61.5 L30 61.5 Z ' +
      'M90 53.5 L63.5 53.5 L63.5 61.5 L71 61.5 L71 58.2 L67 58.2 L67 56.7 L86.5 56.7 L86.5 61.5 L90 61.5 Z ' +
      'M35 67.5 L85 67.5 L85 70.5 L35 70.5 Z"/>' +
      '<path d="M31 79 L42 82 L39 90 L29 88 Z M28.5 91 L38.5 93 L36 106 L25 106 Z"/>' +
      '<path d="M54.5 85 L65.5 85 L64.5 103 L55.5 103 Z"/>' +
      '<path d="M89 79 L78 82 L81 90 L91 88 Z M91.5 91 L81.5 93 L84 106 L95 106 Z"/>'
    ),

    /* 17. 汉代虎符 / 玉令符（顶部镂空挂环 + 云头令符牌及古篆刻槽 + 三缕飘垂丝穗） */
    treasure_talisman: wrapFlatSilhouette(
      '<path fill-rule="evenodd" d="M60 10 A10 10 0 1 0 60 30 A10 10 0 1 0 60 10 Z M60 14.8 A5.2 5.2 0 1 1 60 25.2 A5.2 5.2 0 1 1 60 14.8 Z"/>' +
      '<path fill-rule="evenodd" d="M45 27 C49 24 71 24 75 27 L89 27 C93 27 95 30 95 34 L95 48 L90 54 L95 60 L95 75 C95 80 88 83 80 85 L60 91 L40 85 C32 83 25 80 25 75 L25 60 L30 54 L25 48 L25 34 C25 30 27 27 31 27 Z ' +
      'M37 36 L83 36 L83 39.5 L37 39.5 Z ' +
      'M58 43 L62 43 L62 79 L58 79 Z ' +
      'M40 48 L53 48 L53 51.5 L40 51.5 Z ' +
      'M67 48 L80 48 L80 51.5 L67 51.5 Z ' +
      'M43 60 L53 60 L53 63.5 L43 63.5 Z ' +
      'M67 60 L77 60 L77 63.5 L67 63.5 Z ' +
      'M46 71 L53 71 L53 74.5 L46 74.5 Z ' +
      'M67 71 L74 71 L74 74.5 L67 74.5 Z"/>' +
      '<path d="M55 94 C52 100 48 105 45 109 L51 110 C54 105 56 100 57.5 94 Z"/>' +
      '<path d="M58.5 94.5 L61.5 94.5 L62.5 110 L57.5 110 Z"/>' +
      '<path d="M65 94 C68 100 72 105 75 109 L69 110 C66 105 64 100 62.5 94 Z"/>'
    ),
  };

  function getSilhouetteMarkup(type, name) {
    const key = getSilhouetteKey(type, name);
    return SILHOUETTES[key] || SILHOUETTES.weapon_sword;
  }

  /* ==========================================================================
   * 7. 《三国志·战略版》金石毛笔辉光书法标题 SVG 生成器 (renderCalligraphySVG)
   *    支持 5 大主题：jiangshen / shenbing / zhenpin / teji / pinzhi
   * ========================================================================== */

  const CALLIGRAPHY_THEMES = Object.freeze({
    jiangshen: Object.freeze({
      top: '#fffbe0',
      mid: '#ffe27a',
      bottom: '#f29f24',
      darkRim: '#7c2a08',
      tightGlow: '#ffc845',
      wideAura: '#d86ef8',
    }),
    shenbing: Object.freeze({
      top: '#fff0b8',
      mid: '#ffa43c',
      bottom: '#ec4c16',
      darkRim: '#6e1206',
      tightGlow: '#ff8822',
      wideAura: '#ff4214',
    }),
    zhenpin: Object.freeze({
      top: '#fff8d4',
      mid: '#f4cb6a',
      bottom: '#df9424',
      darkRim: '#66360a',
      tightGlow: '#f6be44',
      wideAura: '#d88a1c',
    }),
    teji: Object.freeze({
      top: '#fce6ff',
      mid: '#e78cff',
      bottom: '#c63ef2',
      darkRim: '#4c0c6e',
      tightGlow: '#da5cff',
      wideAura: '#9f2cf0',
    }),
    pinzhi: Object.freeze({
      top: '#e2f7ff',
      mid: '#7ecbff',
      bottom: '#3692f8',
      darkRim: '#0c2f6e',
      tightGlow: '#4ea8ff',
      wideAura: '#266ee8',
    }),
  });

  function escapeXml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function renderCalligraphySVG(text, theme) {
    const safeTheme = Object.prototype.hasOwnProperty.call(CALLIGRAPHY_THEMES, theme)
      ? theme
      : 'zhenpin';
    const cfg = CALLIGRAPHY_THEMES[safeTheme];
    const safeText = escapeXml(text);
    const gradId = `ffx-cal-grad-${safeTheme}`;
    const glowId = `ffx-cal-glow-${safeTheme}`;
    const swipeId = `ffx-cal-swipe-${safeTheme}`;
    const textAttrs =
      'x="230" y="83" dx="0.12em" text-anchor="middle" ' +
      'font-family="\'KaiTi\', \'STKaiti\', \'Kaiti SC\', \'FangSong\', \'Songti SC\', serif" ' +
      'font-weight="900" font-size="62" letter-spacing="0.24em"';

    return `<svg class="forge-calligraphy-svg is-theme-${safeTheme}" viewBox="0 0 460 124" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <linearGradient id="${gradId}" x1="0%" y1="12%" x2="0%" y2="92%">
      <stop offset="0%" stop-color="${cfg.top}"/>
      <stop offset="48%" stop-color="${cfg.mid}"/>
      <stop offset="100%" stop-color="${cfg.bottom}"/>
    </linearGradient>
    <radialGradient id="${swipeId}" cx="50%" cy="52%" r="50%">
      <stop offset="0%" stop-color="#090403" stop-opacity="0.78"/>
      <stop offset="56%" stop-color="#120705" stop-opacity="0.46"/>
      <stop offset="100%" stop-color="#090403" stop-opacity="0"/>
    </radialGradient>
    <filter id="${glowId}" x="-24%" y="-48%" width="148%" height="196%" color-interpolation-filters="sRGB">
      <feFlood flood-color="${cfg.wideAura}" flood-opacity="0.82" result="auraColor"/>
      <feComposite in="auraColor" in2="SourceAlpha" operator="in" result="auraMask"/>
      <feGaussianBlur in="auraMask" stdDeviation="11" result="auraBlur"/>
      <feFlood flood-color="${cfg.tightGlow}" flood-opacity="0.94" result="tightColor"/>
      <feComposite in="tightColor" in2="SourceAlpha" operator="in" result="tightMask"/>
      <feGaussianBlur in="tightMask" stdDeviation="3.4" result="tightBlur"/>
      <feMerge>
        <feMergeNode in="auraBlur"/>
        <feMergeNode in="tightBlur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <!-- 暗墨横向笔触扫底，保证强光束前字形如金石浮雕 -->
  <ellipse cx="230" cy="64" rx="206" ry="30" fill="url(#${swipeId})"/>
  <path d="M46 66 C118 54 342 52 418 63 C352 75 112 78 46 66 Z" fill="#090403" opacity="0.34"/>

  <g transform="translate(230 64) skewX(-7) translate(-230 -64)">
    <!-- 1. 宽幅神光外晕与紧致辉光层 -->
    <text ${textAttrs} fill="${cfg.tightGlow}" stroke="${cfg.wideAura}" stroke-width="5" stroke-linejoin="round" paint-order="stroke fill" filter="url(#${glowId})" opacity="0.92">${safeText}</text>
    <!-- 2. 重墨立体落影 -->
    <text ${textAttrs} transform="translate(2 4)" fill="#0a0402" stroke="#0a0402" stroke-width="8" stroke-linejoin="round" paint-order="stroke fill" opacity="0.82">${safeText}</text>
    <!-- 3. 深邃金石勾边 + 垂向金属渐变主体 -->
    <text ${textAttrs} fill="url(#${gradId})" stroke="${cfg.darkRim}" stroke-width="6" stroke-linejoin="round" paint-order="stroke fill">${safeText}</text>
  </g>
</svg>`;
  }

  /* ==========================================================================
   * 8. 珍品双层古风八卦 / 星宿云纹铭文光阵 SVG（viewBox="0 0 120 120"）
   * ========================================================================== */

  const RUNES_SVG = `<svg class="silhouette-runes" viewBox="0 0 120 120" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-rune-aura" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="currentColor" stop-opacity="0.18"/>
      <stop offset="68%" stop-color="currentColor" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="currentColor" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <circle cx="60" cy="60" r="56" fill="url(#ffx-art-rune-aura)"/>

  <!-- 外层星宿双轨法环 -->
  <circle cx="60" cy="60" r="54" fill="none" stroke="currentColor" stroke-width="1.15" stroke-dasharray="10 5 2 5" opacity="0.86"/>
  <circle cx="60" cy="60" r="48" fill="none" stroke="currentColor" stroke-width="0.75" opacity="0.58"/>
  <!-- 内层八卦罗盘环 -->
  <circle cx="60" cy="60" r="38" fill="none" stroke="currentColor" stroke-width="0.95" stroke-dasharray="4 3.5" opacity="0.78"/>
  <circle cx="60" cy="60" r="33" fill="none" stroke="currentColor" stroke-width="0.65" opacity="0.45"/>

  <!-- 八方古风八卦卦象（乾坤震巽坎离艮兑） -->
  <g stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity="0.92">
    <!-- 正北：乾 ☰ -->
    <path d="M55 15 L65 15 M55 18 L65 18 M55 21 L65 21"/>
    <!-- 正南：坤 ☷ -->
    <path d="M55 99 L58.8 99 M61.2 99 L65 99 M55 102 L58.8 102 M61.2 102 L65 102 M55 105 L58.8 105 M61.2 105 L65 105"/>
    <!-- 正西：离 ☲ -->
    <path d="M15 55 L15 65 M18 55 L18 58.8 M18 61.2 L18 65 M21 55 L21 65"/>
    <!-- 正东：坎 ☵ -->
    <path d="M99 55 L99 58.8 M99 61.2 L99 65 M102 55 L102 65 M105 55 L105 58.8 M105 61.2 L105 65"/>
    <!-- 西北：巽 -->
    <path d="M25 32 L32 25 M27.2 34.2 L34.2 27.2 M29.4 36.4 L32 33.8 M33.8 32 L36.4 29.4"/>
    <!-- 东北：艮 -->
    <path d="M88 25 L95 32 M85.8 27.2 L88.4 29.8 M90.2 31.6 L92.8 34.2 M83.6 29.4 L86.2 32 M88 33.8 L90.6 36.4"/>
    <!-- 西南：震 -->
    <path d="M25 88 L27.6 90.6 M29.4 92.4 L32 95 M27.2 85.8 L29.8 88.4 M31.6 90.2 L34.2 92.8 M29.4 83.6 L36.4 90.6"/>
    <!-- 东南：兑 -->
    <path d="M88 95 L90.6 92.4 M92.4 90.6 L95 88 M85.8 92.8 L92.8 85.8 M83.6 90.6 L90.6 83.6"/>
  </g>

  <!-- 四极星芒刻度与四隅星宿节点 -->
  <g fill="none" stroke="currentColor" stroke-width="0.95" stroke-linecap="round" opacity="0.82">
    <path d="M4 60 L10 60 M110 60 L116 60 M60 4 L60 10 M60 110 L60 116"/>
    <path d="M18 22 C21 18 26 18 29 21 M102 22 C99 18 94 18 91 21 M18 98 C21 102 26 102 29 99 M102 98 C99 102 94 102 91 99"/>
  </g>
  <g fill="currentColor" opacity="0.92">
    <circle cx="60" cy="6" r="1.7"/><circle cx="60" cy="114" r="1.7"/>
    <circle cx="6" cy="60" r="1.7"/><circle cx="114" cy="60" r="1.7"/>
    <circle cx="22" cy="22" r="1.3"/><circle cx="98" cy="22" r="1.3"/>
    <circle cx="22" cy="98" r="1.3"/><circle cx="98" cy="98" r="1.3"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 9. 损毁崩碎多分支锯齿状灼热熔岩裂纹 SVG（viewBox="0 0 120 120"）
   * ========================================================================== */

  const CRACKS_SVG = `<svg class="silhouette-cracks" viewBox="0 0 120 120" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-crk-core" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#fff4c4" stop-opacity="0.74"/>
      <stop offset="36%" stop-color="#ff6a1a" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#b81d0c" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- 崩裂中心灼热冲击晕 -->
  <circle cx="60" cy="60" r="36" fill="url(#ffx-art-crk-core)"/>

  <!-- 1. 外层赤红灼裂辉光（宽边） -->
  <g fill="none" stroke="#e63312" stroke-opacity="0.64" stroke-linecap="round" stroke-linejoin="round">
    <path d="M62 12 L54 32 L66 48 L52 65 L63 85 L55 108" stroke-width="5"/>
    <path d="M54 32 L36 26 L21 35 L12 31" stroke-width="3.6"/>
    <path d="M66 48 L86 38 L99 46 L109 41" stroke-width="3.8"/>
    <path d="M52 65 L32 72 L19 67 L11 76" stroke-width="3.6"/>
    <path d="M63 85 L82 81 L96 93 L107 89" stroke-width="3.4"/>
    <path d="M59 56 L77 63 L91 58" stroke-width="3"/>
    <path d="M55 49 L41 52 L28 47" stroke-width="2.9"/>
  </g>

  <!-- 2. 中层炽橙熔岩裂口 -->
  <g fill="none" stroke="#ff7c24" stroke-opacity="0.94" stroke-linecap="round" stroke-linejoin="round">
    <path d="M62 12 L54 32 L66 48 L52 65 L63 85 L55 108" stroke-width="2.4"/>
    <path d="M54 32 L36 26 L21 35 L12 31" stroke-width="1.8"/>
    <path d="M66 48 L86 38 L99 46 L109 41" stroke-width="1.9"/>
    <path d="M52 65 L32 72 L19 67 L11 76" stroke-width="1.8"/>
    <path d="M63 85 L82 81 L96 93 L107 89" stroke-width="1.7"/>
    <path d="M59 56 L77 63 L91 58 M55 49 L41 52 L28 47" stroke-width="1.45"/>
    <!-- 次级微碎裂支脉 -->
    <path d="M36 26 L31 16 M86 38 L92 25 M32 72 L27 86 M82 81 L89 71 M44 52 L39 61 M76 63 L81 72" stroke-width="1.15"/>
  </g>

  <!-- 3. 白热熔芯锐利主裂缝 -->
  <g fill="none" stroke="#fff8dc" stroke-opacity="0.96" stroke-linecap="round" stroke-linejoin="round">
    <path d="M61 16 L54 32 L66 48 L52 65 L63 85 L56 104" stroke-width="1.1"/>
    <path d="M54 32 L36 26 L22 34 M66 48 L86 38 L98 45 M52 65 L32 72 L20 68 M63 85 L81 81 L94 92" stroke-width="0.85"/>
    <path d="M59 56 L76 63 M55 49 L42 52" stroke-width="0.75"/>
  </g>

  <!-- 崩裂节点炽白火点 -->
  <g fill="#fffbe6">
    <circle cx="54" cy="32" r="1.9"/>
    <circle cx="66" cy="48" r="2.2"/>
    <circle cx="52" cy="65" r="2.1"/>
    <circle cx="63" cy="85" r="1.8"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 10. 暗铜古风控制图标（20×20）
   * ========================================================================== */

  const ICONS = Object.freeze({
    fast: `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d="M11.6 2.1 L4.3 10.8 H9.6 L8.4 17.9 L15.8 9.1 H10.5 Z" fill="currentColor" fill-opacity="0.16"/>
  <path d="M10.4 5.1 L7.2 9.4" stroke-width="1.05" opacity="0.68"/>
</svg>`,

    muteOn: `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d="M3.1 7.6 H6.2 L10.6 4.1 V15.9 L6.2 12.4 H3.1 Z" fill="currentColor" fill-opacity="0.16"/>
  <path d="M13.3 7.3 C14.7 8.7 14.7 11.3 13.3 12.7"/>
  <path d="M15.6 5.0 C18.0 7.6 18.0 12.4 15.6 15.0"/>
</svg>`,

    muteOff: `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <path d="M3.1 7.6 H6.2 L10.6 4.1 V15.9 L6.2 12.4 H3.1 Z" fill="currentColor" fill-opacity="0.14"/>
  <path d="M13.2 7.2 L17.6 12.8 M17.6 7.2 L13.2 12.8"/>
</svg>`,
  });

  /* ==========================================================================
   * 11. 导出 window.ForgeArt
   * ========================================================================== */

  global.ForgeArt = {
    FURNACE_BACK_SVG: FURNACE_BACK_SVG,
    FURNACE_FRONT_SVG: FURNACE_FRONT_SVG,
    ANVIL_SVG: ANVIL_SVG,
    BILLET_SVG: BILLET_SVG,
    HAMMER_HTML: HAMMER_HTML,
    HAMMER_SVG: HAMMER_SVG,
    RUNES_SVG: RUNES_SVG,
    CRACKS_SVG: CRACKS_SVG,
    ICONS: ICONS,
    SILHOUETTE_KEYS: SILHOUETTE_KEYS,
    getSilhouetteKey: getSilhouetteKey,
    getSilhouetteMarkup: getSilhouetteMarkup,
    renderCalligraphySVG: renderCalligraphySVG,
  };
})(typeof window !== 'undefined' ? window : globalThis);
