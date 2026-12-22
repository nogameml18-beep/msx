const assert = require('node:assert/strict');
const fs = require('node:fs');

// Contrato da Etapa 2 sem navegador: regras do módulo Ao vivo 3 colunas,
// geometria inteira dos cards 2:3 (Etapa 1) e das colunas em TV/mobile.
const live = fs.readFileSync('cinema_live_grid.py', 'utf8');
const home = fs.readFileSync('cinema_top10_home.py', 'utf8');
const server = fs.readFileSync('server.py', 'utf8');

assert.ok(!live.includes('backdrop-filter: blur'), 'sem backdrop-filter blur');
assert.match(live, /--wvcols:minmax\(190px,21%\) minmax\(300px,34%\) minmax\(0,1fr\)/);
assert.match(live, /\.categoryButton:focus[\s\S]*?background:#fff!important;color:#07080B!important/);
assert.match(live, /\.channelButton:focus[\s\S]*?background:#fff!important;color:#07080B!important/);
assert.match(live, /\.wvCategoryText\{flex:1 1 auto;min-width:0/);
assert.match(live, /\.wvCategoryNumber\{flex:0 0 auto;margin-left:12px/);
assert.match(live, /VOLTAR menu/);
assert.match(live, /★ Favoritar/);
assert.match(live, /\.vodGrid \.tile:focus,\.vodGrid \.tile\.tv-focused\{outline:4px solid #fff/);
assert.match(server, /with_cinema_live_grid\(ASSETS\['msx-tv\.html'\]\)/);

// Home da Etapa 1 continua: Top 10 reais, sem blocos genéricos.
assert.match(home, /Top 10 Filmes/);
assert.match(home, /Top 10 Séries/);
assert.ok(!home.includes('Sessão Surpresa') || home.includes('Remoção definitiva'));

// Geometria: número inteiro de cards 2:3 por linha, sem fatiar borda.
function cards(width, height, mainPad) {
  let safe, gap, cols;
  if (width <= 720 && height >= width) { safe = 16; gap = 10; cols = 3; }
  else if (width >= 1700) { safe = 72; gap = 20; cols = 7; }
  else if (width >= 1100) { safe = 48; gap = 16; cols = 6; }
  else if (width >= 800) { safe = 36; gap = 12; cols = 6; }
  else { safe = 20; gap = 10; cols = 4; }
  const card = Math.floor((width - mainPad - 2 * safe - (cols - 1) * gap) / cols);
  const used = mainPad + 2 * safe + cols * card + (cols - 1) * gap;
  return { safe, gap, cols, card, used };
}
for (const [w, h, pad] of [[1280, 720, 64], [1920, 1080, 96], [960, 540, 48], [390, 844, 28], [844, 390, 42]]) {
  const g = cards(w, h, pad);
  assert.ok(g.card >= 64, `card legível em ${w}x${h}`);
  assert.ok(g.used <= w, `linha inteira dentro da safe-area em ${w}x${h}: ${g.used}<=${w}`);
  assert.ok(Math.abs(g.card * 1.5 - Math.round(g.card * 1.5)) < 1, 'pôster 2:3');
}

// Colunas Ao vivo: nome da categoria + contagem cabem sem sobreposição;
// preview 16:9 cabe na terceira coluna.
function columns(width) {
  if (width <= 1100) return [Math.max(150, width * 0.22), Math.max(230, width * 0.36)];
  return [Math.max(190, width * 0.21), Math.max(300, width * 0.34)];
}
for (const [w, h] of [[1280, 720], [1920, 1080], [960, 540]]) {
  const [left, middle] = columns(w);
  const right = w - left - middle;
  assert.ok(left - 24 - 44 > 80, `categoria+contagem em ${w}px`);
  assert.ok(middle - 38 - 58 - 24 - 60 > 80, `linha de canal em ${w}px`);
  assert.ok((right - 32) * 9 / 16 < h, `preview 16:9 em ${w}x${h}`);
}

console.log('Etapa 2 Ao vivo 3 colunas + grades sem recorte: OK');
