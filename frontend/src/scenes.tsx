// Декоративные SVG-сцены «путешествие командировки» (фирменные цвета: белый/синий/красный).
// Плоский минималистичный стиль, без анимаций — по правилам дизайна проекта.
//
// ФОНЫ страниц (во весь экран, позади контента):
//   SceneOfficeWide      — вечерний офис, сотрудник смотрит на самолёт (создание заявки)
//   StageBackground      — фон по этапу: вечер → ночь → аэропорт → полёт над облаками
// БАННЕРЫ-полосы в карточке заявки (StageBanner) — отдельные, их не трогаем.

type OfficeVariant = 'evening' | 'night' | 'rain'

const OFFICE_PALETTES = {
  evening: {
    skyTop: '#31518f', skyMid: '#8a63a3', skyLow: '#f2925e', skyHorizon: '#ffc07e',
    cloud: '#e8a7c0', cloudOp: 0.75,
    cityFar: '#3a4a70', cityNear: '#2b3a5c', litWindow: '#ffd98a',
    frame: '#26334f', sill: '#2e3c5c', floor: '#39466a',
    ink: '#141d30', glow: '#ffb45e',
  },
  night: {
    skyTop: '#141f42', skyMid: '#2c3468', skyLow: '#5a4680', skyHorizon: '#b06148',
    cloud: '#5d5480', cloudOp: 0.6,
    cityFar: '#242f4e', cityNear: '#1a2440', litWindow: '#ffd98a',
    frame: '#1a2440', sill: '#212c4a', floor: '#2a3554',
    ink: '#0e1524', glow: '#ffb45e',
  },
  rain: {
    skyTop: '#8f9cb2', skyMid: '#a9b4c6', skyLow: '#c3ccda', skyHorizon: '#d5dce6',
    cloud: '#b6c0cf', cloudOp: 0.9,
    cityFar: '#94a1b6', cityNear: '#7e8ca2', litWindow: '#eef2f7',
    frame: '#6d7a90', sill: '#7b889e', floor: '#9aa6b9',
    ink: '#3d4a60', glow: '#c9d2de',
  },
} as const

// Вечерний офис: панорамное окно, город в огнях, самолёт; сотрудник с чашкой —
// обе руки на месте. Уютный тёплый свет из окон и лампы.
function OfficeScene({ variant }: { variant: OfficeVariant }) {
  const p = OFFICE_PALETTES[variant]
  const showPlane = variant !== 'rain' // в «отказе» самолёт не прилетел
  const grad = `office-sky-${variant}`
  const lamp = `office-lamp-${variant}`

  // окна города: тёплые огоньки (детерминированная россыпь)
  const lit: [number, number][] = []
  for (let bx = 0; bx < 12; bx++) {
    for (let k = 0; k < (variant === 'rain' ? 2 : 5); k++) {
      lit.push([70 + bx * 128 + ((bx * 37 + k * 53) % 70), 470 + ((bx * 61 + k * 97) % 150)])
    }
  }

  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Вечерний офис: сотрудник смотрит из окна на город">
      <defs>
        <linearGradient id={grad} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={p.skyTop} />
          <stop offset="0.5" stopColor={p.skyMid} />
          <stop offset="0.82" stopColor={p.skyLow} />
          <stop offset="1" stopColor={p.skyHorizon} />
        </linearGradient>
        <radialGradient id={lamp} cx="0.5" cy="0" r="1">
          <stop offset="0" stopColor={p.glow} stopOpacity="0.35" />
          <stop offset="1" stopColor={p.glow} stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* вечернее небо */}
      <rect x="0" y="0" width="1600" height="640" fill={`url(#${grad})`} />

      {/* закатное солнце (вечер) / луна (ночь) */}
      {variant === 'evening' && (
        <g>
          <circle cx="1150" cy="520" r="58" fill="#ffd27a" opacity="0.9" />
          <circle cx="1150" cy="520" r="86" fill="#ffc07e" opacity="0.25" />
        </g>
      )}
      {variant === 'night' && (
        <g>
          <circle cx="1180" cy="150" r="34" fill="#f2ecdc" />
          <circle cx="1168" cy="140" r="30" fill={p.skyTop} />
          {[...Array(18)].map((_, i) => (
            <circle key={i} cx={(i * 173 + 90) % 1560} cy={(i * 97 + 40) % 300} r={i % 3 === 0 ? 2.2 : 1.4}
              fill="#ffffff" opacity={0.7 - (i % 4) * 0.12} />
          ))}
        </g>
      )}

      {/* облака */}
      <g fill={p.cloud} opacity={p.cloudOp}>
        <ellipse cx="380" cy="150" rx="70" ry="16" />
        <ellipse cx="432" cy="136" rx="42" ry="12" />
        <ellipse cx="880" cy="230" rx="82" ry="18" />
        <ellipse cx="936" cy="214" rx="48" ry="13" />
        <ellipse cx="1400" cy="300" rx="60" ry="15" />
      </g>

      {/* самолёт с тёплым следом — перенесён выше-правее, чтобы форма его не закрывала */}
      {showPlane && (
        <g>
          <path d="M 1214 236 L 1332 200" stroke="#ffe1b0" strokeWidth="6" strokeDasharray="16 12"
            strokeLinecap="round" opacity="0.85" />
          <g transform="translate(1364,190) rotate(-9)">
            <ellipse cx="0" cy="0" rx="52" ry="12" fill="#ffffff" />
            <path d="M -6 -4 L -30 -32 L -14 -32 L 10 -5 Z" fill="#f2f5fb" />
            <path d="M -6 4 L -26 28 L -10 28 L 12 5 Z" fill="#f2f5fb" />
            <path d="M -48 -2 L -62 -18 L -50 -18 L -38 -3 Z" fill="#e03a4e" />
            <circle cx="26" cy="-2.5" r="3.2" fill="#8aa9dd" />
            <circle cx="12" cy="-2.5" r="3.2" fill="#8aa9dd" />
            <circle cx="-2" cy="-2.5" r="3.2" fill="#8aa9dd" />
            {/* красный проблесковый огонёк на носу — плавно мигает (см. .nav-light в index.css),
                с лёгким свечением-тенью; гало и точка масштабируются вместе */}
            <g className="nav-light">
              <circle cx="55" cy="-1" r="8" fill="#ff5a5a" opacity="0.32" />
              <circle cx="55" cy="-1" r="4.5" fill="#ff2e2e" />
            </g>
          </g>
        </g>
      )}

      {/* дальний план города */}
      <g fill={p.cityFar}>
        <rect x="0" y="470" width="130" height="170" />
        <rect x="150" y="430" width="105" height="210" />
        <rect x="275" y="495" width="88" height="145" />
        <rect x="385" y="450" width="125" height="190" />
        <rect x="530" y="505" width="92" height="135" />
        <rect x="642" y="418" width="118" height="222" />
        <rect x="780" y="488" width="98" height="152" />
        <rect x="898" y="440" width="146" height="200" />
        <rect x="1064" y="498" width="98" height="142" />
        <rect x="1182" y="452" width="128" height="188" />
        <rect x="1330" y="482" width="108" height="158" />
        <rect x="1458" y="438" width="142" height="202" />
      </g>
      {/* ближний план города */}
      <g fill={p.cityNear}>
        <rect x="60" y="520" width="112" height="120" />
        <rect x="320" y="472" width="98" height="168" />
        <rect x="590" y="528" width="102" height="112" />
        <rect x="850" y="468" width="92" height="172" />
        <rect x="1140" y="518" width="112" height="122" />
        <rect x="1420" y="498" width="92" height="142" />
      </g>
      {/* тёплые огни в окнах города — уют вечернего города */}
      <g fill={p.litWindow}>
        {lit.map(([x, y], i) => (
          <rect key={i} x={x} y={y} width="7" height="9" rx="1" opacity={0.55 + (i % 3) * 0.15} />
        ))}
      </g>

      {/* дождь для «серого» варианта */}
      {variant === 'rain' && (
        <g stroke="#ffffff" strokeWidth="2.5" strokeLinecap="round" opacity="0.55">
          {[...Array(26)].map((_, i) => {
            const x = (i * 127 + 60) % 1560
            const y = 60 + ((i * 83) % 420)
            return <path key={i} d={`M ${x} ${y} L ${x - 10} ${y + 34}`} />
          })}
        </g>
      )}

      {/* тёплый свет лампы под потолком офиса */}
      <ellipse cx="1100" cy="640" rx="620" ry="200" fill={`url(#${lamp})`} />

      {/* подоконник и пол */}
      <rect x="0" y="640" width="1600" height="16" fill={p.sill} />
      <rect x="0" y="656" width="1600" height="244" fill={p.floor} />
      {/* отражение города на полу — лёгкое */}
      <rect x="0" y="656" width="1600" height="60" fill={p.skyHorizon} opacity="0.08" />

      {/* переплёты окна */}
      <rect x="392" y="0" width="12" height="656" fill={p.frame} />
      <rect x="796" y="0" width="12" height="656" fill={p.frame} />
      <rect x="1200" y="0" width="12" height="656" fill={p.frame} />

      {/* растение в красном горшке */}
      <g transform="translate(150,700)">
        <path d="M 20 60 Q 0 10 24 -26 Q 34 16 26 60 Z" fill="#5d7bb0" />
        <path d="M 34 60 Q 56 6 40 -34 Q 20 12 26 60 Z" fill="#7290c4" />
        <path d="M 28 60 Q 66 24 80 -2 Q 40 22 22 60 Z" fill="#5d7bb0" />
        <path d="M 0 60 L 62 60 L 52 128 L 10 128 Z" fill="#e03a4e" />
      </g>

      {/* сотрудник — силуэт со спины, обе руки на месте, в правой — кружка */}
      <g fill={p.ink}>
        <circle cx="1300" cy="470" r="30" />
        {/* корпус */}
        <path d="M 1258 514 Q 1300 490 1342 514 L 1352 660 L 1248 660 Z" />
        {/* левая рука — вдоль тела */}
        <path d="M 1256 526 Q 1234 570 1242 622 L 1260 620 Q 1252 572 1270 534 Z" />
        {/* ноги */}
        <rect x="1264" y="656" width="28" height="130" rx="12" />
        <rect x="1308" y="656" width="28" height="130" rx="12" />
      </g>
      {/* кружка — ПОД рукой, чтобы кисть перекрывала её (рука держит кружку) */}
      <rect x="1352" y="578" width="26" height="22" rx="5" fill="#e03a4e" />
      <path d="M 1380 583 q 12 6 0 13" stroke="#e03a4e" strokeWidth="4" fill="none" />
      {/* правая рука — согнута, кисть ложится ПОВЕРХ кружки */}
      <path d="M 1344 526 Q 1378 546 1374 594 L 1348 598 Q 1352 562 1330 544 Z" fill={p.ink} />
      {/* пар над кружкой — уют */}
      <path d="M 1360 570 q 4 -8 0 -14 q -4 -6 0 -12" stroke="#ffffff" strokeWidth="2.5"
        fill="none" opacity="0.6" strokeLinecap="round" />
      <path d="M 1370 572 q 3 -6 0 -11" stroke="#ffffff" strokeWidth="2" fill="none"
        opacity="0.45" strokeLinecap="round" />
    </svg>
  )
}

