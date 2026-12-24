sub init()
    m.poster = m.top.findNode("poster")
    m.title = m.top.findNode("title")
    m.outline = m.top.findNode("outline")
    m.ranks = [m.top.findNode("rankA"), m.top.findNode("rankB"), m.top.findNode("rankC"), m.top.findNode("rankD"), m.top.findNode("rankFill")]
end sub
sub paint()
    item = m.top.itemContent
    if item = invalid then return
    m.title.text = item.title
    m.poster.uri = item.HDPosterUrl
    for each label in m.ranks
        label.text = item.description
    end for
end sub
sub focusChanged()
    if m.top.itemHasFocus
        m.outline.color = "0xF0D9FFFF"
    else
        m.outline.color = "0x3B2958FF"
    end if
end sub
