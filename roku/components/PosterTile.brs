sub init()
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.fallback = m.top.findNode("fallback")
    m.outline = m.top.findNode("outline")
    m.poster.observeField("loadStatus","posterLoaded")
end sub
sub paint()
    item = m.top.itemContent
    if item = invalid then return
    m.title.text = item.title
    m.fallback.visible = true
    m.poster.uri = item.HDPosterUrl
end sub
sub posterLoaded()
    m.fallback.visible = m.poster.loadStatus <> "ready"
end sub
sub focusChanged()
    if m.top.itemHasFocus
        m.outline.color = "0xE7C8FFFF"
    else
        m.outline.color = "0x35254DFF"
    end if
end sub
