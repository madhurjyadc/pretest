// The drawn worlds the people stand in. Every line is ours; a small filter gives it the wobble of a hand.
// Each scene is 1200 by 520 and uses five shades of one colour: l wall, m middle, d dark, s light, w white, k line.
const R = (x, y, w, h, f = "none", r = 0, more = "") => `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${f}" ${more}/>`;
const P = (d, f = "none", more = "") => `<path d="${d}" fill="${f}" ${more}/>`;
const C = (x, y, r, f = "none") => `<circle cx="${x}" cy="${y}" r="${r}" fill="${f}"/>`;
const bare = 'stroke="none"', rep = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join("");
const leaf = (x, y, s, a, f) => `<path transform="translate(${x} ${y}) rotate(${a}) scale(${s})" d="M0 0C-9-10-9-26 0-38 9-26 9-10 0 0M0 0V-28" fill="${f}"/>`;
const plant = (x, y, s, c) => [-58, -30, -6, 20, 48].map((a, i) => leaf(x, y, s * (1 - .1 * (i % 2)), a, i % 2 ? c.d : c.m)).join("") + P(`M${x - 17 * s} ${y}h${34 * s}l${-5 * s} ${26 * s}h${-24 * s}z`, c.w);
const jar = (x, y, w, h, c, k) => R(x, y - h, w, h, k % 3 ? c.w : c.m, 4) + R(x + 3, y - h - 7, w - 6, 8, c.d, 2) + (k % 2 ? R(x + 5, y - h * .62, w - 10, h * .3, c.w, 1) : P(`M${x + 4} ${y - h * .4}q${w / 4}-6 ${w / 2 - 4} 0t${w / 2 - 4} 0`));
const lamp = (x, drop, c, s = 1) => P(`M${x} 0v${drop}`) + P(`M${x - 9 * s} ${drop + 30 * s}q${9 * s} ${14 * s} ${18 * s} 0`, c.w) + P(`M${x - 34 * s} ${drop + 30 * s}q${4 * s}-${30 * s} ${34 * s}-${30 * s}t${34 * s} ${30 * s}z`, c.d);
const city = (x, y, w, h, c) => [[0, .15, .52], [.13, .12, .8], [.24, .17, .6], [.4, .11, .96], [.5, .18, .66], [.67, .13, .86], [.79, .21, .55]].map(([at, wide, tall], i) => {   // seven blocks, each with its own windows
  const bx = x + w * at, bw = w * wide, bh = h * tall, top = y + h - bh, n = Math.max(1, Math.floor(bw / 13)), gap = bw / (n + .4);
  return R(bx, top, bw, bh, i % 3 === 1 ? c.l : c.m) + (i === 3 ? P(`M${bx + bw / 2} ${top}v${-h * .1}`) : i === 5 ? R(bx + bw * .25, top - 9, bw * .5, 9, c.w) : "") + rep(Math.floor(bh / 20), r => rep(n, k => (r * 5 + k * 3 + i) % 4 ? R(bx + gap * (k + .45), top + 8 + r * 18, 5, 8, c.w, 0, 'stroke-width="1"') : ""));
}).join("");
const books = (x, y, list, c) => { let at = x; return list.map(([w, h, k]) => { const s = R(at, y - h, w, h, [c.w, c.m, c.d, c.s][k], 1) + (w > 13 ? P(`M${at + 4} ${y - h + 9}h${w - 8}`) : ""); at += w + 1; return s; }).join(""); };
const frame = (x, y, w, h, c, inside) => R(x, y, w, h, c.w, 2) + R(x + 8, y + 8, w - 16, h - 16, c.s) + inside;
const tree = (x, y, s, c, f) => P(`M${x - 7 * s} ${y}q${4 * s}-${40 * s} ${1 * s}-${80 * s}h${12 * s}q-${3 * s} ${40 * s} ${3 * s} ${80 * s}z`, c.w) + P(`M${x - 50 * s} ${y - 70 * s}q-${30 * s}-${34 * s} ${4 * s}-${56 * s}q-${4 * s}-${44 * s} ${40 * s}-${42 * s}q${34 * s}-${24 * s} ${52 * s} ${14 * s}q${42 * s} ${8 * s} ${26 * s} ${46 * s}q${20 * s} ${36 * s}-${24 * s} ${44 * s}q-${46 * s} ${22 * s}-${98 * s}-${6 * s}z`, f) + P(`M${x - 30 * s} ${y - 120 * s}q${10 * s}-${10 * s} ${20 * s} 0M${x + 10 * s} ${y - 140 * s}q${10 * s}-${10 * s} ${20 * s} 0M${x + 4 * s} ${y - 96 * s}q${10 * s}-${10 * s} ${20 * s} 0`);

