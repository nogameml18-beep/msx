sub init()
    m.poster=m.top.findNode("poster")
    m.rank=m.top.findNode("rank")
    m.title=m.top.findNode("title")
    m.outline=m.top.findNode("outline")
end sub
sub paint()
    item=m.top.itemContent
    if item=invalid then return
    m.poster.uri=item.HDPosterUrl
    m.rank.text=item.description
    m.title.text=item.title
end sub
sub focusChanged()
    if m.top.itemHasFocus
        m.outline.color="0xF0D9FFFF"
    else
        m.outline.color="0x3B2958FF"
    end if
end sub