// Фон формы создания заявки: уютный вечерний офис
export function SceneOfficeWide() {
  return <OfficeScene variant="evening" />
}

// Фон ГЛАВНОЙ страницы (список заявок): рассвет над океаном,
// остров с футуристичными офисными небоскрёбами — новый день, новые поездки.
export function SceneDawnOcean() {
  const HORIZON = 560

  // ВАЖНО (правка 13.07): по центру экрана лежит белая таблица заявок,
  // поэтому ключевые элементы размещены по КРАЯМ, где фон виден:
  // остров с солнцем — справа, самолёт и маленький маяк — слева.
  // Башни острова: x, ширина, высота, форма верха ('flat'|'round'|'spire'|'crown')
  const towers: { x: number; w: number; h: number; top: string }[] = [
    { x: 1246, w: 44, h: 124, top: 'flat' },
    { x: 1298, w: 56, h: 192, top: 'round' },
    { x: 1362, w: 42, h: 152, top: 'flat' },
    { x: 1410, w: 66, h: 252, top: 'spire' },  // главная башня со шпилем
    { x: 1484, w: 50, h: 204, top: 'crown' },
    { x: 1542, w: 42, h: 148, top: 'flat' },
  ]

  // Тёплые окна башен (детерминированная россыпь)
  const windows: [number, number][] = []
  towers.forEach((t, ti) => {
    const cols = Math.max(2, Math.floor(t.w / 16))
    const rows = Math.max(3, Math.floor(t.h / 26))
    for (let c = 0; c < cols; c++) {
      for (let r = 0; r < rows; r++) {
        if ((ti * 7 + c * 13 + r * 5) % 3 === 0) {
          windows.push([t.x + 8 + c * 14, HORIZON - t.h + 14 + r * 24])
        }
      }
    }
  })

  // Мерцающая солнечная дорожка на воде (ярче, чем в первой версии)
  const glitter = [
    { y: 588, w: 150, o: 0.70 }, { y: 614, w: 200, o: 0.58 },
    { y: 644, w: 170, o: 0.52 }, { y: 680, w: 260, o: 0.44 },
    { y: 720, w: 220, o: 0.38 }, { y: 764, w: 330, o: 0.30 },
    { y: 812, w: 290, o: 0.24 }, { y: 858, w: 400, o: 0.18 },
  ]

  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Рассвет над океаном: остров с офисными небоскрёбами">
      <defs>
        <linearGradient id="dawn-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1a2550" />
          <stop offset="0.32" stopColor="#3a3f7d" />
          <stop offset="0.56" stopColor="#7d5290" />
          <stop offset="0.76" stopColor="#d96a75" />
          <stop offset="0.92" stopColor="#ffb35c" />
          <stop offset="1" stopColor="#ffd27a" />
        </linearGradient>
        <linearGradient id="dawn-sea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#8a4e63" />
          <stop offset="0.18" stopColor="#4d3a6e" />
          <stop offset="0.55" stopColor="#273258" />
          <stop offset="1" stopColor="#161f3e" />
        </linearGradient>
      </defs>

      {/* небо */}
      <rect x="0" y="0" width="1600" height={HORIZON} fill="url(#dawn-sky)" />

      {/* тающие звёзды в вышине */}
      {[...Array(20)].map((_, i) => (
        <circle key={`s${i}`} cx={(i * 173 + 60) % 1560} cy={(i * 61 + 20) % 210}
          r={i % 3 === 0 ? 1.8 : 1.1} fill="#ffffff" opacity={0.55 - (i % 4) * 0.12} />
      ))}

      {/* восходящее солнце — справа, рядом с островом (видимая зона экрана) */}
      <circle cx="1380" cy={HORIZON} r="170" fill="#ffc07e" opacity="0.16" />
      <circle cx="1380" cy={HORIZON} r="115" fill="#ffc07e" opacity="0.28" />
      <circle cx="1380" cy={HORIZON + 6} r="72" fill="#ffd27a" />
      <circle cx="1380" cy={HORIZON + 6} r="58" fill="#ffe3a1" />

      {/* облака, подсвеченные рассветом снизу */}
      <g>
        <g opacity="0.85">
          <ellipse cx="320" cy="200" rx="110" ry="20" fill="#4a3f78" />
          <ellipse cx="380" cy="184" rx="66" ry="14" fill="#4a3f78" />
          <path d="M 214 214 q 110 16 216 0" stroke="#ff9d7a" strokeWidth="4" fill="none" opacity="0.5" strokeLinecap="round" />
        </g>
        <g opacity="0.8">
          <ellipse cx="1230" cy="150" rx="130" ry="22" fill="#4a3f78" />
          <ellipse cx="1300" cy="132" rx="70" ry="14" fill="#544a85" />
          <path d="M 1104 168 q 130 18 254 0" stroke="#ff9d7a" strokeWidth="4" fill="none" opacity="0.5" strokeLinecap="round" />
        </g>
        <g opacity="0.75">
          <ellipse cx="560" cy="330" rx="90" ry="14" fill="#6b4a80" />
          <path d="M 474 342 q 90 12 176 0" stroke="#ffb98a" strokeWidth="3" fill="none" opacity="0.55" strokeLinecap="round" />
        </g>
        <g opacity="0.75">
          <ellipse cx="1090" cy="392" rx="100" ry="13" fill="#8a4e78" />
          <path d="M 994 403 q 100 11 194 0" stroke="#ffb98a" strokeWidth="3" fill="none" opacity="0.55" strokeLinecap="round" />
        </g>
      </g>

      {/* фирменный самолёт — крупный, в левой видимой зоне, летит к острову */}
      <path d="M 26 262 L 200 234" stroke="#ffe3b0" strokeWidth="7" strokeDasharray="18 13"
        strokeLinecap="round" opacity="0.9" />
      <g transform="translate(268,222) rotate(-8)">
        <ellipse cx="0" cy="0" rx="56" ry="13" fill="#ffffff" />
        <path d="M -7 -4 L -32 -34 L -15 -34 L 11 -5 Z" fill="#f2f5fb" />
        <path d="M -7 4 L -28 30 L -11 30 L 13 5 Z" fill="#f2f5fb" />
        <path d="M -52 -2 L -66 -20 L -54 -20 L -41 -3 Z" fill="#e03a4e" />
        <circle cx="30" cy="-3" r="3.6" fill="#8aa9dd" />
        <circle cx="15" cy="-3" r="3.6" fill="#8aa9dd" />
        <circle cx="0" cy="-3" r="3.6" fill="#8aa9dd" />
        <circle cx="-15" cy="-3" r="3.6" fill="#8aa9dd" />
      </g>

      {/* маленький остров-маяк слева — балансирует композицию */}
      <path d={`M 96 ${HORIZON} Q 170 ${HORIZON - 24} 300 ${HORIZON} Z`} fill="#141c38" />
      <rect x="180" y={HORIZON - 62} width="14" height="52" fill="#1d2850" rx="2" />
      <rect x="180" y={HORIZON - 44} width="14" height="7" fill="#ffb35c" opacity="0.8" />
      <circle cx="187" cy={HORIZON - 68} r="5" fill="#e03a4e" />

      {/* птицы — в видимых зонах по краям */}
      <g stroke="#2a2648" strokeWidth="3" fill="none" strokeLinecap="round">
        <path d="M 320 420 q 10 -10 20 0 q 10 -10 20 0" />
        <path d="M 240 470 q 8 -8 16 0 q 8 -8 16 0" />
        <path d="M 1160 430 q 8 -8 16 0 q 8 -8 16 0" />
      </g>

      {/* ОКЕАН */}
      <rect x="0" y={HORIZON} width="1600" height={900 - HORIZON} fill="url(#dawn-sea)" />

      {/* солнечная дорожка на воде — под солнцем справа */}
      {glitter.map((g, i) => (
        <rect key={`g${i}`} x={1380 - g.w / 2} y={g.y} width={g.w} height="8" rx="4"
          fill="#ffc07e" opacity={g.o} />
      ))}

      {/* линии волн — заметнее, по всей ширине */}
      {[...Array(9)].map((_, i) => (
        <path key={`w${i}`}
          d={`M ${(i * 210 + 30) % 1400} ${606 + i * 34} q 60 ${i % 2 ? 9 : -9} 140 0`}
          stroke="#a9b8e8" strokeWidth="3" fill="none" opacity="0.35" strokeLinecap="round" />
      ))}

      {/* отражение острова в воде (перевёрнутое, тёплое — теперь хорошо видно) */}
      <g transform={`translate(0,${HORIZON * 2}) scale(1,-1)`} opacity="0.3">
        {towers.map((t, i) => (
          <rect key={`r${i}`} x={t.x} y={HORIZON - t.h} width={t.w} height={t.h} fill="#ffc07e" />
        ))}
      </g>
      {/* отражение маяка слева */}
      <rect x="180" y={HORIZON} width="14" height="52" fill="#ffc07e" opacity="0.25" rx="2" />

      {/* остров: береговая линия (справа, уходит к краю) */}
      <path d={`M 1196 ${HORIZON} Q 1262 ${HORIZON - 26} 1400 ${HORIZON - 20} Q 1530 ${HORIZON - 26} 1600 ${HORIZON - 12} L 1600 ${HORIZON} Z`}
        fill="#141c38" />

      {/* башни */}
      {towers.map((t, i) => {
        const y = HORIZON - t.h
        return (
          <g key={`t${i}`}>
            <rect x={t.x} y={y} width={t.w} height={t.h} fill={i % 2 ? '#232f5c' : '#1d2850'} rx="3" />
            {/* золотая грань со стороны солнца */}
            <rect x={t.x} y={y} width="4" height={t.h} fill="#ffb35c" opacity="0.55" rx="2" />
            {t.top === 'round' && (
              <path d={`M ${t.x} ${y} q ${t.w / 2} -26 ${t.w} 0 Z`} fill={i % 2 ? '#232f5c' : '#1d2850'} />
            )}
            {t.top === 'spire' && (
              <g>
                <path d={`M ${t.x + t.w / 2 - 9} ${y} L ${t.x + t.w / 2} ${y - 66} L ${t.x + t.w / 2 + 9} ${y} Z`}
                  fill="#1d2850" />
                <line x1={t.x + t.w / 2} y1={y - 66} x2={t.x + t.w / 2} y2={y - 92}
                  stroke="#3c4a7d" strokeWidth="3" />
                <circle cx={t.x + t.w / 2} cy={y - 96} r="4.5" fill="#e03a4e" />
              </g>
            )}
            {t.top === 'crown' && (
              <g fill="#232f5c">
                <rect x={t.x + 4} y={y - 16} width={t.w - 8} height="16" rx="2" />
                <rect x={t.x + 12} y={y - 30} width={t.w - 24} height="14" rx="2" />
                <circle cx={t.x + t.w / 2} cy={y - 36} r="3.6" fill="#e03a4e" />
              </g>
            )}
          </g>
        )
      })}

      {/* тёплые окна башен */}
      <g fill="#ffd98a">
        {windows.map(([x, y], i) => (
          <rect key={`win${i}`} x={x} y={y} width="6" height="9" rx="1"
            opacity={0.5 + (i % 3) * 0.17} />
        ))}
      </g>

      {/* лёгкая дымка у береговой линии острова */}
      <rect x="1180" y={HORIZON - 6} width="420" height="10" fill="#ffb35c" opacity="0.18" rx="5" />

      {/* затемнение нижнего края — глубина */}
      <rect x="0" y="820" width="1600" height="80" fill="#101830" opacity="0.5" />
    </svg>
  )
}