const SCENES = {
  kitchen: c => `${R(-9, -9, 1220, 540, c.l, 0, bare)}${rep(5, r => rep(35, i => R(i * 36 - (r % 2) * 18, 250 + r * 30, 36, 30, (i * 7 + r * 5) % 11 ? c.w : c.m, 1)))}
    ${R(60, 44, 210, 176, c.w)}${R(72, 56, 186, 152, c.s)}${city(72, 90, 186, 118, c)}${P("M165 56v152M72 132h186")}${R(48, 216, 234, 12, c.w, 2)}${plant(98, 190, .9, c)}${plant(232, 192, .75, c)}
    ${P("M44 40h242", "none", 'stroke-width="5"')}${P("M56 42q-10 80 0 150l30-8q8-70 0-142z", c.w)}${P("M244 42q-8 72 0 142l30 8q10-70 0-150z", c.w)}${P("M66 44q-4 70 0 138M264 44q4 70 0 138")}
    ${[0, 1].map(k => R(340, 100 + k * 92, 400, 11, c.d, 2) + P(`M372 ${111 + k * 92}v18l-14-18M708 ${111 + k * 92}v18l14-18`)).join("")}
    ${[[352, 34, 48], [392, 28, 34], [426, 38, 58], [472, 26, 40], [504, 34, 46]].map(([x, w, h], i) => jar(x, 100, w, h, c, i)).join("")}${rep(5, i => P(`M${566} ${98 - i * 6}q32 10 64 0`, c.w))}${P("M650 100q-6-34 22-34t22 34z", c.m)}${P("M694 74q18 0 14 18")}
    ${books(354, 192, [[14, 52, 0], [14, 60, 1], [16, 66, 0], [12, 54, 2], [14, 62, 1], [15, 66, 0]], c)}${P("M462 192l14-44 11 3-13 41z", c.w)}${[[506, 30, 36], [542, 36, 50], [586, 26, 32]].map(([x, w, h], i) => jar(x, 192, w, h, c, i + 1)).join("")}${plant(660, 166, 1, c)}
    ${P("M790 70h210", "none", 'stroke-width="5"')}${[[812, 34], [872, 26], [926, 20]].map(([x, r], i) => P(`M${x} 70v${34 + i * 6}`) + C(x, 104 + i * 6 + r, r, i % 2 ? c.w : c.d) + C(x, 104 + i * 6 + r, r * .72)).join("")}${P("M966 70v52", "none", 'stroke-width="4"')}${P("M952 122h28q0 26-14 26t-14-26z", c.w)}${P("M990 70v40M982 110q-8 40 8 46 16-6 8-46M990 110v46")}
    ${R(1040, 40, 150, 500, c.w, 12)}${P("M1040 210h150")}${R(1054, 150, 7, 44, c.d, 3)}${R(1054, 228, 7, 70, c.d, 3)}${R(1088, 78, 34, 42, c.m, 1)}${R(1132, 92, 30, 30, c.w, 1)}${P("M1094 108l9-14 8 10 5-6 6 10z", c.w)}${C(1105, 76, 4, c.d)}${C(1147, 90, 4, c.d)}${P("M1138 104h18M1138 111h12")}
    ${lamp(300, 22, c)}${lamp(560, 14, c)}${lamp(770, 20, c)}
    ${R(-9, 400, 1049, 16, c.w, 2)}${R(-9, 416, 1049, 120, c.m)}${rep(8, i => R(12 + i * 130, 430, 116, 100, c.l, 4) + C(116 + i * 130, 470, 4, c.d))}
    ${P("M120 400v-44h96v44z", c.w)}${P("M112 356h112M156 356v-10h24v10M112 372h-14M224 372h14")}${P("M140 334q-10-12 0-24t0-24M168 330q-10-12 0-24t0-24M196 334q-10-12 0-24t0-24")}
    ${C(842, 372, 13, c.m)}${C(866, 366, 14, c.d)}${C(886, 372, 11, c.m)}${P("M820 376q2 24 40 24t40-24z", c.w)}${P("M930 400v-60h14v-18h16v18h14v60z", c.w)}`,

  street: c => {
    const shop = (x, w, name, dark) => `${R(x, 70, w, 420, dark ? c.w : c.l)}${rep(Math.floor((w - 20) / 42), i => R(x + 16 + i * 42, 92, 32, 54, c.m, 1) + P(`M${x + 32 + i * 42} 92v54M${x + 16 + i * 42} 119h32`))}${P(`M${x + 6} 162h${w - 12}v14H${x + 6}z`, c.w)}${rep(Math.floor((w - 12) / 14), i => P(`M${x + 12 + i * 14} 164v10`))}
      ${R(x + 8, 190, w - 16, 38, dark ? c.d : c.m, 3)}<text x="${x + w / 2}" y="217" text-anchor="middle" font-size="22" font-weight="700" fill="${dark ? c.w : c.k}" stroke="none">${name}</text>
      ${rep(Math.round((w + 20) / 20), i => P(`M${x - 10 + i * 20} 236h20v38q-10 16-20 0z`, i % 2 ? c.d : c.w))}`;
    return `${R(-9, -9, 1220, 540, c.s, 0, bare)}${city(-10, 0, 420, 120, c)}${city(560, -10, 500, 130, c)}
    ${shop(20, 220, "Gupta Tyres", 1)}${shop(250, 190, "Chai", 0)}${shop(450, 250, "Auto Spares", 1)}${shop(712, 200, "Mobile", 0)}${shop(922, 250, "Verma Garage", 1)}
    ${rep(9, i => P(`M34 ${298 + i * 17}h192`))}${R(272, 292, 146, 90, c.w)}${rep(4, i => jar(284 + i * 32, 334, 24, 26, c, i))}${P("M272 336h146")}${P("M290 380v-22h34v22z", c.d)}${P("M324 364q12 2 0 12")}${rep(3, i => P(`M${344 + i * 22} 380v-14h14v14z`, c.w))}
    ${rep(3, r => rep(5, i => C(488 + i * 44, 312 + r * 38, 17, r % 2 ? c.d : c.w) + C(488 + i * 44, 312 + r * 38, 7, c.s)))}${R(730, 292, 164, 170, c.w)}${rep(8, i => R(742 + (i % 4) * 37, 302 + Math.floor(i / 4) * 62, 26, 48, i % 3 ? c.m : c.d, 4))}${rep(9, i => P(`M936 ${298 + i * 17}h222`))}
    ${P("M0 46C200 80 300 30 470 60S800 40 1200 66M0 58C260 96 420 40 700 74S1000 60 1200 84M0 34C300 60 500 20 1200 50")}${rep(5, i => P(`M${340 + i * 14} ${i % 2 ? 40 : 44}q6-10 12-2l6-2-5 5q-5 8-13-3z`, c.d))}${R(696, 20, 9, 480, c.d, 2)}${P("M670 44h62M676 62h50")}${rep(4, i => R(674 + i * 16, 36, 5, 9, c.w))}
    ${P("M-9 470h1220v60H-9z", c.w)}${P("M-9 484h1220")}
    ${P("M984 470q0-70 40-86h96q36 6 40 60l6 26z", c.m)}${P("M1024 384q-6-36 20-40h70q26 4 30 48z", c.w)}${P("M1036 424h34v46h-34zM1086 398h40l12 30h-52z", c.s)}${C(1016, 472, 19, c.w)}${C(1016, 472, 7, c.d)}${C(1140, 472, 19, c.w)}${C(1140, 472, 7, c.d)}`; },

  metro: c => `${R(-9, -9, 1220, 540, c.l, 0, bare)}${R(-9, -9, 1220, 50, c.w)}${rep(8, i => R(30 + i * 150, 12, 110, 12, c.m, 6))}${P("M-9 56h1220")}
    ${[0, 1, 2, 3].map(i => { const x = 40 + i * 290; return R(x, 96, 232, 170, c.w, 18) + R(x + 10, 106, 212, 150, c.s, 12) + city(x + 11, 130 + (i % 2) * 14, 210, 125 - (i % 2) * 14, c) + P(`M${x + 44} 122l-18 44M${x + 62} 120l-28 66`); }).join("")}
    ${R(284, 104, 0, 0)}${P("M-9 72h1220", "none", 'stroke-width="6"')}${rep(16, i => P(`M${40 + i * 76} 74v30`) + P(`M${27 + i * 76} 130q0-26 13-26t13 26q0 8-13 8t-13-8z`, c.w))}
    ${R(-9, 290, 1220, 26, c.d, 8)}${rep(14, i => R(6 + i * 86, 300, 78, 96, i % 4 ? c.m : c.d, 10))}${rep(14, i => R(6 + i * 86, 390, 78, 30, c.w, 8))}${R(-9, 420, 1220, 120, c.s)}${rep(9, i => P(`M${-40 + i * 160} 530l60-106`))}
    ${[288, 578, 868].map(x => R(x - 5, 56, 10, 484, c.w, 3)).join("")}`,

  home: c => `${R(-9, -9, 1220, 540, c.l, 0, bare)}${rep(26, i => P(`M${i * 48} 0v420`, "none", 'stroke-width="1" opacity=".35"'))}
    ${R(60, 50, 200, 200, c.w)}${R(72, 62, 176, 176, c.s)}${city(72, 110, 176, 128, c)}${P("M160 62v176M72 150h176")}${P("M44 38h232", "none", 'stroke-width="5"')}${P("M52 40q-12 150 0 300l44-6q10-150-4-294z", c.w)}${P("M228 40q-14 144-4 294l44 6q12-150 0-300z", c.w)}${P("M66 42q-6 150 2 292M80 42q0 150 6 290M242 42q-8 150-2 292M256 42q2 150 0 296")}
    ${frame(330, 60, 120, 90, c, P("M340 140l26-40 20 22 14-16 40 34z", c.m) + C(420, 86, 9, c.d))}${frame(470, 44, 84, 112, c, P("M512 60v70M512 84q-22-4-20-24 20 2 20 24M512 104q22-4 20-24-20 2-20 24", c.m))}${frame(574, 66, 110, 78, c, C(612, 105, 20, c.d) + C(642, 105, 20, c.m))}
    ${R(320, 262, 380, 120, c.d, 26)}${R(300, 300, 70, 140, c.m, 22)}${R(650, 300, 70, 140, c.m, 22)}${R(360, 340, 300, 70, c.w, 14)}${P("M510 342v66")}${R(380, 290, 70, 62, c.w, 10)}${P("M392 302l46 38M438 302l-46 38")}${R(574, 294, 66, 58, c.s, 10)}
    ${P("M770 430v-300", "none", 'stroke-width="5"')}${P("M730 132l18-60h44l18 60z", c.w)}${P("M740 436h60")}
    ${R(860, 60, 300, 380, c.w, 4)}${rep(4, i => R(872, 72 + i * 90, 276, 80, c.s))}${books(882, 152, [[16, 60, 0], [14, 66, 2], [18, 54, 1], [13, 64, 0], [16, 58, 2], [15, 66, 1], [14, 50, 0]], c)}${plant(1090, 126, 1.05, c)}
    ${R(890, 186, 60, 56, c.m, 28)}${C(920, 214, 12, c.w)}${books(976, 242, [[18, 60, 1], [16, 52, 0], [15, 66, 2], [18, 58, 0], [14, 62, 1]], c)}${P("M1090 242q-10-40 14-44t14 44z", c.d)}${books(886, 332, [[15, 56, 2], [17, 66, 0], [14, 60, 1], [16, 50, 0]], c)}${R(980, 280, 70, 52, c.w, 3)}${P("M986 326l18-26 14 16 10-10 16 20z", c.m)}${jar(1070, 332, 30, 40, c, 1)}${jar(1106, 332, 26, 30, c, 3)}${R(884, 364, 110, 58, c.m, 4)}${R(1010, 364, 126, 58, c.w, 4)}${C(938, 393, 4, c.w)}${C(1072, 393, 4, c.d)}
    ${lamp(560, 0, c, .8)}${R(-9, 436, 1220, 100, c.w)}${P("M200 470q400-40 800 0l60 60H140z", c.m)}${P("M240 482q360-34 720 0", "none")}
    ${P("M178 436q-4-44 26-46 34 2 34 46z", c.d)}${P("M186 398l-2-22 16 12h12l16-12-2 22q-2 16-20 16t-20-16z", c.d)}${P("M238 430q26 0 22-30")}${P("M199 398h.1M213 398h.1", "none", `stroke="${c.w}" stroke-width="4"`)}`,

  cafe: c => `${R(-9, -9, 1220, 540, c.l, 0, bare)}
    ${R(40, 60, 250, 190, c.d, 8)}<g fill="none" stroke="${c.w}"><path d="M64 92h90M64 120h130M64 144h116M64 168h134M64 192h104M64 216h120M232 120h28M232 144h28M232 168h28M232 192h28M232 216h28"/><path d="M196 78h40v16q-4 12-20 12t-20-12zM236 84q14 2 0 14"/></g>
    ${[0, 1].map(k => R(340, 118 + k * 84, 330, 10, c.w, 2) + P(`M366 ${128 + k * 84}v16l-12-16M644 ${128 + k * 84}v16l12-16`)).join("")}${rep(6, i => P(`M${356 + i * 50} ${118}v-24h32v24z`, i % 2 ? c.m : c.w) + P(`M${388 + i * 50} ${100}q12 2 0 12`))}${rep(3, i => jar(356 + i * 44, 202, 34, 46, c, i))}${rep(5, i => P(`M${506} ${200 - i * 7}q24 9 48 0`, c.w))}${plant(610, 176, 1, c)}
    ${R(730, 70, 430, 230, c.w, 4)}${R(742, 82, 406, 206, c.s)}${city(742, 130, 406, 158, c)}${P("M945 82v206")}<text x="844" y="124" text-anchor="middle" font-size="26" font-weight="700" fill="${c.k}" stroke="none">OPEN</text>${P("M790 82l20 18M898 82l-20 18")}${R(790, 100, 108, 34, "none", 6)}
    ${P("M0 14q150 46 300 8t300 8 300-4 300 0")}${rep(12, i => { const x = 50 + i * 100, y = [30, 36, 34, 26, 34, 40, 34, 28, 32, 32, 26, 24][i]; return P(`M${x} ${y}v8`) + C(x, y + 17, 9, i % 2 ? c.w : c.m); })}
    ${lamp(470, 0, c, 1.1)}${lamp(620, 0, c, 1.1)}
    ${R(-9, 330, 720, 18, c.w, 3)}${R(-9, 348, 710, 190, c.m)}${rep(12, i => R(8 + i * 58, 362, 46, 170, c.l, 4))}
    ${R(80, 236, 160, 94, c.w, 10)}${R(94, 224, 132, 14, c.d, 4)}${C(120, 268, 12, c.m)}${C(156, 268, 12, c.m)}${R(180, 256, 46, 22, c.d, 4)}${P("M112 296h24v10h-24zM172 296h24v10h-24zM116 330v-14h16v14zM176 330v-14h16v14z", c.m)}${rep(3, i => P(`M${100 + i * 36} 224v-14h26v14z`, c.w))}
    ${P("M330 330v-50q0-20 60-20t60 20v50z", c.s)}${P("M330 306h120")}${rep(3, i => P(`M${342 + i * 34} 330q0-16 14-16t14 16z`, i % 2 ? c.m : c.d))}${rep(3, i => P(`M${344 + i * 34} 306q4-20 14-20t12 20z`, i % 2 ? c.d : c.m))}${R(520, 280, 86, 50, c.w, 6)}${R(530, 290, 66, 24, c.m, 3)}
    ${R(711, 436, 500, 100, c.w)}${[820, 1040].map(x => R(x - 70, 348, 140, 12, c.w, 4) + P(`M${x} 360v110M${x - 34} 472h68`, "none", 'stroke-width="5"') + P(`M${x - 24} 348v-18h28v18z`, c.m) + P(`M${x + 4} 334q12 2 0 10`) + P(`M${x - 18} 320q-6-8 0-16M${x - 4} 320q-6-8 0-16`)).join("")}`,

  office: c => `${R(-9, -9, 1220, 540, c.l, 0, bare)}
    ${R(50, 46, 400, 220, c.w, 8)}${P("M70 80h120M70 100h84", "none", 'stroke-width="3"')}${rep(8, i => R(74 + (i % 4) * 46, 124 + Math.floor(i / 4) * 50, 36, 36, [c.m, c.d, c.s, c.m, c.s, c.m, c.d, c.w][i], 2) + P(`M${81 + (i % 4) * 46} ${138 + Math.floor(i / 4) * 50}h20M${81 + (i % 4) * 46} ${146 + Math.floor(i / 4) * 50}h14`))}
    ${P("M290 230V90M290 230h136")}${P("M296 214l30-32 28 12 34-56 32-26", "none", 'stroke-width="4"')}${C(420, 112, 6, c.d)}${R(180, 262, 140, 9, c.d, 3)}
    ${C(540, 110, 42, c.w)}${C(540, 110, 34, c.s)}${P("M540 110V86M540 110l18 10", "none", 'stroke-width="4"')}${rep(4, i => { const a = i * Math.PI / 2; return P(`M${540 + 30 * Math.cos(a)} ${110 + 30 * Math.sin(a)}L${540 + 25 * Math.cos(a)} ${110 + 25 * Math.sin(a)}`); })}
    ${R(640, 40, 510, 240, c.w, 4)}${rep(3, i => R(652 + i * 166, 52, 156, 216, c.s) + city(652 + i * 166, 110 + (i % 2) * 20, 156, 158 - (i % 2) * 20, c))}${rep(6, i => P(`M652 ${60 + i * 8}h488`, "none", 'opacity=".7"'))}
    ${lamp(330, 0, c, .9)}${lamp(600, 0, c, .9)}${lamp(890, 0, c, .9)}
    ${R(-9, 440, 1220, 100, c.w)}${R(40, 366, 1010, 16, c.w, 4)}${P("M70 382v90M1020 382v90M540 382v90", "none", 'stroke-width="7"')}${R(420, 382, 100, 84, c.m, 4)}${P("M420 410h100M420 438h100")}
    ${[140, 640, 860].map((x, i) => R(x, 286, 116, 72, c.d, 6) + R(x + 7, 293, 102, 56, i % 2 ? c.w : c.s, 2) + (i % 2 ? P(`M${x + 16} 304h50M${x + 16} 314h70M${x + 16} 324h40M${x + 16} 334h60`) : P(`M${x + 14} 342v-14h12v14zM${x + 34} 342v-26h12v26zM${x + 54} 342v-20h12v20zM${x + 74} 342v-36h12v36z`, c.m)) + P(`M${x + 50} 358h16v8h-16z`, c.w)).join("")}
    ${P("M290 366v-22h26v22z", c.w)}${P("M316 350q12 2 0 10")}${books(340, 366, [[12, 46, 1], [14, 52, 0], [12, 44, 2]], c)}${plant(570, 340, .95, c)}${P("M792 366v-30h22v30zM796 336l-4-22M803 336v-26M810 336l5-20", c.w)}${P("M1000 366q-4-50 20-60l16 10", "none", 'stroke-width="4"')}${P("M1026 308l26 4-10 22-20-8z", c.d)}
    ${plant(1130, 440, 2.2, c)}`,

  park: c => `${R(-9, -9, 1220, 540, c.s, 0, bare)}${C(1010, 92, 38, c.w)}${[[140, 80, 1.1], [520, 60, .9], [800, 110, .8]].map(([x, y, s]) => P(`M${x} ${y}q-${26 * s} 0-${26 * s}-${18 * s}t${26 * s}-${18 * s}q${8 * s}-${26 * s} ${36 * s}-${20 * s}t${32 * s} ${20 * s}q${24 * s} 0 ${24 * s} ${18 * s}t-${24 * s} ${18 * s}z`, c.w)).join("")}
    ${city(180, 130, 460, 190, c)}${city(640, 150, 520, 170, c)}${P("M-9 320q300-60 620-10t600-20v250H-9z", c.l)}
    ${tree(120, 380, 1.7, c, c.m)}${tree(380, 350, 1.1, c, c.d)}${tree(1080, 390, 1.8, c, c.m)}${tree(850, 346, 1, c, c.d)}
    ${P("M300 540q240-150 360-190 60 60 260 190z", c.w)}${rep(4, i => P(`M${610 - i * 52} ${392 + i * 34}q60 10 ${120 + i * 60} 0`, "none", 'opacity=".5"'))}
    ${P("M640 60l34 40-34 48-34-48z", c.d)}${P("M640 60v88M606 100h68M640 148q-30 40 6 70t-10 90")}${rep(3, i => P(`M${632 + (i % 2) * 14} ${176 + i * 34}l-12-6v12l24-12v12z`, c.w))}
    ${rep(4, i => P(`M${730 + i * 30} ${70 + (i % 2) * 14}q9-9 14 0 5-9 14 0`))}
    ${R(770, 360, 200, 12, c.w, 3)}${R(770, 338, 200, 10, c.w, 3)}${P("M790 330v72M950 330v72", "none", 'stroke-width="6"')}${P("M250 400v-150", "none", 'stroke-width="6"')}${P("M232 250l6-34h24l6 34z", c.w)}${P("M228 250h44M250 216v-10")}
    ${rep(22, i => P(`M${20 + i * 54} ${430 + (i * 37) % 60}q2-14 8-16M${20 + i * 54} ${430 + (i * 37) % 60}q-2-14-8-14`))}${rep(7, i => { const x = 60 + i * 170, y = 470 + (i % 3) * 14; return P(`M${x} ${y + 20}v-20`) + rep(5, k => C(x + 7 * Math.cos(k * 1.26), y - 4 + 7 * Math.sin(k * 1.26), 5, c.w)) + C(x, y - 4, 4, c.d); })}`,
};
export const PLACES = Object.keys(SCENES);

