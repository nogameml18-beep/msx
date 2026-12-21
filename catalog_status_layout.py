"""Stable numeric columns and an in-flow status band for Cinema HTML."""

CSS = """
<style>
body.wvUnifiedLive .wvUnifiedShell .liveCategories .categoryButton{
 min-width:0;width:100%;box-sizing:border-box;display:flex;align-items:center
}
body.wvUnifiedLive .wvUnifiedShell .liveCategories .wvCategoryLabel{
 flex:1 1 auto;min-width:0;overflow:hidden
}
.wvUnifiedShell .wvCategoryLabel .wvCategoryText{
 display:block;flex:1 1 auto;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis
}
.wvUnifiedShell .wvCategoryLabel .wvCategoryIcon{flex:0 0 14px}
.wvUnifiedShell .liveCategories .wvCategoryNumber{
 display:block;flex:0 0 8ch;min-width:0;margin-left:8px;text-align:right;
 white-space:nowrap;font-variant-numeric:tabular-nums
}
.wvVodCatalog .wvVodMain{grid-template-rows:187px auto minmax(0,1fr)}
.wvVodCatalog .wvVodViewport{grid-row:3}
.wvVodMain>.wvVodStatus:not([hidden]){
 grid-row:2;position:static;flex:0 0 auto;box-sizing:border-box;min-width:0;
 margin:0;padding:6px 10px;color:#eee;background:#21182e;border-radius:6px;
 font-size:15px;line-height:1.25;overflow-wrap:break-word
}
.wvVodMain>.wvVodStatus[hidden]{display:none}
</style>
"""

def apply(html):
    for old,new in (
        ("label.appendChild(el('span','',name));b.appendChild(label);b._wvCount=el('small','','')",
         "label.appendChild(el('span','wvCategoryText',name));b.appendChild(label);b._wvCount=el('small','wvCategoryNumber','')"),
        ("viewport.appendChild(track);viewport.appendChild(status);main.appendChild(viewport);",
         "viewport.appendChild(track);main.appendChild(status);main.appendChild(viewport);"),
        ("</head>",CSS+"</head>"),
    ):
        if html.count(old)!=1:raise ValueError('Catalog layout anchor changed')
        html=html.replace(old,new,1)
    return html