// Полёт над облаками на закате (этап «Завершено»)
function SceneAboveClouds() {
  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Полёт над облаками на закате">
      <defs>
        <linearGradient id="fly-sky" x1="0" y1="0" x2="0" y2="1">
          {/* больше тёмно-синего неба: закатная полоса — только у самого низа */}
          <stop offset="0" stopColor="#16224a" />
          <stop offset="0.45" stopColor="#1d2b5c" />
          <stop offset="0.68" stopColor="#6b4b8f" />
          <stop offset="0.86" stopColor="#e0644a" />
          <stop offset="1" stopColor="#ffb04c" />
        </linearGradient>
      </defs>
      <rect width="1600" height="900" fill="url(#fly-sky)" />
      {[...Array(22)].map((_, i) => (
        <circle key={i} cx={(i * 199 + 120) % 1560} cy={(i * 83 + 30) % 380} r={i % 3 === 0 ? 2.4 : 1.5}
          fill="#ffffff" opacity={0.8 - (i % 4) * 0.15} />
      ))}
      {/* солнце — выше над облаками */}
      <circle cx="1130" cy="430" r="82" fill="#ffd27a" />
      <circle cx="1130" cy="430" r="118" fill="#ffc07e" opacity="0.28" />
      {/* море облаков — ниже, чтобы неба было больше */}
      <g fill="#8f5a7d">
        <ellipse cx="140" cy="700" rx="240" ry="52" />
        <ellipse cx="480" cy="728" rx="300" ry="62" />
        <ellipse cx="880" cy="704" rx="280" ry="56" />
        <ellipse cx="1280" cy="732" rx="300" ry="64" />
        <ellipse cx="1560" cy="700" rx="220" ry="50" />
      </g>
      <g fill="#6e4a6e">
        <ellipse cx="0" cy="800" rx="320" ry="80" />
        <ellipse cx="430" cy="840" rx="360" ry="92" />
        <ellipse cx="900" cy="816" rx="340" ry="84" />
        <ellipse cx="1380" cy="850" rx="380" ry="96" />
      </g>
      <g fill="#593b5e">
        <ellipse cx="200" cy="920" rx="420" ry="100" />
        <ellipse cx="820" cy="940" rx="460" ry="110" />
        <ellipse cx="1460" cy="924" rx="420" ry="100" />
      </g>
      {/* крыло самолёта — выше, мы летим в тёмно-синем небе */}
      <path d="M 1600 470 L 1080 550 L 1600 670 Z" fill="#1b2743" />
      <path d="M 1600 498 L 1200 556 L 1600 610 Z" fill="#26334f" />
      <circle cx="1180" cy="552" r="5" fill="#ff5a5a" />
    </svg>
  )
}