const made = new Map();
/** The picture as an address the browser can paint like any image, so it is drawn once and never again. */
function picture(name, at) {
  const css = getComputedStyle(at), c = Object.fromEntries([["l", "--tint"], ["m", "--deep"], ["d", "--pencil"], ["s", "--paper"], ["k", "--pen"]].map(([k, v]) => [k, css.getPropertyValue(v).trim()])); c.w = "#fff";
  const key = name + c.l; if (!made.has(key)) made.set(key, `data:image/svg+xml;charset=utf-8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 520" width="1200" height="520"><filter id="hand" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".014" numOctaves="1" seed="4"/><feDisplacementMap in="SourceGraphic" scale="3"/></filter><g filter="url(#hand)" stroke="${c.k}" stroke-width="1.6" stroke-opacity=".62" stroke-linecap="round" stroke-linejoin="round" font-family="system-ui,sans-serif">${(SCENES[name] ?? SCENES.park)(c)}</g></svg>`)}`);
  return made.get(key);
}
/** Paint every element that names a place. data-crop shows only a part of it, so ten tests in one project are not ten copies. */
export function paintPlaces(root = document) {
  for (const el of root.querySelectorAll("[data-place]")) {
    el.style.backgroundImage = `url("${picture(el.dataset.place, el)}")`;
    if (el.dataset.crop) { let n = 7; for (const ch of el.dataset.crop) n = (n * 31 + ch.charCodeAt()) % 997; el.style.backgroundSize = "auto 190%"; el.style.backgroundPosition = `${n % 101}% ${n % 3 * 12}%`; }
  }
}
paintPlaces();
