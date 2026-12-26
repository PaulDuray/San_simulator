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

  const HAMMER_SVG = `<svg class="forge-hammer-svg hammer-svg" viewBox="0 0 190 170" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <linearGradient id="ffx-art-hm-wood" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#a87644"/>
      <stop offset="35%" stop-color="#754c28"/>
      <stop offset="72%" stop-color="#4d2f17"/>
      <stop offset="100%" stop-color="#29170b"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-bronze" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#e3c481"/>
      <stop offset="46%" stop-color="#a68144"/>
      <stop offset="100%" stop-color="#4f391a"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-top" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#696056"/>
      <stop offset="42%" stop-color="#8c8072"/>
      <stop offset="100%" stop-color="#4a433c"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-mid" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#4a433c"/>
      <stop offset="52%" stop-color="#2c2723"/>
      <stop offset="100%" stop-color="#171411"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-iron-bot" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#1c1916"/>
      <stop offset="50%" stop-color="#120f0d"/>
      <stop offset="100%" stop-color="#0a0807"/>
    </linearGradient>
    <linearGradient id="ffx-art-hm-face" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#e6d6bc"/>
      <stop offset="34%" stop-color="#a69782"/>
      <stop offset="74%" stop-color="#595047"/>
      <stop offset="100%" stop-color="#26211d"/>
    </linearGradient>
    <radialGradient id="ffx-art-hm-rivet" cx="35%" cy="35%" r="65%">
      <stop offset="0%" stop-color="#f7dfa6"/>
      <stop offset="60%" stop-color="#9e7a40"/>
      <stop offset="100%" stop-color="#3d2c14"/>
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
   * 6. 17 套博物馆级国风器物原画（统一 viewBox="0 0 180 112"，重心稳居 (90,56)）
   *    每套独立唯一 Defs ID (ffx-art-s01-* .. ffx-art-s17-*)
   *    主体深邃玄铁/暗青铜立体渐变 + currentColor 品质轮廓与纹饰 + 锐利亮白高光棱线
   * ========================================================================== */

  function makeSilDefs(tag) {
    return `<defs>
      <linearGradient id="ffx-art-${tag}-iron" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#3c332b"/>
        <stop offset="46%" stop-color="#221c17"/>
        <stop offset="100%" stop-color="#14100d"/>
      </linearGradient>
      <linearGradient id="ffx-art-${tag}-lit" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="#574a3e"/>
        <stop offset="52%" stop-color="#332b24"/>
        <stop offset="100%" stop-color="#1b1612"/>
      </linearGradient>
      <linearGradient id="ffx-art-${tag}-tint" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="currentColor" stop-opacity="0.34"/>
        <stop offset="50%" stop-color="currentColor" stop-opacity="0.08"/>
        <stop offset="100%" stop-color="currentColor" stop-opacity="0.26"/>
      </linearGradient>
      <linearGradient id="ffx-art-${tag}-gold" x1="0%" y1="0%" x2="100%" y2="100%">
        <stop offset="0%" stop-color="currentColor" stop-opacity="0.62"/>
        <stop offset="50%" stop-color="currentColor" stop-opacity="0.22"/>
        <stop offset="100%" stop-color="currentColor" stop-opacity="0.48"/>
      </linearGradient>
    </defs>`;
  }

  function composeArtifact(tag, baseShapes, litPlanes, ornamentPaths, specularPaths) {
    return (
      makeSilDefs(tag) +
      `<g class="sil-base" fill="url(#ffx-art-${tag}-iron)" stroke="#0c0907" stroke-width="2.7" stroke-linejoin="round" stroke-linecap="round">${baseShapes}</g>` +
      `<g class="sil-planes" fill="url(#ffx-art-${tag}-lit)" stroke="none">${litPlanes}</g>` +
      `<g class="sil-fill" fill="url(#ffx-art-${tag}-tint)" stroke="currentColor" stroke-width="1.45" stroke-linejoin="round" stroke-linecap="round">${baseShapes}</g>` +
      `<g class="sil-detail" fill="none" stroke="currentColor" stroke-opacity="0.84" stroke-width="1.05" stroke-linecap="round" stroke-linejoin="round">${ornamentPaths}</g>` +
      `<g class="sil-spec" fill="none" stroke="#fff7e2" stroke-opacity="0.72" stroke-width="0.85" stroke-linecap="round" stroke-linejoin="round">${specularPaths}</g>`
    );
  }

  const SILHOUETTES = {
    /* 1. 汉式厚背微弧大刀 / 环首宝刀 */
    weapon_blade: composeArtifact(
      's01',
      // 环首 + 缠柄 + 雕花吞口护手 + 厚背弧刃大刀身 + 飘穗
      '<path fill-rule="evenodd" d="M28 79 C22 79 18 83 18 89 C18 95 22 99 28 99 C33 99 37 95 38 90 L61 76 L56 69 L33 82 C31.5 80 30 79 28 79 Z M28 84.5 C30.5 84.5 32.5 86.5 32.5 89 C32.5 91.5 30.5 93.5 28 93.5 C25.5 93.5 23.5 91.5 23.5 89 C23.5 86.5 25.5 84.5 28 84.5 Z"/>' +
      '<path d="M51 60 C55 62 60 66 64 71 C68 76 72 80 75 82 L68 86 C64 81 59 75 55 71 C51 67 48 64 47 62 Z"/>' +
      '<path d="M62 67 L72 61 L80 71 L69 77 Z"/>' +
      '<path d="M68 64 C94 50 122 33 149 16 C155 13 160 13 163 16 C160 27 151 39 134 50 C114 63 92 71 74 75 Z"/>' +
      '<path d="M23 96 C20 100 18 103 16 105 C20 104 23 102 26 98 Z"/>',
      // 刃面亮斜切面
      '<path d="M74 73 C94 67 118 57 136 45 C149 36 156 26 160 18 C148 27 132 37 114 48 C97 58 84 64 72 68 Z"/>' +
      '<path d="M65 66 L72 62 L77 68 L69 72 Z"/>',
      // 血槽 + 烧刃波纹 + 饕餮吞口纹 + 交叉缠柄
      '<path d="M74 63 C98 51 124 36 149 20" stroke-width="1.2"/>' +
      '<path d="M76 72 Q83 66 90 67 T104 61 T118 54 T132 45 T146 34 T157 22" stroke-opacity="0.72" stroke-width="0.95"/>' +
      '<path d="M66 66 L73 65 L75 71 M69 70 C71 68 73 68 74 70"/>' +
      '<path d="M39 81 L43 87 M44 78 L48 84 M49 75 L53 81 M54 72 L58 78"/>' +
      '<path d="M54 66 L61 73 L68 80"/>' +
      '<path d="M21 97 C19 101 18 104 15 106 M25 98 C24 102 22 105 20 107" stroke-opacity="0.78"/>',
      // 刀刃极锐高光棱线
      '<path d="M78 73.5 C99 67.5 123 56.5 141 44 C152 36 158 27 161.5 17.5"/>' +
      '<path d="M75 61.5 C99 49 124 34 150 18" stroke-opacity="0.48"/>' +
      '<circle cx="28" cy="89" r="5.6" stroke-opacity="0.4"/>'
    ),

    /* 2. 修长八面古汉剑 */
    weapon_sword: composeArtifact(
      's02',
      // 剑首 + 玉璏缠柄 + 饕餮展翼剑格 + 八面修长剑身
      '<circle cx="25" cy="89" r="7.5"/>' +
      '<path d="M30 82 L54 66 L59 73 L35 89 Z"/>' +
      '<path d="M47 54 C52 57 57 62 61 67 C65 72 70 76 76 79 L69 84 C63 80 58 75 54 70 C50 65 46 61 43 58 Z"/>' +
      '<path d="M59 64 L147 16 L163 13 L154 27 L67 75 Z"/>' +
      '<path d="M20 94 C17 98 15 102 13 105 M23 96 C21 100 19 103 18 106" fill="none"/>',
      // 八面剑身上半受光面（明暗双面强烈立体）
      '<polygon points="60,65 148,16.5 162,13.5 64,69.5"/>' +
      '<polygon points="48,57 59,67 54,70 46,60"/>',
      // 中央剑脊 + 剑格云雷饕餮纹 + 剑柄玉璏箍 + 剑首同心环
      '<path d="M64 69.5 L161 14" stroke-width="1.35"/>' +
      '<path d="M68 63 L142 22" stroke-opacity="0.45" stroke-width="0.8"/>' +
      '<path d="M71 71 L147 29" stroke-opacity="0.45" stroke-width="0.8"/>' +
      '<path d="M51 60 C55 63 59 67 63 72 C65 75 68 77 71 79"/>' +
      '<circle cx="57" cy="68" r="2.2" fill="currentColor" fill-opacity="0.45"/>' +
      '<path d="M36 80 L41 85 M41 76 L46 82 M46 73 L51 78"/>' +
      '<circle cx="25" cy="89" r="3.8"/>' +
      '<path d="M21 95 C18 99 16 102 14 105 M24 96 C22 100 20 104 19 106" stroke-opacity="0.75"/>',
      // 剑脊与双锋锐白高光
      '<path d="M65 69 L161.5 14"/>' +
      '<path d="M62 63.5 L147 16.5" stroke-opacity="0.58"/>' +
      '<path d="M21.5 85.5 C23 84 26 83.5 28 84.5" stroke-opacity="0.65"/>'
    ),

    /* 3. 方天画戟（双对称月牙利刃 + 锋利中央枪尖 + 飘动流苏） */
    weapon_halberd: composeArtifact(
      's03',
      // 长杆与尾鐏 + 中央利枪尖 + 上下对称双月牙刃 + 飘逸流苏
      '<path d="M16 94 L126 32 L129 37 L19 99 Z"/>' +
      '<polygon points="16,94 11,100 19,99"/>' +
      '<path d="M123 33 L156 12 L166 11 L159 20 L130 39 Z"/>' +
      // 上月牙刃
      '<path d="M111 38 C102 25 103 14 115 9 C116 18 121 25 129 30 L121 37 C117 35 113 36 111 38 Z"/>' +
      // 下月牙刃（对称）
      '<path d="M124 41 C132 51 144 55 156 50 C150 42 142 38 133 36 L127 38 Z"/>' +
      // 飘逸戟缨流苏
      '<path d="M107 45 C103 55 98 64 92 71 C98 69 105 64 110 56 C113 62 115 68 114 75 C120 67 122 57 119 46 Z"/>',
      // 枪尖与双月牙外弧亮面
      '<polygon points="124,33.5 156,12.5 164.5,11.8 128,36.2"/>' +
      '<path d="M107 24 C106 16 109 12 114 10 C114 16 117 22 123 27 C115 24 110 23 107 24 Z"/>' +
      '<path d="M135 45 C142 50 148 51 154 49 C149 44 143 41 135 39 Z"/>',
      // 中央枪脊 + 戟耳小孔 + 长杆鎏金箍 + 缨络纹
      '<path d="M127 36 L163 12.5" stroke-width="1.25"/>' +
      '<circle cx="119" cy="27" r="2.2" fill="#0c0907"/>' +
      '<circle cx="137" cy="42" r="2.2" fill="#0c0907"/>' +
      '<circle cx="126" cy="35" r="3.4"/>' +
      '<path d="M35 84 L38 89 M58 71 L61 76 M82 58 L85 63 M105 45 L108 50" stroke-width="1.5"/>' +
      '<path d="M111 47 C108 55 104 62 98 67 M115 47 C116 55 117 62 115 69" stroke-opacity="0.78"/>',
      // 刃口寒光
      '<path d="M127 35.5 L163.5 12"/>' +
      '<path d="M108 32 C104 22 106 14 114 10.5"/>' +
      '<path d="M129 45 C137 51 147 53 155 49.5"/>'
    ),

    /* 4. 丈八蛇矛 / 透甲长枪（曲线蛇矛尖 + 鎏金鐏箍 + 蓬松飘逸枪缨） */
    weapon_spear: composeArtifact(
      's04',
      // 长枪杆与尾鐏 + 金属吞口鐏箍 + 曲线丈八蛇矛刃 + 蓬松枪缨
      '<path d="M14 93 L103 44 L106 49 L17 98 Z"/>' +
      '<polygon points="14,93 9,98 17,98"/>' +
      '<path d="M98 44 L109 38 L115 47 L104 53 Z"/>' +
      '<path d="M108 40 C115 33 122 36 128 29 C134 22 141 25 148 18 C154 14 160 12 165 11 C160 18 156 23 149 27 C142 31 138 38 130 40 C123 42 119 48 112 48 Z"/>' +
      // 蓬松飘逸枪缨
      '<path d="M100 52 C92 59 85 69 83 79 C89 75 94 70 98 64 C96 71 96 78 98 84 C103 77 107 68 108 59 C110 66 112 72 115 76 C117 67 116 58 111 49 Z"/>',
      // 蛇矛上半曲刃高光面
      '<path d="M109 41 C116 34 123 37 129 30 C135 23 142 26 149 19 C155 15 160 13 164 12 C154 19 144 27 132 33 C122 38 116 42 111 44 Z"/>',
      // 曲线矛脊 + 鐏箍云纹 + 枪缨缕缕丝线 + 杆箍
      '<path d="M111 44 C118 39 124 39 131 33 C138 28 144 27 151 21 C156 17 160 14 164 12" stroke-width="1.3"/>' +
      '<path d="M102 44 L108 51 M106 41 L112 48"/>' +
      '<path d="M28 86 L31 91 M52 73 L55 78 M76 60 L79 65" stroke-width="1.4"/>' +
      '<path d="M102 53 C96 60 91 67 88 74 M105 53 C102 62 101 70 101 78 M108 52 C110 59 111 65 113 71" stroke-opacity="0.82"/>',
      // 蛇矛锐白流光
      '<path d="M112 43.5 C119 38.5 125 38.5 132 32.5 C139 27.5 145 26.5 152 20.5 L164 12"/>' +
      '<path d="M109 39.5 C115 33.5 122 36 128 29 C134 22.5 141 25 148 18.5" stroke-opacity="0.56"/>'
    ),

    /* 5. 汉代双曲反弓搭羽箭 */
    weapon_bow: composeArtifact(
      's05',
      // 双曲反曲角弓弓臂 + 弓弣握把 + 搭弦羽箭与三棱箭簇
      '<path d="M44 13 C61 11 76 17 85 28 C93 38 98 44 102 47 L102 65 C98 68 93 74 85 84 C76 95 61 101 44 99 C48 93 56 91 65 86 C75 80 82 72 88 64 L90 48 C82 40 75 32 65 26 C56 21 48 19 44 13 Z"/>' +
      // 弓弣皮缠加厚握把
      '<rect x="90" y="45" width="12" height="22" rx="3"/>' +
      // 羽箭杆 + 三棱箭簇 + 箭尾三羽
      '<path d="M35 55 L146 55 L146 57.5 L35 57.5 Z"/>' +
      '<polygon points="141,56.2 146,50.5 163,56.2 146,62"/>' +
      '<path d="M35 55 L22 47 L30 47 L42 55 Z M35 57.5 L22 65.5 L30 65.5 L42 57.5 Z"/>',
      // 弓臂反曲受光侧面 + 箭簇上半亮面
      '<path d="M49 15 C64 14 77 20 86 30 C92 38 96 43 99 46 L94 46 C87 37 78 27 65 21 C57 18 52 17 49 15 Z"/>' +
      '<path d="M49 97 C64 98 77 92 86 82 C92 74 96 69 99 66 L94 66 C87 75 78 85 65 91 C57 94 52 95 49 97 Z"/>' +
      '<polygon points="142,56.2 146.5,51.2 162,56.2"/>',
      // 细绷拉弯弓弦 + 弓弣缠皮纹 + 弓梢角饰 + 羽箭毛丝
      '<path d="M47 16 L33 56.2 L47 96" stroke-width="1.15" stroke-opacity="0.9"/>' +
      '<path d="M90 50 L102 50 M90 54 L102 54 M90 58 L102 58 M90 62 L102 62"/>' +
      '<path d="M56 17 L61 23 M56 95 L61 89" stroke-width="1.3"/>' +
      '<path d="M27 49 L32 54 M32 49 L37 54 M27 63 L32 58 M32 63 L37 58" stroke-opacity="0.75"/>' +
      '<line x1="142" y1="56.2" x2="161" y2="56.2" stroke-width="1.1"/>',
      // 弓背与三棱箭簇高光
      '<path d="M48 14 C64 13 78 19 88 31 C94 39 98 44 101 46"/>' +
      '<path d="M48 98 C64 99 78 93 88 81" stroke-opacity="0.5"/>' +
      '<path d="M144 56.2 L162 56.2"/>'
    ),

    /* 6. 诸葛雕翎羽扇（9 片错落大雕羽 + 细腻羽轴羽丝 + 玉骨柄与丝结垂穗） */
    weapon_fan: composeArtifact(
      's06',
      // 9 片饱满错落大雕羽展开轮廓 + 玉骨柄 + 丝结垂穗
      '<path d="M90 68 C73 68 58 63 45 55 C34 48 27 40 24 34 C31 31 38 30 43 26 C40 22 42 18 48 18 C54 19 59 17 62 13 C67 11 72 12 75 15 C78 10 83 8 90 8 C97 8 102 10 105 15 C108 12 113 11 118 13 C121 17 126 19 132 18 C138 18 140 22 137 26 C142 30 149 31 156 34 C153 40 146 48 135 55 C122 63 107 68 90 68 Z"/>' +
      // 扇托云纹夹 + 玉骨扇柄 + 垂穗
      '<path d="M78 65 C84 62 96 62 102 65 L97 74 L83 74 Z"/>' +
      '<path d="M85 74 L95 74 L93 96 L87 96 Z"/>' +
      '<path d="M84 96 L96 96 L90 101 Z"/>' +
      '<path d="M90 101 L86 108 M90 101 L90 109 M90 101 L94 108" fill="none"/>',
      // 中央 5 片主雕羽亮面层次
      '<path d="M90 64 C84 44 82 24 90 10 C98 24 96 44 90 64 Z"/>' +
      '<path d="M87 64 C74 47 64 31 64 15 C74 26 83 44 87 64 Z" opacity="0.78"/>' +
      '<path d="M93 64 C106 47 116 31 116 15 C106 26 97 44 93 64 Z" opacity="0.78"/>' +
      '<path d="M83 65 C65 52 49 41 44 26 C57 33 72 48 83 65 Z" opacity="0.58"/>' +
      '<path d="M97 65 C115 52 131 41 136 26 C123 33 108 48 97 65 Z" opacity="0.58"/>',
      // 9 根纤细羽轴 + 两侧斜向羽丝纹理 + 玉柄节环与丝结
      '<path d="M90 64 L90 11 M88 64 L76 14 M92 64 L104 14 M86 64 L61 18 M94 64 L119 18 M84 65 L45 25 M96 65 L135 25 M82 65 L31 35 M98 65 L149 35" stroke-width="1.05"/>' +
      // 细腻羽丝斜纹
      '<path d="M86 24 L90 21 L94 24 M85 33 L90 29 L95 33 M85 43 L90 39 L95 43" stroke-opacity="0.72"/>' +
      '<path d="M68 29 L73 28 L75 33 M112 29 L107 28 L105 33 M52 36 L58 36 L59 41 M128 36 L122 36 L121 41" stroke-opacity="0.65"/>' +
      '<path d="M36 41 L43 42 M144 41 L137 42" stroke-opacity="0.6"/>' +
      // 扇柄玉节与流苏
      '<path d="M84 71 Q90 67 96 71 M86 80 L94 80 M86.5 87 L93.5 87 M87 93 L93 93"/>' +
      '<path d="M90 101 L85 108 M90 101 L90 109 M90 101 L95 108" stroke-opacity="0.82"/>',
      // 中央羽轴与羽尖轻盈高光
      '<path d="M90 61 L90 12 M78 21 C82 14 86 10 90 9.5 C94 10 98 14 102 21"/>' +
      '<path d="M88 76 L88 94" stroke-opacity="0.55"/>'
    ),

    /* 7. 九节古杖 / 金瓜玄杖（盘节分明九节杖身 + 镂空鎏金云头宝珠 + 垂环） */
    weapon_staff: composeArtifact(
      's07',
      // 九节杖身 + 尾铁鐏 + 顶冠镂空云头圆环与宝珠 + 三垂环
      '<path d="M22 93 L123 36 L127 43 L26 100 Z"/>' +
      '<polygon points="22,93 16,99 26,100"/>' +
      // 顶冠镂空鎏金云环
      '<path fill-rule="evenodd" d="M139 14 C149 14 157 22 157 32 C157 42 149 50 139 50 C129 50 121 42 121 32 C121 22 129 14 139 14 Z M139 20 C145.6 20 151 25.4 151 32 C151 38.6 145.6 44 139 44 C132.4 44 127 38.6 127 32 C127 25.4 132.4 20 139 20 Z"/>' +
      // 冠顶宝珠与云头翼
      '<circle cx="139" cy="32" r="5.5"/>' +
      '<path d="M139 14 C143 9 148 8 153 10 C150 14 147 16 144 17 Z"/>' +
      '<path d="M119 36 C115 31 117 24 122 22 L124 27 Z"/>' +
      '<path d="M126 45 C128 53 135 58 143 57 C140 52 138 49 135 47 Z"/>',
      // 杖身上棱亮面 + 宝珠受光面
      '<polygon points="23,93.5 123,37 125,40 25,96.5"/>' +
      '<circle cx="137.5" cy="30.5" r="3"/>',
      // 九道鲜明竹节凸环（共 9 节）
      '<path d="M32 86 L37 94 M43 80 L48 88 M54 74 L59 82 M65 68 L70 76 M76 62 L81 70 M87 56 L92 64 M98 50 L103 58 M109 44 L114 52 M120 38 L125 46" stroke-width="1.75"/>' +
      // 镂空云纹与三枚垂环
      '<circle cx="139" cy="32" r="9.5" stroke-dasharray="3.5 2.5" stroke-opacity="0.78"/>' +
      '<circle cx="156" cy="40" r="3.6" stroke-width="1.35"/>' +
      '<circle cx="148" cy="51" r="3.6" stroke-width="1.35"/>' +
      '<circle cx="129" cy="49" r="3.2" stroke-width="1.25"/>' +
      '<path d="M139 21 L139 26 M139 38 L139 43 M128 32 L133 32 M145 32 L150 32"/>',
      // 杖脊与宝珠高光
      '<path d="M26 92.5 L122 38.5" stroke-opacity="0.62"/>' +
      '<path d="M131 18 C136 15.5 142 15.5 147 18"/>' +
      '<circle cx="137" cy="30" r="1.4" fill="#fff7e2" stroke="none"/>'
    ),

    /* 8. 明光重甲 / 鱼鳞札甲（披膊护肩 + 双圆明光护心镜 + 层叠鳞甲片 + 饕餮革带与垂裙甲） */
    armor_plate: composeArtifact(
      's08',
      // 高领护项 + 对称威武披膊护肩 + 胸甲 + 垂裙甲
      '<path d="M72 13 C79 18 101 18 108 13 L117 18 L136 22 L152 34 L145 53 L126 51 L122 65 L133 97 L102 102 L95 83 L85 83 L78 102 L47 97 L58 65 L54 51 L35 53 L28 34 L44 22 L63 18 Z"/>',
      // 披肩与双圆护心镜亮面
      '<path d="M35 35 L58 26 L56 46 L39 48 Z M145 35 L122 26 L124 46 L141 48 Z"/>' +
      '<circle cx="75" cy="40" r="10"/>' +
      '<circle cx="105" cy="40" r="10"/>' +
      '<polygon points="64,66 116,66 119,74 61,74"/>',
      // 双圆明光护心镜 + 胸带 + 饕餮革带 + 层叠鱼鳞甲片横排纹理 + 披膊与裙甲
      '<circle cx="75" cy="40" r="10.2" stroke-width="1.35"/>' +
      '<circle cx="75" cy="40" r="6" stroke-opacity="0.68"/>' +
      '<circle cx="105" cy="40" r="10.2" stroke-width="1.35"/>' +
      '<circle cx="105" cy="40" r="6" stroke-opacity="0.68"/>' +
      '<path d="M74 18 L75 30 M106 18 L105 30 M85 40 L95 40" stroke-width="1.3"/>' +
      // 鱼鳞札甲横排弧鳞（腹部两排 + 裙甲三排）
      '<path d="M60 54 Q66 58 72 54 Q78 58 84 54 Q90 58 96 54 Q102 58 108 54 Q114 58 120 54"/>' +
      '<path d="M59 61 Q65 65 71 61 Q77 65 83 61 Q89 65 95 61 Q101 65 107 61 Q113 65 119 61"/>' +
      // 饕餮革带与扣环
      '<path d="M58 66 L122 66 M58 74 L122 74" stroke-width="1.3"/>' +
      '<rect x="82" y="64.5" width="16" height="11" rx="2" fill="currentColor" fill-opacity="0.22"/>' +
      '<circle cx="87" cy="69.5" r="1.2" fill="currentColor"/><circle cx="93" cy="69.5" r="1.2" fill="currentColor"/>' +
      // 左右披膊层叠甲叶
      '<path d="M36 33 Q47 36 55 31 M34 41 Q46 44 54 39 M144 33 Q133 36 125 31 M146 41 Q134 44 126 39"/>' +
      // 垂裙甲片纹理
      '<path d="M55 81 Q64 85 73 81 Q79 84 84 81 M96 81 Q101 84 107 81 Q116 85 125 81"/>' +
      '<path d="M51 90 Q62 94 74 90 M106 90 Q118 94 129 90"/>' +
      '<path d="M68 75 L63 99 M112 75 L117 99" stroke-opacity="0.7"/>',
      // 明光镜高光弧与肩檐高光
      '<path d="M70 35 C72 32 76 31.5 79 33 M100 35 C102 32 106 31.5 109 33"/>' +
      '<path d="M44 24 L62 20 M136 24 L118 20 M84 66 L96 66" stroke-opacity="0.65"/>'
    ),

    /* 9. 凤翅 / 兜鍪古战盔（圆润盔顶 + 高耸盔缨顶柱 + 左右凤翅护额 + 层叠顿项护颈） */
    armor_helm: composeArtifact(
      's09',
      // 高耸盔缨顶柱与飘缨 + 圆润立体盔顶 + 左右展翼凤翅 + 层叠护颊顿项
      '<path d="M90 7 C84 12 83 18 87 23 L93 23 C97 18 96 12 90 7 Z"/>' +
      '<path d="M87 12 C76 11 66 15 61 22 C69 20 77 19 85 21 Z M93 12 C104 11 114 15 119 22 C111 20 103 19 95 21 Z"/>' +
      // 主盔体 + 左右凤翅 + 护颊垂甲
      '<path d="M52 57 C52 34 68 21 90 21 C112 21 128 34 128 57 L146 47 C148 56 141 64 132 68 L137 86 L116 98 L104 83 C100 79 95 77 90 77 C85 77 80 79 76 83 L64 98 L43 86 L48 68 C39 64 32 56 34 47 Z"/>',
      // 盔顶左侧高光球面 + 凤翅上缘亮面
      '<path d="M59 54 C60 36 72 25 89 24 L89 56 C76 54 66 54 59 54 Z"/>' +
      '<path d="M37 50 L53 58 L50 65 C42 62 37 56 37 50 Z M143 50 L127 58 L130 65 C138 62 143 56 143 50 Z"/>',
      // 盔顶纵脊与分瓣加强筋 + 眉心兽面额饰 + 凤翅羽纹 + 顿项层叠甲片
      '<path d="M90 22 L90 58" stroke-width="1.4"/>' +
      '<path d="M72 26 C68 35 66 45 66 56 M108 26 C112 35 114 45 114 56"/>' +
      '<path d="M52 58 C65 53 115 53 128 58" stroke-width="1.35"/>' +
      // 眉心菱形兽面护额
      '<path d="M79 56 L90 48 L101 56 L90 66 Z" fill="currentColor" fill-opacity="0.22"/>' +
      '<path d="M85 56 L90 52 L95 56 L90 61 Z"/>' +
      // 凤翅雕羽纹
      '<path d="M39 53 L51 60 M42 59 L52 64 M141 53 L129 60 M138 59 L128 64"/>' +
      // 层叠顿项护颊甲片
      '<path d="M48 73 Q60 76 74 72 M46 81 Q58 84 71 80 M52 89 Q61 91 68 88"/>' +
      '<path d="M132 73 Q120 76 106 72 M134 81 Q122 84 109 80 M128 89 Q119 91 112 88"/>',
      // 盔顶球面锐利高光弧与顶柱光
      '<path d="M68 33 C73 27 81 24 89 23.5"/>' +
      '<path d="M88.5 11 L88.5 21 M56 56 C67 52 78 51 87 51" stroke-opacity="0.62"/>'
    ),

    /* 10. 汉晋织锦战袍大氅（交领右衽宽袖 + 云纹锦边 + 束腰玉带佩绶 + 飘逸下摆） */
    armor_robe: composeArtifact(
      's10',
      // 宽袖交领右衽汉晋大袍
      '<path d="M72 13 L90 25 L108 13 L128 20 L156 36 L146 69 L125 65 L120 48 L127 98 C113 102 67 102 53 98 L60 48 L55 65 L34 69 L24 36 L52 20 Z"/>',
      // 左胸与宽袖受光立体折面
      '<polygon points="72,15 89,27 72,56 58,46 53,22"/>' +
      '<polygon points="27,37 52,23 56,47 36,66"/>' +
      '<polygon points="62,64 89,64 89,99 56,97"/>',
      // 交领右衽厚锦领缘 + 宽袖云纹锦边 + 束腰玉带佩绶 + 下摆褶皱与云边
      '<path d="M72 14 L101 56 M66 17 L95 57" stroke-width="1.35"/>' +
      '<path d="M108 14 L89 40 M114 17 L95 43" stroke-width="1.25"/>' +
      // 束腰玉带（带玉銙）与居中垂绶
      '<path d="M58 56 L122 56 M57 63 L123 63" stroke-width="1.35"/>' +
      '<rect x="65" y="57.5" width="7" height="4" rx="0.8"/><rect x="85" y="57" width="10" height="5" rx="1" fill="currentColor" fill-opacity="0.28"/><rect x="108" y="57.5" width="7" height="4" rx="0.8"/>' +
      // 中垂玉佩与丝绶
      '<path d="M87 63 L85 95 L90 98 L95 95 L93 63" stroke-width="1.15"/>' +
      '<circle cx="90" cy="76" r="3.2"/>' +
      // 宽袖锦边回纹
      '<path d="M31 35 L39 67 M149 35 L141 67" stroke-width="1.2"/>' +
      '<path d="M35 44 C38 42 40 46 37 48 M145 44 C142 42 140 46 143 48" stroke-opacity="0.72"/>' +
      // 飘逸下摆褶皱与底部云纹边
      '<path d="M68 66 L63 97 M77 66 L75 98 M103 66 L105 98 M112 66 L117 97" stroke-opacity="0.62"/>' +
      '<path d="M54 93 C68 96 112 96 126 93" stroke-dasharray="4 2.5"/>',
      // 领缘与肩袖高光
      '<path d="M71 15 L99 54 M52 21 L27 36 M128 21 L153 36" stroke-opacity="0.62"/>' +
      '<path d="M86 58 L94 58"/>'
    ),

    /* 11. 古青铜护心宝镜（双层凸缘八出菱花圆镜 + 中心兽钮 + 放射云雷连弧纹 + 镜面斜反光） */
    armor_mirror: composeArtifact(
      's11',
      // 八出葵花/菱花厚缘青铜宝镜外轮廓
      '<path d="M90 10 C98 10 104 14 109 18 C116 17 123 20 127 27 C131 33 135 39 135 46 C138 52 138 60 135 66 C135 73 131 79 127 85 C123 92 116 95 109 94 C104 98 98 102 90 102 C82 102 76 98 71 94 C64 95 57 92 53 85 C49 79 45 73 45 66 C42 60 42 52 45 46 C45 39 49 33 53 27 C57 20 64 17 71 18 C76 14 82 10 90 10 Z"/>',
      // 凸缘亮面与镜面斜向青铜光带
      '<circle cx="90" cy="56" r="35" opacity="0.65"/>' +
      '<polygon points="62,38 82,22 96,24 64,52" opacity="0.55"/>' +
      '<circle cx="90" cy="56" r="9"/>',
      // 双层凸缘环 + 连弧纹 + 放射状云雷古纹 + 八乳钉 + 中心高浮雕兽钮
      '<circle cx="90" cy="56" r="37.5" stroke-width="1.45"/>' +
      '<circle cx="90" cy="56" r="31.5" stroke-width="1.1"/>' +
      '<circle cx="90" cy="56" r="22" stroke-dasharray="5 3" stroke-opacity="0.82"/>' +
      '<circle cx="90" cy="56" r="14.5" stroke-width="1.05"/>' +
      // 八瓣连弧纹
      '<path d="M90 25 Q99 28 105 34 Q114 39 117 48 Q121 56 117 64 Q114 73 105 78 Q99 84 90 87 Q81 84 75 78 Q66 73 63 64 Q59 56 63 48 Q66 39 75 34 Q81 28 90 25" stroke-opacity="0.76"/>' +
      // 四方乳钉与云雷放射纹
      '<circle cx="90" cy="30" r="1.8" fill="currentColor"/><circle cx="90" cy="82" r="1.8" fill="currentColor"/>' +
      '<circle cx="64" cy="56" r="1.8" fill="currentColor"/><circle cx="116" cy="56" r="1.8" fill="currentColor"/>' +
      '<path d="M72 38 L78 44 M108 38 L102 44 M72 74 L78 68 M108 74 L102 68" stroke-width="1.2"/>' +
      // 中心兽钮
      '<circle cx="90" cy="56" r="8.2" fill="currentColor" fill-opacity="0.22" stroke-width="1.35"/>' +
      '<path d="M86 55 C87 52 93 52 94 55 C93 58 87 58 86 55 Z M88 56 L92 56"/>',
      // 斜向铜镜反光与镜钮高光
      '<path d="M64 41 L82 26 M69 47 L89 30" stroke-width="1.1" stroke-opacity="0.72"/>' +
      '<path d="M85 52 C87 49.5 91 49 94 50.5"/>' +
      '<path d="M63 26 C71 19 80 16 90 15.5" stroke-opacity="0.5"/>'
    ),

    /* 12. 汉代铜奔马式昂首飞驰骏马（肌肉曲线 + 飞扬长鬃飘尾 + 鎏金马鞍障泥与马镫） */
    mount_horse: composeArtifact(
      's12',
      // 飞扬飘尾
      '<path d="M44 55 C33 52 22 57 14 68 C21 67 27 65 32 62 C27 68 23 73 20 79 C29 74 37 68 45 61 Z"/>' +
      // 铜奔马雕塑主体（昂首嘶鸣、矫健肩胸、收腹、四蹄凌空飞驰）
      '<path d="M43 56 C46 45 57 40 72 41 C84 42 94 42 104 37 C112 31 118 22 125 15 L128 9 L132 14 C136 14 140 16 145 21 L155 29 C157 32 154 37 149 38 L140 35 C136 37 132 42 129 48 C136 49 144 52 152 57 L160 64 L154 68 L144 61 C138 58 131 56 123 57 L129 74 L138 86 L132 90 L120 77 L112 63 C99 66 83 66 69 62 L58 80 L47 93 L41 90 L50 76 L55 64 L41 78 L31 85 L27 81 L37 70 L45 59 Z"/>',
      // 马颈、胸肌、背脊、臀部肌肉受光雕面
      '<path d="M104 38 C112 31 119 22 126 16 C132 17 138 20 144 25 C135 28 128 35 123 44 C115 44 109 42 104 38 Z"/>' +
      '<path d="M51 54 C54 46 63 43 74 44 C69 49 62 54 53 57 Z"/>' +
      '<path d="M111 49 C117 45 125 46 130 51 C124 55 117 55 111 52 Z"/>',
      // 飞扬长鬃 + 鎏金汉式马鞍 + 云纹障泥 + 缰绳 + 马镫 + 矫健肌肉线条
      '<path d="M123 16 C117 17 112 20 107 24 M119 22 C113 23 108 26 102 30 M114 28 C108 29 103 32 98 36" stroke-width="1.35"/>' +
      // 鎏金马鞍（前高后高鞍桥）与云纹障泥
      '<path d="M74 41 C77 35 82 35 85 40 C90 42 96 42 101 38 C104 34 108 35 108 40" fill="currentColor" fill-opacity="0.28" stroke-width="1.35"/>' +
      '<path d="M75 43 L71 57 C82 60 97 60 107 56 L104 42 Z" fill="currentColor" fill-opacity="0.16" stroke-width="1.2"/>' +
      '<path d="M77 51 C83 48 89 53 95 50 C99 48 102 51 104 53" stroke-opacity="0.82"/>' +
      // 马镫与镫带
      '<path d="M90 58 L89 69 M85 69 C85 74 93 74 93 69 Z" stroke-width="1.25"/>' +
      // 笼头、缰绳、马眼与蹄饰
      '<path d="M148 31 L138 24 L133 30 M139 33 C128 38 117 40 105 38" stroke-opacity="0.85"/>' +
      '<circle cx="137" cy="22.5" r="1.4" fill="currentColor"/>' +
      '<path d="M108 55 C115 53 121 51 126 52 M56 54 C61 52 67 52 71 55" stroke-opacity="0.65"/>' +
      // 飘尾丝缕
      '<path d="M40 58 C32 58 25 61 19 66 M41 61 C34 64 28 69 24 75" stroke-opacity="0.75"/>',
      // 铜奔马脖颈、背脊与鞍桥锐利流光
      '<path d="M105 37 C113 30 119 21 127 14"/>' +
      '<path d="M51 47 C58 42 66 41 74 42 M131 15 L144 22"/>' +
      '<path d="M153 64 L158 65 M133 85 L136 88 M43 89 L47 91" stroke-opacity="0.7"/>'
    ),

    /* 13. 古风四轮木车（双大木轮多辐 + 曲木车辕 + 雕栏车厢与华盖） */
    mount_chariot: composeArtifact(
      's13',
      // 华盖顶棚 + 支柱 + 车厢栏格 + 曲木车辕 + 双大木轮
      '<path d="M54 27 C72 17 112 17 132 27 L127 32 C108 26 76 26 59 32 Z"/>' +
      '<path d="M22 65 C34 62 46 61 58 61 L58 43 L122 43 L124 64 L145 64 C153 64 159 60 163 54 L166 57 C161 65 154 70 144 70 L54 70 L20 70 Z"/>' +
      // 前后两只大木轮（evenodd 镂空轮圈）
      '<path fill-rule="evenodd" d="M64 58 C75 58 84 67 84 78 C84 89 75 98 64 98 C53 98 44 89 44 78 C44 67 53 58 64 58 Z M64 63 C55.7 63 49 69.7 49 78 C49 86.3 55.7 93 64 93 C72.3 93 79 86.3 79 78 C79 69.7 72.3 63 64 63 Z"/>' +
      '<circle cx="64" cy="78" r="5"/>' +
      '<path fill-rule="evenodd" d="M122 58 C133 58 142 67 142 78 C142 89 133 98 122 98 C111 98 102 89 102 78 C102 67 111 58 122 58 Z M122 63 C113.7 63 107 69.7 107 78 C107 86.3 113.7 93 122 93 C130.3 93 137 86.3 137 78 C137 69.7 130.3 63 122 63 Z"/>' +
      '<circle cx="122" cy="78" r="5"/>',
      // 华盖受光弧面 + 车厢上部亮面
      '<path d="M58 26 C75 19 110 19 128 26 L124 29 C108 23 78 23 62 29 Z"/>' +
      '<rect x="61" y="45" width="58" height="9" opacity="0.65"/>',
      // 华盖支柱与垂穗 + 车厢木栏格 + 12 辐车轮辐条
      '<path d="M64 31 L64 43 M93 26 L93 43 M120 31 L120 43" stroke-width="1.45"/>' +
      '<path d="M56 30 L56 38 M130 30 L130 38" stroke-opacity="0.78"/>' +
      // 车厢雕花栏格
      '<path d="M58 53 L122 53 M70 43 L70 64 M82 43 L82 64 M94 43 L94 64 M106 43 L106 64 M118 43 L118 64"/>' +
      // 前轮 8 主辐条
      '<path d="M64 63 L64 93 M49 78 L79 78 M53.4 67.4 L74.6 88.6 M74.6 67.4 L53.4 88.6"/>' +
      // 后轮 8 主辐条
      '<path d="M122 63 L122 93 M107 78 L137 78 M111.4 67.4 L132.6 88.6 M132.6 67.4 L111.4 88.6"/>' +
      '<circle cx="64" cy="78" r="2" fill="currentColor"/><circle cx="122" cy="78" r="2" fill="currentColor"/>' +
      // 车辕前端横衡
      '<path d="M160 52 L168 60" stroke-width="1.5"/>',
      // 华盖脊光与轮缘高光
      '<path d="M62 24 C78 18.5 108 18.5 124 24"/>' +
      '<path d="M51 66 C55 62 59 60 64 60 M109 66 C113 62 117 60 122 60"/>'
    ),

    /* 14. 半展古竹简兵书卷轴（左侧卷筒 + 7 枚编连竹简 + 双道编绳 + 古篆刻线） */
    treasure_scroll: composeArtifact(
      's14',
      // 左侧卷筒与上下玉轴头
      '<rect x="26" y="22" width="18" height="68" rx="8"/>' +
      '<path d="M31 14 L39 14 L39 22 L31 22 Z M31 90 L39 90 L39 98 L31 98 Z"/>' +
      // 展开的 7 枚错落编连竹简
      '<rect x="47" y="25" width="13" height="62" rx="2"/>' +
      '<rect x="63" y="24" width="13" height="64" rx="2"/>' +
      '<rect x="79" y="23" width="13" height="66" rx="2"/>' +
      '<rect x="95" y="24" width="13" height="64" rx="2"/>' +
      '<rect x="111" y="25" width="13" height="62" rx="2"/>' +
      '<rect x="127" y="26" width="13" height="60" rx="2"/>' +
      '<rect x="143" y="27" width="13" height="58" rx="2"/>',
      // 卷筒高光柱面与竹简受光半面
      '<rect x="29" y="24" width="6" height="64" rx="3"/>' +
      '<rect x="49" y="26" width="5" height="60" opacity="0.62"/>' +
      '<rect x="65" y="25" width="5" height="62" opacity="0.68"/>' +
      '<rect x="81" y="24" width="5" height="64" opacity="0.72"/>' +
      '<rect x="97" y="25" width="5" height="62" opacity="0.68"/>' +
      '<rect x="113" y="26" width="5" height="60" opacity="0.62"/>' +
      '<rect x="129" y="27" width="5" height="58" opacity="0.58"/>' +
      '<rect x="145" y="28" width="5" height="56" opacity="0.52"/>',
      // 卷筒螺环 + 上下双道编绳交叉结 + 7 枚竹简古篆刻画线
      '<ellipse cx="35" cy="25" rx="6.5" ry="2.2"/>' +
      '<path d="M44 36 L157 36 M44 39 L157 39 M44 73 L157 73 M44 76 L157 76" stroke-width="1.2"/>' +
      // 编绳结节
      '<path d="M60 35 L63 40 M76 35 L79 40 M92 35 L95 40 M108 35 L111 40 M124 35 L127 40 M140 35 L143 40" stroke-width="1.2"/>' +
      '<path d="M60 72 L63 77 M76 72 L79 77 M92 72 L95 77 M108 72 L111 77 M124 72 L127 77 M140 72 L143 77" stroke-width="1.2"/>' +
      // 古篆竖排刻线（略带字形变化）
      '<path d="M53.5 44 L53.5 49 M51.5 46.5 L55.5 46.5 M53.5 53 L53.5 60 M52 64 L55 68" stroke-opacity="0.8"/>' +
      '<path d="M69.5 44 L69.5 51 M67.5 48 L71.5 48 M69.5 55 L69.5 63 M68 66 L71 66" stroke-opacity="0.8"/>' +
      '<path d="M85.5 43 L85.5 50 M83.5 46 L87.5 46 M83.5 54 L87.5 54 M85.5 54 L85.5 65" stroke-opacity="0.82"/>' +
      '<path d="M101.5 44 L101.5 52 M99.5 49 L103.5 49 M101.5 56 L101.5 64 M100 67 L103 67" stroke-opacity="0.8"/>' +
      '<path d="M117.5 45 L117.5 51 M115.5 55 L119.5 55 M117.5 55 L117.5 66" stroke-opacity="0.78"/>' +
      '<path d="M133.5 45 L133.5 53 M131.5 58 L135.5 58 M133.5 58 L133.5 65" stroke-opacity="0.75"/>' +
      '<path d="M149.5 46 L149.5 55 M147.5 60 L151.5 60 L151.5 66 L147.5 66 Z" stroke-opacity="0.8"/>',
      // 卷筒棱光与竹简顶缘亮光
      '<path d="M31 26 L31 86 M48 26 L59 26 M64 25 L75 25 M80 24 L91 24 M96 25 L107 25"/>'
    ),

    /* 15. 和氏璧 / 云龙古玉璧（双环古玉璧 + 谷纹云雷环纹 + 中式磐结丝绦与双垂流苏） */
    treasure_jade: composeArtifact(
      's15',
      // 上方挂绳与中式磐结 + 中空双环玉璧 + 下方玉珠与双垂流苏
      '<path d="M90 7 L90 16"/>' +
      '<path d="M77 16 C81 11 87 11 90 15 C93 11 99 11 103 16 C99 21 93 21 90 18 C87 21 81 21 77 16 Z"/>' +
      '<path fill-rule="evenodd" d="M90 21 C109.3 21 125 36.7 125 56 C125 75.3 109.3 91 90 91 C70.7 91 55 75.3 55 56 C55 36.7 70.7 21 90 21 Z M90 44 C83.4 44 78 49.4 78 56 C78 62.6 83.4 68 90 68 C96.6 68 102 62.6 102 56 C102 49.4 96.6 44 90 44 Z"/>' +
      '<circle cx="90" cy="94" r="3.4"/>' +
      '<path d="M87 96 L80 107 L85 107 L89 97 Z M93 96 L100 107 L95 107 L91 97 Z"/>',
      // 玉璧左上温润弧光面
      '<path d="M62 42 C68 29 82 22 96 24 C84 28 73 36 68 48 Z" opacity="0.72"/>',
      // 内外双凸弦纹 + 谷纹圆点阵列 + 四方云龙卷纹 + 磐结纹与流苏丝线
      '<circle cx="90" cy="56" r="31" stroke-width="1.15"/>' +
      '<circle cx="90" cy="56" r="15.5" stroke-width="1.15"/>' +
      '<circle cx="90" cy="56" r="23.5" stroke-dasharray="4 3.5" stroke-opacity="0.78"/>' +
      // 四方云龙纹卷耳
      '<path d="M84 31 C87 27 93 27 96 31 C93 34 87 34 84 31 Z"/>' +
      '<path d="M84 81 C87 78 93 78 96 81 C93 85 87 85 84 81 Z"/>' +
      '<path d="M65 50 C61 53 61 59 65 62 C68 59 68 53 65 50 Z"/>' +
      '<path d="M115 50 C119 53 119 59 115 62 C112 59 112 53 115 50 Z"/>' +
      // 斜向精雕谷纹乳点
      '<circle cx="72" cy="38" r="1.5" fill="currentColor"/><circle cx="108" cy="38" r="1.5" fill="currentColor"/>' +
      '<circle cx="72" cy="74" r="1.5" fill="currentColor"/><circle cx="108" cy="74" r="1.5" fill="currentColor"/>' +
      '<circle cx="77" cy="43" r="1.1" fill="currentColor"/><circle cx="103" cy="43" r="1.1" fill="currentColor"/>' +
      '<circle cx="77" cy="69" r="1.1" fill="currentColor"/><circle cx="103" cy="69" r="1.1" fill="currentColor"/>' +
      // 磐结细纹与双垂流苏丝
      '<path d="M84 16 L96 16 M90 12 L90 21"/>' +
      '<path d="M86 98 L82 106 M88 98 L85 107 M94 98 L98 106 M92 98 L95 107" stroke-opacity="0.82"/>',
      // 玉璧润泽弧光
      '<path d="M64 38 C70 28 80 23 92 22.5"/>' +
      '<path d="M97 65 C101 62 103 57 102 52" stroke-opacity="0.58"/>'
    ),

    /* 16. 兽面青铜礼鼎（庄严三足两耳 + 饕餮云雷纹腰带 + 扉棱与回纹鼎沿） */
    treasure_vessel: composeArtifact(
      's16',
      // 左右直立镂空鼎耳
      '<path fill-rule="evenodd" d="M51 31 L51 16 C51 12 63 12 63 16 L63 31 Z M55 28 L55 18 L59 18 L59 28 Z"/>' +
      '<path fill-rule="evenodd" d="M117 31 L117 16 C117 12 129 12 129 16 L129 31 Z M121 28 L121 18 L125 18 L125 28 Z"/>' +
      // 鼎沿折唇 + 厚重圆浑鼎腹
      '<path d="M40 31 L140 31 L136 39 C135 61 118 76 90 76 C62 76 45 61 44 39 Z"/>' +
      // 三根庄严柱足（中足略靠后，左右双足稳健外展）
      '<path d="M55 70 L49 99 L59 99 L65 74 Z"/>' +
      '<path d="M125 70 L131 99 L121 99 L115 74 Z"/>' +
      '<path d="M85 75 L84 96 L96 96 L95 75 Z"/>',
      // 鼎腹左侧高光曲面与三足受光棱
      '<path d="M48 39 L74 39 C74 58 76 70 84 74 C63 73 49 60 48 39 Z"/>' +
      '<polygon points="55,72 60,73 54,98 50,98"/>' +
      '<polygon points="86,76 90,76 89,95 85,95"/>',
      // 回纹鼎沿 + 扉棱（中棱与左右棱）+ 饕餮兽面主纹 + 云雷地纹 + 鼎足弦纹
      '<path d="M44 38 L136 38 M45 45 L135 45" stroke-width="1.2"/>' +
      // 回纹鼎口带
      '<path d="M50 41.5 L58 41.5 M64 41.5 L72 41.5 M78 41.5 L86 41.5 M94 41.5 L102 41.5 M108 41.5 L116 41.5 M122 41.5 L130 41.5" stroke-width="1.35"/>' +
      // 中央立体扉棱
      '<path d="M90 38 L90 75" stroke-width="1.75"/>' +
      // 饕餮兽面纹（双目、卷角、鼻梁、张口云卷）
      '<ellipse cx="77" cy="54" rx="4.2" ry="2.6" fill="currentColor" fill-opacity="0.32"/>' +
      '<ellipse cx="103" cy="54" rx="4.2" ry="2.6" fill="currentColor" fill-opacity="0.32"/>' +
      '<circle cx="77" cy="54" r="1.1" fill="currentColor"/><circle cx="103" cy="54" r="1.1" fill="currentColor"/>' +
      '<path d="M84 49 C78 46 68 47 63 53 C61 57 65 62 71 61 M96 49 C102 46 112 47 117 53 C119 57 115 62 109 61" stroke-width="1.2"/>' +
      '<path d="M74 64 C80 68 85 68 90 64 C95 68 100 68 106 64"/>' +
      '<path d="M54 54 C57 52 59 55 56 58 M126 54 C123 52 121 55 124 58" stroke-opacity="0.75"/>' +
      // 三足兽首弦纹
      '<path d="M54 80 L63 80 M52 87 L61 87 M117 80 L126 80 M119 87 L128 87 M85 83 L95 83"/>',
      // 鼎沿与扉棱青铜高光
      '<path d="M42 32.5 L138 32.5"/>' +
      '<path d="M90 40 L90 72 M53 16 L61 16 M119 16 L127 16" stroke-opacity="0.65"/>'
    ),

    /* 17. 太玄古符 / 虎符令牌（古风云头令牌 + 双线边框 + 神秘古篆符文与北斗星点 + 顶部挂环） */
    treasure_talisman: composeArtifact(
      's17',
      // 顶部挂环 + 云头收腰古令牌 + 底部垂穗
      '<circle cx="90" cy="14" r="5" fill="none"/>' +
      '<path d="M90 15 C96 15 101 19 104 23 L116 23 C121 23 124 27 124 32 L124 44 L120 49 L124 54 L124 83 C124 88 118 92 109 94 L90 101 L71 94 C62 92 56 88 56 83 L56 54 L60 49 L56 44 L56 32 C56 27 59 23 64 23 L76 23 C79 19 84 15 90 15 Z"/>' +
      '<path d="M90 101 L86 108 M90 101 L90 109 M90 101 L94 108" fill="none"/>',
      // 令牌左半立体斜切受光面
      '<path d="M90 17 L90 99 L72 93 C63 90 58 87 58 82 L58 55 L62 49 L58 43 L58 32 C58 28 60 25 65 25 L77 25 C80 21 84 17 90 17 Z" opacity="0.68"/>',
      // 顶部挂孔与绳结 + 双线内框 + 神秘古篆符文 + 北斗七星星点连线
      '<circle cx="90" cy="14" r="4.8" stroke-width="1.35"/>' +
      '<circle cx="90" cy="23" r="2.2" fill="#0c0907"/>' +
      // 内框双线与四角云纹
      '<path d="M63 30 L117 30 L117 44 L114 49 L117 54 L117 82 L90 93 L63 82 L63 54 L66 49 L63 44 Z" stroke-width="1.15"/>' +
      '<path d="M67 34 L113 34 L113 79 L90 88 L67 79 Z" stroke-opacity="0.58"/>' +
      // 居中神秘太玄古篆符文
      '<path d="M77 41 L103 41 M81 46 L99 46 M90 36 L90 82" stroke-width="1.3"/>' +
      '<path d="M76 53 C82 49 98 49 104 53 C98 58 82 58 76 63 C82 68 98 68 104 63" stroke-width="1.25"/>' +
      '<path d="M80 73 L90 79 L100 73"/>' +
      // 四角与符旁星点
      '<circle cx="73" cy="39" r="1.4" fill="currentColor"/><circle cx="107" cy="39" r="1.4" fill="currentColor"/>' +
      '<circle cx="73" cy="74" r="1.4" fill="currentColor"/><circle cx="107" cy="74" r="1.4" fill="currentColor"/>' +
      '<circle cx="90" cy="36" r="1.6" fill="currentColor"/>' +
      // 垂穗
      '<path d="M90 101 L85 108 M90 101 L90 109 M90 101 L95 108" stroke-opacity="0.82"/>',
      // 令牌云头与主符中轴锐利高光
      '<path d="M65 24.5 L77 24.5 C80 20 84 16.5 90 16.5"/>' +
      '<path d="M90 38 L90 80" stroke-opacity="0.68"/>'
    ),
  };

  function getSilhouetteMarkup(type, name) {
    const key = getSilhouetteKey(type, name);
    return SILHOUETTES[key] || SILHOUETTES.weapon_sword;
  }

  /* ==========================================================================
   * 7. 珍品双层古风八卦 / 星宿云纹铭文光阵 SVG（viewBox="0 0 180 112"）
   * ========================================================================== */

  const RUNES_SVG = `<svg class="silhouette-runes" viewBox="0 0 180 112" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-rune-aura" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="currentColor" stop-opacity="0.18"/>
      <stop offset="68%" stop-color="currentColor" stop-opacity="0.06"/>
      <stop offset="100%" stop-color="currentColor" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <ellipse cx="90" cy="56" rx="74" ry="46" fill="url(#ffx-art-rune-aura)"/>

  <!-- 外层星宿双轨法环 -->
  <ellipse cx="90" cy="56" rx="72" ry="44" fill="none" stroke="currentColor" stroke-width="1.15" stroke-dasharray="10 5 2 5" opacity="0.86"/>
  <ellipse cx="90" cy="56" rx="64" ry="38" fill="none" stroke="currentColor" stroke-width="0.75" opacity="0.58"/>
  <!-- 内层八卦罗盘环 -->
  <ellipse cx="90" cy="56" rx="50" ry="29" fill="none" stroke="currentColor" stroke-width="0.95" stroke-dasharray="4 3.5" opacity="0.78"/>
  <ellipse cx="90" cy="56" rx="43" ry="24" fill="none" stroke="currentColor" stroke-width="0.65" opacity="0.45"/>

  <!-- 八方古风八卦卦象（乾坤震巽坎离艮兑） -->
  <g stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity="0.92">
    <!-- 正北：乾 ☰ -->
    <path d="M84 14.5 L96 14.5 M84 17.5 L96 17.5 M84 20.5 L96 20.5"/>
    <!-- 正南：坤 ☷ -->
    <path d="M84 91.5 L88.5 91.5 M91.5 91.5 L96 91.5 M84 94.5 L88.5 94.5 M91.5 94.5 L96 94.5 M84 97.5 L88.5 97.5 M91.5 97.5 L96 97.5"/>
    <!-- 正西：离 ☲ -->
    <path d="M22 50 L22 62 M25 50 L25 54.5 M25 57.5 L25 62 M28 50 L28 62"/>
    <!-- 正东：坎 ☵ -->
    <path d="M152 50 L152 54.5 M152 57.5 L152 62 M155 50 L155 62 M158 50 L158 54.5 M158 57.5 L158 62"/>
    <!-- 西北：巽 -->
    <path d="M36 27 L43 22 M38 29.5 L45 24.5 M40 32 L42.8 30 M44.5 28.8 L47 27"/>
    <!-- 东北：艮 -->
    <path d="M137 22 L144 27 M135 24.5 L137.8 26.5 M139.5 27.8 L142 29.5 M133 27 L135.8 29 M137.5 30.2 L140 32"/>
    <!-- 西南：震 -->
    <path d="M36 85 L38.8 87 M40.5 88.2 L43 90 M38 82.5 L40.8 84.5 M42.5 85.8 L45 87.5 M40 80 L47 85"/>
    <!-- 东南：兑 -->
    <path d="M137 90 L139.8 88 M141.5 86.8 L144 85 M135 87.5 L142 82.5 M133 85 L140 80"/>
  </g>

  <!-- 四隅如意云纹与星宿节点 -->
  <g fill="none" stroke="currentColor" stroke-width="0.95" stroke-linecap="round" opacity="0.82">
    <path d="M14 56 L20 56 M160 56 L166 56 M90 6 L90 11 M90 101 L90 106"/>
    <path d="M26 24 C29 20 35 20 37 23 M154 24 C151 20 145 20 143 23 M26 88 C29 92 35 92 37 89 M154 88 C151 92 145 92 143 89"/>
  </g>
  <g fill="currentColor" opacity="0.92">
    <circle cx="90" cy="9" r="1.7"/><circle cx="90" cy="103" r="1.7"/>
    <circle cx="17" cy="56" r="1.7"/><circle cx="163" cy="56" r="1.7"/>
    <circle cx="48" cy="21" r="1.3"/><circle cx="132" cy="21" r="1.3"/>
    <circle cx="48" cy="91" r="1.3"/><circle cx="132" cy="91" r="1.3"/>
    <circle cx="31" cy="38" r="1.1"/><circle cx="149" cy="38" r="1.1"/>
    <circle cx="31" cy="74" r="1.1"/><circle cx="149" cy="74" r="1.1"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 8. 损毁崩碎多分支锯齿状灼热熔岩裂纹 SVG（viewBox="0 0 180 112"）
   * ========================================================================== */

  const CRACKS_SVG = `<svg class="silhouette-cracks" viewBox="0 0 180 112" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
  <defs>
    <radialGradient id="ffx-art-crk-core" cx="50%" cy="50%" r="48%">
      <stop offset="0%" stop-color="#fff4c4" stop-opacity="0.72"/>
      <stop offset="35%" stop-color="#ff6a1a" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#b81d0c" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <!-- 崩裂中心灼热冲击晕 -->
  <ellipse cx="90" cy="56" rx="42" ry="30" fill="url(#ffx-art-crk-core)"/>

  <!-- 1. 外层赤红灼裂辉光（宽边） -->
  <g fill="none" stroke="#e63312" stroke-opacity="0.62" stroke-linecap="round" stroke-linejoin="round">
    <path d="M93 12 L84 30 L96 44 L81 60 L92 78 L83 100" stroke-width="5.2"/>
    <path d="M84 30 L62 24 L44 33 L30 29" stroke-width="3.8"/>
    <path d="M96 44 L121 34 L139 42 L154 37" stroke-width="4"/>
    <path d="M81 60 L57 67 L40 61 L26 71" stroke-width="3.8"/>
    <path d="M92 78 L116 74 L134 86 L151 82" stroke-width="3.6"/>
    <path d="M89 51 L111 58 L128 53" stroke-width="3.2"/>
    <path d="M85 45 L67 48 L52 43" stroke-width="3"/>
  </g>

  <!-- 2. 中层炽橙熔岩裂口 -->
  <g fill="none" stroke="#ff7c24" stroke-opacity="0.94" stroke-linecap="round" stroke-linejoin="round">
    <path d="M93 12 L84 30 L96 44 L81 60 L92 78 L83 100" stroke-width="2.5"/>
    <path d="M84 30 L62 24 L44 33 L30 29" stroke-width="1.9"/>
    <path d="M96 44 L121 34 L139 42 L154 37" stroke-width="2"/>
    <path d="M81 60 L57 67 L40 61 L26 71" stroke-width="1.9"/>
    <path d="M92 78 L116 74 L134 86 L151 82" stroke-width="1.8"/>
    <path d="M89 51 L111 58 L128 53 M85 45 L67 48 L52 43" stroke-width="1.5"/>
    <!-- 次级微碎裂支脉 -->
    <path d="M62 24 L56 15 M121 34 L128 22 M57 67 L51 81 M116 74 L124 65 M71 48 L65 56 M109 58 L114 67" stroke-width="1.15"/>
  </g>

  <!-- 3. 白热熔芯锐利主裂缝 -->
  <g fill="none" stroke="#fff8dc" stroke-opacity="0.96" stroke-linecap="round" stroke-linejoin="round">
    <path d="M92 15 L84 30 L96 44 L81 60 L92 78 L84 96" stroke-width="1.1"/>
    <path d="M84 30 L62 24 L45 32 M96 44 L121 34 L138 41 M81 60 L57 67 L41 62 M92 78 L115 74 L132 85" stroke-width="0.85"/>
    <path d="M89 51 L110 58 M85 45 L68 48" stroke-width="0.75"/>
  </g>

  <!-- 崩裂节点炽白火点 -->
  <g fill="#fffbe6">
    <circle cx="84" cy="30" r="1.9"/>
    <circle cx="96" cy="44" r="2.2"/>
    <circle cx="81" cy="60" r="2.1"/>
    <circle cx="92" cy="78" r="1.8"/>
  </g>
</svg>`;

  /* ==========================================================================
   * 9. 暗铜古风控制图标（20×20）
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
   * 10. 导出 window.ForgeArt
   * ========================================================================== */

  global.ForgeArt = {
    FURNACE_BACK_SVG: FURNACE_BACK_SVG,
    FURNACE_FRONT_SVG: FURNACE_FRONT_SVG,
    ANVIL_SVG: ANVIL_SVG,
    BILLET_SVG: BILLET_SVG,
    HAMMER_SVG: HAMMER_SVG,
    RUNES_SVG: RUNES_SVG,
    CRACKS_SVG: CRACKS_SVG,
    ICONS: ICONS,
    SILHOUETTE_KEYS: SILHOUETTE_KEYS,
    getSilhouetteKey: getSilhouetteKey,
    getSilhouetteMarkup: getSilhouetteMarkup,
  };
})(typeof window !== 'undefined' ? window : globalThis);