// Элитный джет на закате над морем мегаполисов (этап «Обработка HR-отделом»).
// Богатая, «дорогая» сцена: тёплый закат, плотные небоскрёбы тремя слоями,
// частный самолёт с золотыми акцентами и мигающим огоньком на носу.
function SceneLuxuryJet() {
  const HORIZON = 650

  type Tower = { x: number; w: number; h: number }
  const buildLayer = (seed: number, count: number, baseW: number, maxH: number,
                      gap: number, minH: number): Tower[] => {
    const arr: Tower[] = []
    let x = -30
    for (let i = 0; i < count; i++) {
      const w = baseW + ((i * 31 + seed * 17) % 4) * 7
      const h = minH + ((i * 53 + seed * 29) % maxH)
      arr.push({ x, w, h })
      x += w + gap + ((i * 13 + seed) % 4) * 5
    }
    return arr
  }
  const far = buildLayer(1, 48, 16, 150, 5, 44)
  const mid = buildLayer(2, 34, 26, 220, 8, 78)
  const near = buildLayer(3, 24, 40, 300, 13, 120)

  // тёплые окна (золото) для среднего и ближнего слоёв
  const windowsFor = (towers: Tower[], seed: number, dense: number): [number, number, number][] => {
    const out: [number, number, number][] = []
    towers.forEach((t, ti) => {
      const cols = Math.max(1, Math.floor(t.w / 14))
      const rows = Math.max(2, Math.floor(t.h / 22))
      for (let c = 0; c < cols; c++) for (let r = 0; r < rows; r++) {
        if ((ti * 7 + c * 13 + r * 5 + seed) % dense === 0) {
          out.push([t.x + 6 + c * 13, HORIZON - t.h + 12 + r * 20, 0.5 + ((ti + c + r) % 3) * 0.16])
        }
      }
    })
    return out
  }
  const midWin = windowsFor(mid, 4, 3)
  const nearWin = windowsFor(near, 5, 2)

  return (
    <svg viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Элитный самолёт на закате над мегаполисами">
      <defs>
        <linearGradient id="lux-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0f1740" />
          <stop offset="0.34" stopColor="#2a2a63" />
          <stop offset="0.56" stopColor="#6b3f7d" />
          <stop offset="0.74" stopColor="#c25f5f" />
          <stop offset="0.88" stopColor="#f0894a" />
          <stop offset="1" stopColor="#ffc673" />
        </linearGradient>
        <radialGradient id="lux-sun" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#fff0c4" />
          <stop offset="0.5" stopColor="#ffd27a" />
          <stop offset="1" stopColor="#ffb35c" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="lux-ground" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#c76a3c" />
          <stop offset="0.4" stopColor="#7c4340" />
          <stop offset="1" stopColor="#1a1330" />
        </linearGradient>
        {/* световые ленты трафика (длинная выдержка) */}
        <linearGradient id="lux-trail-gold" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#ffe6a6" stopOpacity="0" />
          <stop offset="0.5" stopColor="#ffe6a6" stopOpacity="0.95" />
          <stop offset="1" stopColor="#ffe6a6" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="lux-trail-red" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#ff6b6b" stopOpacity="0" />
          <stop offset="0.5" stopColor="#ff6b6b" stopOpacity="0.92" />
          <stop offset="1" stopColor="#ff6b6b" stopOpacity="0" />
        </linearGradient>
        {/* маглев: корпус, неоновый след, левитационное свечение */}
        <linearGradient id="lux-maglev" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f4f8ff" />
          <stop offset="0.5" stopColor="#dae3f2" />
          <stop offset="1" stopColor="#9fb0cc" />
        </linearGradient>
        <linearGradient id="lux-maglev-trail" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#7ff0ff" stopOpacity="0" />
          <stop offset="1" stopColor="#7ff0ff" stopOpacity="0.85" />
        </linearGradient>
        <radialGradient id="lux-neon-glow" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#38e1ff" stopOpacity="0.6" />
          <stop offset="1" stopColor="#38e1ff" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* небо */}
      <rect width="1600" height="900" fill="url(#lux-sky)" />

      {/* редкие звёзды в тёмной вышине */}
      {[...Array(16)].map((_, i) => (
        <circle key={`st${i}`} cx={(i * 173 + 60) % 1560} cy={(i * 61 + 20) % 200}
          r={i % 3 === 0 ? 1.8 : 1.1} fill="#fff" opacity={0.5 - (i % 4) * 0.11} />
      ))}

      {/* закатное солнце — низко над городом, тёплое сияние */}
      <circle cx="1060" cy="602" r="260" fill="url(#lux-sun)" opacity="0.55" />
      <circle cx="1060" cy="596" r="96" fill="#ffd884" />
      <circle cx="1060" cy="596" r="72" fill="#ffe9b0" />

      {/* тёплые перистые облака на закате */}
      <g opacity="0.5">
        <path d="M 120 250 q 160 -22 320 0" stroke="#ffb98a" strokeWidth="5" fill="none" strokeLinecap="round" />
        <path d="M 200 286 q 130 -16 250 0" stroke="#ff9d7a" strokeWidth="4" fill="none" strokeLinecap="round" opacity="0.8" />
        <path d="M 1180 210 q 150 -20 300 0" stroke="#ffb98a" strokeWidth="5" fill="none" strokeLinecap="round" />
        <path d="M 1280 246 q 110 -14 220 0" stroke="#ff9d7a" strokeWidth="4" fill="none" strokeLinecap="round" opacity="0.8" />
      </g>

      {/* дальний слой мегаполиса — мягкая дымка */}
      <g fill="#5b4a7e" opacity="0.72">
        {far.map((t, i) => <rect key={`f${i}`} x={t.x} y={HORIZON - t.h} width={t.w} height={t.h} rx="2" />)}
      </g>
      {/* тёплая дымка между слоями */}
      <rect x="0" y={HORIZON - 150} width="1600" height="150" fill="#ff9d5e" opacity="0.10" />

      {/* средний слой */}
      <g fill="#372f60">
        {mid.map((t, i) => (
          <g key={`m${i}`}>
            <rect x={t.x} y={HORIZON - t.h} width={t.w} height={t.h} rx="2" />
            {/* золотая грань со стороны солнца */}
            <rect x={t.x + t.w - 3} y={HORIZON - t.h} width="3" height={t.h} fill="#ffb35c" opacity="0.4" />
          </g>
        ))}
      </g>
      <g fill="#ffd98a">
        {midWin.map(([x, y, o], i) => <rect key={`mw${i}`} x={x} y={y} width="5" height="7" rx="1" opacity={o * 0.8} />)}
      </g>

      {/* ближний слой — крупные тёмные небоскрёбы с золотыми окнами */}
      <g fill="#1c1636">
        {near.map((t, i) => (
          <g key={`n${i}`}>
            <rect x={t.x} y={HORIZON - t.h} width={t.w} height={t.h} rx="2" />
            <rect x={t.x + t.w - 4} y={HORIZON - t.h} width="4" height={t.h} fill="#ff8a4c" opacity="0.5" />
            {/* редкие шпили с красным маячком */}
            {i % 5 === 2 && (
              <g>
                <rect x={t.x + t.w / 2 - 2} y={HORIZON - t.h - 26} width="4" height="26" fill="#2a2350" />
                <circle cx={t.x + t.w / 2} cy={HORIZON - t.h - 30} r="3.5" fill="#e03a4e" />
              </g>
            )}
          </g>
        ))}
      </g>
      <g fill="#ffd98a">
        {nearWin.map(([x, y, o], i) => <rect key={`nw${i}`} x={x} y={y} width="6" height="9" rx="1" opacity={0.5 + o * 0.4} />)}
      </g>

      {/* неоновые вывески на небоскрёбах — футуристичный акцент (тёплый закат + холодный неон) */}
      <g>
        {[
          { x: 338, y: 556, h: 62, c: '#38e1ff' },
          { x: 744, y: 574, h: 52, c: '#ff5ea8' },
          { x: 1066, y: 562, h: 60, c: '#38e1ff' },
          { x: 1332, y: 580, h: 46, c: '#ffd24a' },
        ].map((n, i) => (
          <g key={`neon${i}`}>
            <rect x={n.x - 4} y={n.y - 4} width="14" height={n.h + 8} rx="6" fill={n.c} opacity="0.18" />
            <rect x={n.x} y={n.y} width="6" height={n.h} rx="3" fill={n.c} opacity="0.9" />
          </g>
        ))}
      </g>

      {/* строительные башенные краны над городом */}
      <g stroke="#14102a" strokeWidth="4" fill="none" strokeLinecap="round">
        <line x1="372" y1="404" x2="372" y2={HORIZON} />
        <line x1="284" y1="420" x2="512" y2="420" />
        <line x1="372" y1="404" x2="288" y2="420" />
        <line x1="372" y1="404" x2="500" y2="420" />
        <line x1="1236" y1="376" x2="1236" y2={HORIZON} />
        <line x1="1152" y1="392" x2="1370" y2="392" />
        <line x1="1236" y1="376" x2="1156" y2="392" />
        <line x1="1236" y1="376" x2="1356" y2="392" />
      </g>
      <g fill="#14102a">
        <rect x="280" y="414" width="16" height="12" />
        <rect x="1148" y="386" width="16" height="12" />
        <rect x="470" y="480" width="12" height="8" />
        <rect x="1330" y="452" width="12" height="8" />
      </g>
      <g stroke="#14102a" strokeWidth="2">
        <line x1="476" y1="420" x2="476" y2="480" />
        <line x1="1336" y1="392" x2="1336" y2="452" />
      </g>
      <g fill="#e03a4e">
        <circle cx="372" cy="400" r="3.5" />
        <circle cx="1236" cy="372" r="3.5" />
      </g>

      {/* ===== ИНФРАСТРУКТУРА (передний план, тёплый оранжевый) ===== */}
      {/* тёплое основание вместо голого неба */}
      <rect x="0" y={HORIZON} width="1600" height={900 - HORIZON} fill="url(#lux-ground)" />
      {/* лучистая подсветка у основания города */}
      <rect x="0" y={HORIZON - 8} width="1600" height="18" fill="#ff9a4c" opacity="0.30" />

      {/* река с отражением заката */}
      <rect x="0" y="660" width="1600" height="52" fill="#231d46" />
      <rect x="0" y="658" width="1600" height="4" fill="#ff9a4c" opacity="0.35" />
      <g fill="#ffcf7a">
        {[...Array(6)].map((_, i) => {
          const w = 132 - i * 16
          return <rect key={`rfl${i}`} x={1060 - w / 2} y={664 + i * 7} width={w} height="4" rx="2" opacity={0.55 - i * 0.07} />
        })}
      </g>
      <g stroke="#5b4e86" strokeWidth="2" fill="none" opacity="0.4" strokeLinecap="round">
        <path d="M 120 692 q 44 6 96 0" />
        <path d="M 420 700 q 40 6 90 0" />
        <path d="M 1300 694 q 44 6 96 0" />
      </g>

      {/* подвесной мост через реку */}
      <g>
        <rect x="300" y="668" width="520" height="7" fill="#1a1533" />
        <rect x="300" y="675" width="520" height="2" fill="#38e1ff" opacity="0.4" />
        <rect x="300" y="666" width="520" height="2" fill="#ffb46a" opacity="0.5" />
        <rect x="418" y="612" width="9" height="63" fill="#14102a" />
        <rect x="694" y="612" width="9" height="63" fill="#14102a" />
        <path d="M 300 668 L 422 612 Q 560 664 698 612 L 820 668"
          stroke="#2a2350" strokeWidth="3" fill="none" />
        <g stroke="#2a2350" strokeWidth="1.5">
          {[...Array(12)].map((_, i) => {
            const x = 322 + i * 44
            return <line key={`susp${i}`} x1={x} y1={642} x2={x} y2={668} />
          })}
        </g>
        <g fill="#ffe6a6">
          {[...Array(11)].map((_, i) => <circle key={`bl${i}`} cx={320 + i * 48} cy={664} r="2.6" opacity="0.9" />)}
        </g>
        <circle cx="422" cy="609" r="3" fill="#e03a4e" />
        <circle cx="698" cy="609" r="3" fill="#e03a4e" />
      </g>

      {/* парк у набережной (слева) */}
      <g>
        <ellipse cx="170" cy="822" rx="150" ry="20" fill="#1c352f" />
        {[...Array(7)].map((_, i) => {
          const x = 96 + i * 26
          const r = 13 + (i % 3) * 4
          return (
            <g key={`tree${i}`}>
              <circle cx={x} cy={818 - r} r={r} fill="#24473d" />
              <circle cx={x - r * 0.4} cy={818 - r * 1.15} r={r * 0.6} fill="#356a56" opacity="0.9" />
            </g>
          )
        })}
      </g>

      {/* надземная магистраль (эстакада) с опорами и потоком машин */}
      <g>
        {[...Array(11)].map((_, i) => (
          <rect key={`pil${i}`} x={54 + i * 150} y="742" width="18" height="86" fill="#170f2c" />
        ))}
        <rect x="0" y="726" width="1600" height="18" fill="#20183a" />
        <rect x="0" y="722" width="1600" height="5" fill="#ff8a4c" opacity="0.55" />
        {/* световые ленты трафика (длинная выдержка) — золото «туда», красный «обратно» */}
        <g>
          {/* мягкое свечение под лентами */}
          <rect x="40" y="715" width="1540" height="8" rx="4" fill="url(#lux-trail-gold)" opacity="0.35" />
          <rect x="40" y="728" width="1540" height="8" rx="4" fill="url(#lux-trail-red)" opacity="0.35" />
          {/* яркие ленты */}
          <rect x="70" y="717" width="520" height="3" rx="1.5" fill="url(#lux-trail-gold)" />
          <rect x="650" y="717" width="640" height="3" rx="1.5" fill="url(#lux-trail-gold)" />
          <rect x="1300" y="717" width="300" height="3" rx="1.5" fill="url(#lux-trail-gold)" />
          <rect x="120" y="731" width="440" height="3" rx="1.5" fill="url(#lux-trail-red)" />
          <rect x="620" y="731" width="560" height="3" rx="1.5" fill="url(#lux-trail-red)" />
          <rect x="1240" y="731" width="360" height="3" rx="1.5" fill="url(#lux-trail-red)" />
        </g>
      </g>

      {/* маглев-капсула на неоновой эстакаде (справа) — футуристично */}
      <g>
        {/* балка с неоновой нижней гранью */}
        <rect x="1080" y="768" width="520" height="9" rx="4" fill="#191333" />
        <rect x="1080" y="776" width="520" height="2.5" rx="1" fill="#38e1ff" opacity="0.5" />
        {/* тонкие V-образные опоры */}
        {[...Array(4)].map((_, i) => {
          const x = 1150 + i * 128
          return (
            <g key={`mvpil${i}`} stroke="#140f2c" strokeWidth="6" strokeLinecap="round">
              <line x1={x} y1="778" x2={x - 15} y2="834" />
              <line x1={x} y1="778" x2={x + 15} y2="834" />
            </g>
          )
        })}
        {/* левитационное свечение под капсулой */}
        <ellipse cx="1420" cy="772" rx="160" ry="15" fill="url(#lux-neon-glow)" />
        {/* световой след (движение вправо) */}
        <rect x="1170" y="752" width="210" height="14" rx="7" fill="url(#lux-maglev-trail)" opacity="0.75" />
        {/* капсула — обтекаемый острый нос справа */}
        <path d="M 1300 747 L 1472 747 Q 1516 747 1546 761 Q 1516 775 1472 775 L 1300 775 Q 1284 761 1300 747 Z"
          fill="url(#lux-maglev)" />
        {/* сплошная неоновая полоса окон */}
        <rect x="1314" y="753" width="196" height="7" rx="3.5" fill="#7ff0ff" opacity="0.92" />
        <rect x="1314" y="754" width="196" height="3" rx="1.5" fill="#eaffff" opacity="0.5" />
        {/* нижняя неоновая грань корпуса */}
        <rect x="1300" y="771" width="230" height="2.5" rx="1" fill="#38e1ff" opacity="0.85" />
        {/* фара и луч на носу */}
        <circle cx="1542" cy="761" r="4" fill="#eaffff" />
        <path d="M 1546 758 L 1590 761 L 1546 764 Z" fill="#eaffff" opacity="0.4" />
      </g>

      {/* нижняя улица: разметка, фонари, фары машин */}
      <g>
        <rect x="0" y="852" width="1600" height="48" fill="#160f28" />
        <rect x="0" y="848" width="1600" height="5" fill="#ff8a4c" opacity="0.35" />
        {/* пунктир разметки */}
        <g fill="#ffcf7a" opacity="0.55">
          {[...Array(29)].map((_, i) => <rect key={`ln${i}`} x={i * 58} y="874" width="30" height="4" rx="2" />)}
        </g>
        {/* фонари с тёплым свечением */}
        {[...Array(9)].map((_, i) => {
          const x = 90 + i * 180
          return (
            <g key={`lamp${i}`}>
              <rect x={x - 2} y="812" width="4" height="42" fill="#2a2350" />
              <circle cx={x} cy="810" r="17" fill="#ffcf7a" opacity="0.26" />
              <circle cx={x} cy="810" r="5" fill="#ffe6a6" />
            </g>
          )
        })}
        {/* фары машин */}
        <g fill="#fff0c4">
          {[...Array(14)].map((_, i) => <circle key={`car${i}`} cx={(i * 117 + 40) % 1584} cy="864" r="3.5" opacity="0.9" />)}
        </g>
      </g>

      {/* ================= ЭЛИТНЫЙ ДЖЕТ ================= */}
      {/* слева, носом чуть «задевает» форму по центру; след короткий за хвостом */}
      <path d="M 20 344 L 150 320" stroke="#ffdca0" strokeWidth="6" strokeDasharray="20 14"
        strokeLinecap="round" opacity="0.55" />
      <g transform="translate(206,290) rotate(-4)">
        {/* мягкое золотое свечение — «богато» */}
        <ellipse cx="0" cy="2" rx="210" ry="54" fill="#ffcf7a" opacity="0.13" />
        {/* фюзеляж — сливочно-белый, вытянутый, с острым носом */}
        <path d="M -170 0 Q -170 -15 -122 -17 L 120 -16 Q 176 -13 198 0 Q 176 13 120 16 L -122 17 Q -170 15 -170 0 Z"
          fill="#f7f3ea" />
        {/* золотая полоса вдоль борта */}
        <path d="M -156 4 L 182 1 L 182 6 L -156 9 Z" fill="#e8b84b" opacity="0.92" />
        {/* иллюминаторы — тёплое золото */}
        <g fill="#ffe3a1">
          {[...Array(13)].map((_, i) => <circle key={`w${i}`} cx={-118 + i * 18} cy={-4} r="2.6" />)}
        </g>
        {/* кабина — затемнённое лобовое стекло у носа */}
        <path d="M 150 -8 Q 178 -8 190 -1 L 168 2 Q 154 -2 146 -4 Z" fill="#2a3350" opacity="0.85" />
        {/* золотой блик на носу */}
        <path d="M 176 -6 Q 192 -3 196 0 Q 190 -1 176 -2 Z" fill="#ffe6a6" />
        {/* крыло — стреловидное, назад-вниз */}
        <path d="M -6 11 L -138 78 L -70 80 L 46 17 Z" fill="#d7dfec" />
        <path d="M -6 11 L -110 62 L -72 80 Z" fill="#b9c4da" opacity="0.7" />
        {/* Т-образный хвост */}
        <path d="M -128 -6 L -176 -74 L -154 -74 L -110 -8 Z" fill="#eef2f9" />
        <path d="M -184 -72 L -150 -82 L -126 -72 L -160 -66 Z" fill="#dfe6f2" />
        <path d="M -176 -74 L -170 -82 L -160 -74 Z" fill="#e03a4e" />
        {/* задние двигатели на фюзеляже */}
        <ellipse cx="-120" cy="9" rx="24" ry="11" fill="#c7d2e6" />
        <ellipse cx="-120" cy="9" rx="9" ry="7" fill="#3a4666" />
        {/* красный проблесковый огонёк на носу — плавно мигает, со свечением */}
        <g className="nav-light">
          <circle cx="200" cy="0" r="8" fill="#ff5a5a" opacity="0.32" />
          <circle cx="200" cy="0" r="4.5" fill="#ff2e2e" />
        </g>
      </g>
    </svg>
  )
}

