"""Ao Vivo: sem botoes flutuantes, EPG Band/SBT, fechar tocando no video.

Evidencia (capturas 2026-12-23 18:46/18:48, pos-#193/#199 no ar):
- 3 botoes circulares flutuantes (Favoritar/Guia/Tela cheia) entre o
  preview e o seletor de categorias no layout principal de canais.
- Band SP/RJ e SBT SP/RJ com 'Programacao indisponivel' no preview,
  na lista e no drawer Programacao.
- Drawer Programacao so fechava pelo botao; pedido: fechar tocando
  na tela que reproduz, mesmo padrao do guia/Ao vivo, para toda
  janela flutuante.

Causa raiz do EPG (reproduzida): o network_hint da categoria entrava
como NOME ('band') no pedido; display-name generico 'Band' de todas
as afiliadas casava exato (rank 1), empatava SP/RJ/nacional e o
_pick devolvia vazio por ambiguidade. Idem tvg-name generico 'Band'.
"""
import contextlib
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import server
import xmltv_guide
from xmltv_guide import XmltvGuide, parse_stream

START = 1797984000
END = START + 10 * 86400


def feed(channels, programmes):
    xml = ['<tv>']
    for cid, names in channels:
        xml.append('<channel id="%s">%s</channel>' % (
            cid, ''.join('<display-name>%s</display-name>' % n
                         for n in names)))
    for cid, title in programmes:
        xml.append(
            '<programme channel="%s" start="20261222220000 -0300" '
            'stop="20261222230000 -0300"><title>%s</title></programme>'
            % (cid, title))
    xml.append('</tv>')
    return ''.join(xml).encode()


# Feed realista: display-name so a rede, ids regionais + nacional.
BAND = feed(
    [('band-sp', ['Band']), ('band-rj', ['Band']), ('band', ['Band'])],
    [('band-sp', 'Prog SP'), ('band-rj', 'Prog RJ'),
     ('band', 'Prog Nacional')])
SBT = feed(
    [('sbt-sp', ['SBT']), ('sbt-rj', ['SBT'])],
    [('sbt-sp', 'SBT SP Prog'), ('sbt-rj', 'SBT RJ Prog')])


def titles(data, tvg_id, names, hint=''):
    rows, rank = parse_stream(io.BytesIO(data), tvg_id, names,
                              start=START, end=END, with_match=True,
                              hint=hint)
    return [row['title'] for row in rows], rank


class EpgAfiliadasHint(unittest.TestCase):
    def test_band_sbt_sp_rj_com_hint_da_categoria(self):
        self.assertEqual(titles(BAND, '', ('Band RJ HD',), 'band')[0],
                         ['Prog RJ'])
        self.assertEqual(titles(BAND, '', ('Band SP',), 'band')[0],
                         ['Prog SP'])
        self.assertEqual(titles(SBT, '', ('SBT RJ',), 'sbt')[0],
                         ['SBT RJ Prog'])
        self.assertEqual(titles(SBT, '', ('SBT SP',), 'sbt')[0],
                         ['SBT SP Prog'])

    def test_hint_como_nome_legado_e_tvg_name_generico_nao_zeram(self):
        # Mesmo se 'band' voltar como nome, praca explicita vence.
        self.assertEqual(titles(BAND, '', ('Band RJ HD', 'band'))[0],
                         ['Prog RJ'])
        self.assertEqual(titles(BAND, '', ('Band', 'Band RJ HD'))[0],
                         ['Prog RJ'])
        self.assertEqual(
            titles(BAND, 'BandRJ.br', ('Band RJ HD',), 'band')[0],
            ['Prog RJ'])

    def test_afiliada_sem_nome_da_rede_usa_hint_e_prefere_nacional(self):
        self.assertEqual(titles(BAND, '', ('TV Tribuna',), 'band')[0],
                         ['Prog Nacional'])
        self.assertEqual(titles(BAND, '', ('TV Tribuna',))[0], [])
        # Sub-marca nunca colapsa na rede aberta pelo hint.
        self.assertEqual(titles(BAND, '', ('Band News',), 'band')[0], [])

    def test_aliases_bandeirantes_rede_numero(self):
        for display, cid in [('Rede Bandeirantes', 'bandeirantes.br'),
                             ('TV Bandeirantes', 'tvbandeirantes'),
                             ('Band RJ 13.1', 'bandrj131'),
                             ('13 Band RJ', '13bandrj')]:
            data = feed([(cid, [display])], [(cid, 'Prog')])
            self.assertEqual(titles(data, '', ('Band RJ HD',))[0],
                             ['Prog'], display)
        data = feed([('redesbt', ['Rede SBT'])], [('redesbt', 'Prog')])
        self.assertEqual(titles(data, '', ('SBT RJ',))[0], ['Prog'])

    def test_indice_programme_sem_channel_e_muitas_afiliadas(self):
        only_prog = (b'<tv><programme channel="band-rj" '
                     b'start="20261222220000 -0300" '
                     b'stop="20261222230000 -0300">'
                     b'<title>Prog RJ</title></programme></tv>')

        @contextlib.contextmanager
        def opener(url):
            yield io.BytesIO(only_prog)

        guide = XmltvGuide(opener)
        try:
            rows = guide.get('o', 'r', ['https://g.example/x.xml'], '',
                             ('Band RJ HD',), START, END, hint='band')
            self.assertEqual([r['title'] for r in rows], ['Prog RJ'])
        finally:
            guide.close()

        channels = [('band-%d' % i, ['Band Cidade%d' % i])
                    for i in range(320)] + [('band-rj', ['Band RJ'])]
        programmes = [('band-%d' % i, 'Prog %d' % i)
                      for i in range(320)] + [('band-rj', 'Prog RJ')]
        data = feed(channels, programmes)
        self.assertEqual(
            titles(data, '', ('Band RJ HD',), 'band')[0], ['Prog RJ'])


