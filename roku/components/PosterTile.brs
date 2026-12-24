sub init()
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.fallback = m.top.findNode("fallback")
    m.outline = m.top.findNode("outline")
    m.badge = m.top.findNode("badge")
    m.progress = m.top.findNode("progress")
    m.poster.observeField("loadStatus","posterLoaded")
end sub
sub paint()
    item = m.top.itemContent
    if item = invalid then return
    m.title.text = item.title
    m.badge.text = item.shortDescriptionLine1
    percent = item.description.ToInt()
    if percent < 0 then percent = 0
    if percent > 100 then percent = 100
    m.progress.width = 230 * percent / 100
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