// Фон карточки заявки по этапу: путь «уютного улёта из офиса»
export function StageBackground({ stage }: { stage: string }) {
  switch (stage) {
    case 'admin_review':
    case 'dept_head_review':
      return <OfficeScene variant="evening" />   // вечер: заявка создана, мечта близко
    case 'director_review':
      return <OfficeScene variant="night" />     // ночь: решение за директором
    case 'office_manager':
    case 'hr_processing':
      return <SceneLuxuryJet />                  // элитный джет над мегаполисами на закате
    case 'sbis_signing':
    case 'closed':
      return <SceneAboveClouds />                // в полёте: закат над облаками (завершено / на подписании)
    case 'rejected':
      return <OfficeScene variant="rain" />      // дождь за окном: не в этот раз
    default:
      return <OfficeScene variant="evening" />
  }
}

// ==================================================================
// БАННЕРЫ-полосы в карточке заявки (под заголовком) — НЕ МЕНЯЮТСЯ.
// ==================================================================

function BannerAdmin() {
  return (
    <svg viewBox="0 0 800 180" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Проверка документов">
      <rect width="800" height="180" fill="#f7fafe" />
      <rect x="40" y="24" width="150" height="104" rx="10" fill="#cfe0fa" stroke="#d5dfef" strokeWidth="6" />
      <ellipse cx="88" cy="52" rx="20" ry="7" fill="#fff" />
      <g transform="translate(140,84) rotate(-12)">
        <ellipse cx="0" cy="0" rx="17" ry="4.5" fill="#fff" stroke="#9db9e8" />
        <path d="M -16 0 L -22 -6 L -18 -6 L -13 -1 Z" fill="#e03a4e" />
      </g>
      <rect x="0" y="128" width="800" height="52" fill="#e7eefa" />
      <g transform="translate(300,38)">
        <rect x="0" y="0" width="92" height="112" rx="6" fill="#fff" stroke="#d5dfef" strokeWidth="2" />
        <rect x="14" y="18" width="64" height="6" rx="3" fill="#9db9e8" />
        <rect x="14" y="34" width="64" height="6" rx="3" fill="#c9d8f2" />
        <rect x="14" y="50" width="46" height="6" rx="3" fill="#c9d8f2" />
        <circle cx="66" cy="86" r="17" fill="none" stroke="#e03a4e" strokeWidth="3" />
        <path d="M 58 86 L 64 92 L 75 79" stroke="#e03a4e" strokeWidth="3.5" fill="none" strokeLinecap="round" />
      </g>
      <g transform="translate(414,52) rotate(4)">
        <rect x="0" y="0" width="88" height="104" rx="6" fill="#fff" stroke="#d5dfef" strokeWidth="2" />
        <rect x="13" y="16" width="60" height="6" rx="3" fill="#9db9e8" />
        <rect x="13" y="32" width="60" height="6" rx="3" fill="#c9d8f2" />
        <rect x="13" y="48" width="42" height="6" rx="3" fill="#c9d8f2" />
      </g>
      <g transform="translate(568,66)">
        <circle cx="0" cy="0" r="26" fill="rgba(30,86,200,0.08)" stroke="#1e56c8" strokeWidth="5" />
        <rect x="17" y="20" width="34" height="9" rx="4.5" transform="rotate(42 17 20)" fill="#1e56c8" />
      </g>
      <text x="655" y="96" fontSize="13" fill="#5b6b7f">Проверка</text>
      <text x="655" y="114" fontSize="13" fill="#5b6b7f">заявки…</text>
    </svg>
  )
}