class SemBotoesFlutuantes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = server.ASSETS['msx-tv.html']
        cls.cinema = server.ASSETS['msx-cinema.html']

    def test_fileira_principal_so_retry_oculto(self):
        for html in (self.html, self.cinema):
            self.assertTrue('actions.appendChild(fav);actions.appendChild(guide)' not in html)
            self.assertTrue('actions.appendChild(guide);actions.appendChild(retryLive)' not in html)
            self.assertTrue('actions.hidden=true;'
                            'actions.appendChild(retryLive)' in html)
            # Funcoes continuam: estrela no card, expandir no preview,
            # Programacao no OSD fullscreen.
            self.assertTrue('wvChannelStar' in html)
            self.assertTrue('wvPreviewExpand' in html)
            self.assertTrue('wvLiveSchedule' in html)


HARNESS = r"""
'use strict';
var listeners={};
function El(tag,id,cls,parent){
 this.tagName=tag.toUpperCase();this.nodeType=1;this.id=id||'';this.parentNode=parent||null;
 this.children=[];this._cls=new Set((cls||'').split(/\s+/).filter(Boolean));
 var self=this;
 this.classList={contains:function(c){return self._cls.has(c);},
  remove:function(c){self._cls.delete(c);},add:function(c){self._cls.add(c);}};
 if(parent)parent.children.push(this);
}
El.prototype.closest=function(sel){
 var node=this;
 while(node){
  if(sel[0]==='#'&&node.id===sel.slice(1))return node;
  if(sel[0]==='.'&&node._cls&&node._cls.has(sel.slice(1)))return node;
  if(sel.indexOf(' ')>=0){
   var parts=sel.split(' ');
   if(node.closest(parts[1])===node&&node.parentNode&&
      node.parentNode.closest(parts[0]))return node;
  }
  node=node.parentNode;
 }
 return null;
};
var body=new El('body');body._cls=new Set();
var play=new El('div','play','wvLiveMode',body);
var player=new El('div','','player',play);
var video=new El('video','video','',player);
var stage=new El('div','','wvPreviewStage',body);
var expand=new El('button','','wvPreviewExpand',stage);
var registry={play:play,video:video};
var closed=[];
function $(id){return registry[id]||null;}
function closeLiveEpg(){closed.push('epg');delete registry.wvEpgFull;return true;}
function closeLiveQuality(){closed.push('quality');delete registry.wvQualityDialog;return true;}
function closeLiveGuide(){closed.push('guide');delete registry.wvLiveChannelDrawer;return true;}
function closeLiveOsdCard(id){closed.push(id);delete registry[id];return true;}
var playing=true,leftControls=0;
function leaveLiveControls(){leftControls++;return true;}
var liveUnifiedView={backOverlay:function(){closed.push('dialog');return true;}};
var document={body:body,
 addEventListener:function(type,fn){(listeners[type]=listeners[type]||[]).push(fn);},
 querySelector:function(){return null;}};
__HANDLER__
function fire(type,target){
 var ev={target:target,prevented:false,stopped:false,
  preventDefault:function(){this.prevented=true;},
  stopImmediatePropagation:function(){this.stopped=true;},
  stopPropagation:function(){this.stopped=true;}};
 (listeners[type]||[]).forEach(function(fn){fn(ev);});
 return ev;
}
function openPanel(id){
 var panel=new El('section',id,'',play);
 var inside=new El('button','','',panel);
 registry[id]=panel;return {panel:panel,inside:inside};
}
var results={};
['wvEpgFull','wvQualityDialog','wvLiveChannelDrawer','wvLiveZoom',
 'wvLiveDiagnostics'].forEach(function(id){
  var p=openPanel(id);
  fire('pointerdown',p.inside);fire('click',video);
  results[id+'_inside_scroll_keeps']=!!registry[id];
  var ev=fire('click',video);
  results[id+'_tap_video_closes']=!registry[id]&&ev.prevented&&ev.stopped;
});
var p=openPanel('wvEpgFull');
fire('pointerdown',video);
var ev2=fire('click',video);
results.touch_sequence_closes=!registry.wvEpgFull&&ev2.prevented;
results.left_controls=leftControls>0;
results.closed_order=closed.join(',');
console.log(JSON.stringify(results));
"""


class FecharTocandoNoVideo(unittest.TestCase):
    def test_handler_fecha_todas_as_janelas(self):
        html = server.ASSETS['msx-tv.html']
        start = html.index('var wvPanelTapStart')
        click = html.index("document.addEventListener('click'", start)
        end = html.index("},true);", click) + len("},true);")
        handler = html[start:end]
        script = HARNESS.replace('__HANDLER__', handler)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'harness.cjs'
            path.write_text(script)
            out = subprocess.run(['node', str(path)], capture_output=True,
                                 text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        import json
        results = json.loads(out.stdout.strip().splitlines()[-1])
        for key, value in results.items():
            if key == 'closed_order':
                continue
            self.assertTrue(value, (key, results))
        self.assertEqual(
            results['closed_order'],
            'epg,quality,guide,wvLiveZoom,wvLiveDiagnostics,epg')


if __name__ == '__main__':
    unittest.main()