function BannerDirector() {
  return (
    <svg viewBox="0 0 800 180" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Подпись генерального директора">
      <rect width="800" height="180" fill="#f7fafe" />
      <rect x="0" y="132" width="800" height="48" fill="#e7eefa" />
      <g transform="translate(300,20)">
        <rect x="0" y="0" width="150" height="128" rx="8" fill="#fff" stroke="#d5dfef" strokeWidth="2" />
        <rect x="20" y="20" width="110" height="7" rx="3.5" fill="#9db9e8" />
        <rect x="20" y="38" width="110" height="7" rx="3.5" fill="#c9d8f2" />
        <rect x="20" y="56" width="78" height="7" rx="3.5" fill="#c9d8f2" />
        <path d="M 24 100 q 12 -18 20 0 q 8 16 18 -4 q 8 -14 16 2 q 6 12 16 0"
          stroke="#e03a4e" strokeWidth="3" fill="none" strokeLinecap="round" />
      </g>
      <g transform="translate(500,52) rotate(38)">
        <rect x="0" y="0" width="86" height="12" rx="6" fill="#1e56c8" />
        <path d="M 86 1 L 104 6 L 86 11 Z" fill="#123f9b" />
        <rect x="8" y="2" width="10" height="8" rx="3" fill="#e03a4e" />
      </g>
      <g transform="translate(610,84)">
        <circle cx="0" cy="0" r="30" fill="none" stroke="#e03a4e" strokeWidth="3" opacity="0.85" />
        <circle cx="0" cy="0" r="21" fill="none" stroke="#e03a4e" strokeWidth="1.5" opacity="0.85" />
        <path d="M -9 0 L -3 7 L 11 -8" stroke="#e03a4e" strokeWidth="3.5" fill="none" strokeLinecap="round" />
      </g>
      <text x="672" y="94" fontSize="13" fill="#5b6b7f">Решение</text>
      <text x="672" y="112" fontSize="13" fill="#5b6b7f">директора…</text>
    </svg>
  )
}

function BannerPacked() {
  return (
    <svg viewBox="0 0 800 180" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Билеты готовы, чемодан собран">
      <rect width="800" height="180" fill="#f7fafe" />
      <rect x="0" y="140" width="800" height="40" fill="#e7eefa" />
      <ellipse cx="360" cy="146" rx="120" ry="9" fill="#dbe4f3" />
      <g transform="translate(300,34)">
        <rect x="24" y="-12" width="70" height="14" rx="7" fill="none" stroke="#123f9b" strokeWidth="7" />
        <rect x="0" y="0" width="118" height="108" rx="12" fill="#1e56c8" />
        <rect x="0" y="40" width="118" height="18" fill="#e03a4e" />
        <rect x="10" y="0" width="8" height="108" fill="#123f9b" opacity="0.5" />
        <rect x="100" y="0" width="8" height="108" fill="#123f9b" opacity="0.5" />
        <g transform="translate(112,86) rotate(18)">
          <rect x="0" y="0" width="34" height="20" rx="4" fill="#fff" stroke="#d5dfef" />
          <rect x="5" y="6" width="24" height="3" rx="1.5" fill="#9db9e8" />
          <rect x="5" y="12" width="16" height="3" rx="1.5" fill="#c9d8f2" />
        </g>
      </g>
      <g transform="translate(470,52) rotate(-6)">
        <rect x="0" y="0" width="150" height="64" rx="8" fill="#fff" stroke="#d5dfef" strokeWidth="2" />
        <rect x="0" y="0" width="34" height="64" rx="8" fill="#e03a4e" />
        <path d="M 10 26 L 24 32 L 10 38 L 13 32 Z" fill="#fff" />
        <rect x="46" y="14" width="60" height="6" rx="3" fill="#9db9e8" />
        <rect x="46" y="28" width="44" height="5" rx="2.5" fill="#c9d8f2" />
        <g fill="#2b3a55">
          <rect x="118" y="12" width="3" height="40" /><rect x="124" y="12" width="2" height="40" />
          <rect x="129" y="12" width="4" height="40" /><rect x="136" y="12" width="2" height="40" />
        </g>
      </g>
      <g transform="translate(500,120) rotate(8)">
        <rect x="0" y="0" width="56" height="40" rx="6" fill="#123f9b" />
        <circle cx="28" cy="20" r="10" fill="none" stroke="#9db9e8" strokeWidth="2" />
      </g>
      <text x="655" y="96" fontSize="13" fill="#5b6b7f">Билеты готовы,</text>
      <text x="655" y="114" fontSize="13" fill="#5b6b7f">чемодан собран</text>
    </svg>
  )
}

function BannerSunset() {
  return (
    <svg viewBox="0 0 800 180" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Закат из иллюминатора самолёта">
      <defs>
        <linearGradient id="sunset" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2c3a6b" />
          <stop offset="0.45" stopColor="#7a4a8f" />
          <stop offset="0.75" stopColor="#e0644a" />
          <stop offset="1" stopColor="#ffb04c" />
        </linearGradient>
      </defs>
      <rect width="800" height="180" fill="#223050" />
      <rect x="0" y="0" width="800" height="8" fill="#2b3a5e" />
      <rect x="0" y="172" width="800" height="8" fill="#2b3a5e" />
      <g transform="translate(400,90)">
        <ellipse cx="0" cy="0" rx="150" ry="78" fill="#d9e2f2" />
        <ellipse cx="0" cy="0" rx="132" ry="64" fill="url(#sunset)" />
        <circle cx="34" cy="26" r="20" fill="#ffd27a" />
        <rect x="-132" y="30" width="264" height="34" fill="#c94f3f" opacity="0.55" />
        <ellipse cx="-52" cy="18" rx="42" ry="7" fill="#5a3a5e" opacity="0.8" />
        <ellipse cx="60" cy="-6" rx="34" ry="6" fill="#6b4470" opacity="0.7" />
        <ellipse cx="-16" cy="-26" rx="26" ry="5" fill="#7a4a8f" opacity="0.6" />
        <path d="M -132 44 L -20 26 L -132 62 Z" fill="#1b2743" />
        <path d="M -80 -48 q 40 -14 90 -6" stroke="#ffffff" strokeWidth="4" fill="none" opacity="0.35" strokeLinecap="round" />
      </g>
      <ellipse cx="120" cy="90" rx="44" ry="26" fill="#2b3a5e" />
      <ellipse cx="120" cy="90" rx="34" ry="18" fill="url(#sunset)" opacity="0.7" />
      <ellipse cx="680" cy="90" rx="44" ry="26" fill="#2b3a5e" />
      <ellipse cx="680" cy="90" rx="34" ry="18" fill="url(#sunset)" opacity="0.7" />
    </svg>
  )
}

function BannerRejected() {
  return (
    <svg viewBox="0 0 800 180" preserveAspectRatio="xMidYMid slice" role="img"
      aria-label="Поездка не состоялась">
      <rect width="800" height="180" fill="#eef1f6" />
      <rect x="300" y="20" width="200" height="120" rx="10" fill="#dfe5ee" stroke="#cfd7e4" strokeWidth="6" />
      <g fill="#b9c4d6">
        <ellipse cx="360" cy="52" rx="30" ry="10" />
        <ellipse cx="388" cy="44" rx="20" ry="8" />
        <ellipse cx="440" cy="64" rx="26" ry="9" />
      </g>
      <g stroke="#b9c4d6" strokeWidth="3" strokeLinecap="round">
        <path d="M 348 78 L 342 96" /><path d="M 376 84 L 370 102" />
        <path d="M 404 76 L 398 94" /><path d="M 432 86 L 426 104" />
        <path d="M 456 78 L 450 96" />
      </g>
      <g transform="translate(540,54) rotate(6)">
        <rect x="0" y="0" width="76" height="92" rx="6" fill="#fff" stroke="#d5dfef" strokeWidth="2" />
        <rect x="12" y="14" width="52" height="5" rx="2.5" fill="#c9d8f2" />
        <rect x="12" y="28" width="52" height="5" rx="2.5" fill="#c9d8f2" />
        <path d="M 26 56 L 50 78 M 50 56 L 26 78" stroke="#e03a4e" strokeWidth="4" strokeLinecap="round" />
      </g>
      <text x="180" y="88" fontSize="13" fill="#5b6b7f" textAnchor="middle">Согласование</text>
      <text x="180" y="106" fontSize="13" fill="#5b6b7f" textAnchor="middle">не состоялось</text>
    </svg>
  )
}

// Баннер по этапу заявки (полоса под заголовком) — как и был
export function StageBanner({ stage }: { stage: string }) {
  switch (stage) {
    case 'admin_review':
      return <BannerAdmin />
    case 'director_review':
      return <BannerDirector />
    case 'office_manager':
    case 'hr_processing':
      return <BannerPacked />
    case 'closed':
      return <BannerSunset />
    case 'rejected':
      return <BannerRejected />
    default:
      return <BannerAdmin />
  }
}
