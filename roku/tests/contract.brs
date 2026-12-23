sub Main()
    m.failures = 0
    token = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefg"
    state = {status:"active",catalog_v3:true,revision:"revision-fixture",catalog_mode:"m3u",playlist_detached:false}
    allCat = {id:"",name:"Todos",adult:false}
    Assert(WVToken(token),"valid installation token")
    Assert(not WVToken("short-secret"),"malformed token rejected")
    Assert(WVReady(state),"licensed M3U revision")
    Assert(not WVReady({status:"blocked",catalog_v3:true,revision:"r",catalog_mode:"m3u"}),"blocked state cannot browse")
    Assert(not WVReady({status:"active",catalog_v3:true,revision:"r",catalog_mode:"m3u",playlist_detached:true}),"detached playlist cannot browse")
    status = WVStatusRequest(token)
    Assert(status.supports_v3 and status.supports_xtream and not status.catalog,"bounded status")
    Assert(not status.DoesExist("native_mac"),"never fabricate Android MAC")
    vod = WVBrowseRequest(token,state,"movie",{id:"| Drama",name:"Drama",cat_key:"opaque",adult:false},36)
    Assert(vod.endpoint="catalog/vod-browse" and vod.body.category="| Drama" and vod.body.cat_key="opaque","raw VOD category and opaque key")
    Assert(vod.body.parental_filter and vod.body.artwork_thumbs and vod.body.offset=36 and vod.body.limit=36,"bounded family VOD page")
    Assert(not vod.body.DoesExist("parental_grant") and not vod.body.DoesExist("adult_category"),"no parental bypass")
    Assert(WVBrowseRequest(token,state,"movie",{id:"x",name:"Adultos",adult:true},0)=invalid,"protected category denied")
    Assert(WVBrowseRequest(token,state,"movie",allCat,-1)=invalid,"invalid cursor denied")
    live = WVBrowseRequest(token,state,"live",allCat,0)
    Assert(live.endpoint="catalog/page" and live.body.live_index and not live.body.DoesExist("category"),"M3U all live indexed")
    state.catalog_mode = "xtream"
    live = WVBrowseRequest(token,state,"live",{id:"001",name:"News"},36)
    Assert(live.endpoint="xtream/page" and live.body.category="001" and live.body.after=36,"Xtream live page")
    cats = WVCategoryRequest(token,state)
    Assert(cats.endpoint="xtream/categories" and cats.body.parental_filter,"authorized category declaration")
    Assert(WVAdult({name:"General",adult:true}),"server adult marker")
    Assert(WVAdult({name:"Channel",group:"Adultos"}),"old restricted label fallback")
    Assert(not WVAdult({name:"Canal Educativo",adult:false}),"family retained")
    Assert(WVTrustedArt("/api/device/artwork-thumb/opaque")="https://tv.whovision.online/api/device/artwork-thumb/opaque","same-origin artwork grant")
    Assert(WVTrustedArt("https://evil.invalid/credential")="","untrusted artwork omitted")
    Assert(WVTrustedArt("http://image.tmdb.org/t/p/w500/fixture.jpg")="","HTTP artwork omitted")
    Assert(WVTrustedArt("https://image.tmdb.org/t/p/w500/fixture.jpg")<>"","known static artwork accepted")
    Assert(WVFormat("https://media.example.invalid/movie.mp4?ticket=x")="mp4","HTTPS MP4")
    Assert(WVFormat("https://media.example.invalid/index.m3u8")="hls","HTTPS HLS")
    Assert(WVFormat("http://media.example.invalid/index.m3u8")="","HTTP playback rejected")
    Assert(WVFormat("https://media.example.invalid/movie.mkv")="","unsupported container rejected")
    Assert(WVFormat("https://user:secret@media.example.invalid/movie.mp4")="","embedded authority credentials rejected")
    play = WVPlayRequest(token,state,{kind:"movie",token:"opaque-item",category:"21",adult:false})
    Assert(play.endpoint="xtream/play" and play.body.item_token="opaque-item" and play.body.category="21","Xtream server play authorization")
    Assert(not play.body.DoesExist("msx_native") and not play.body.DoesExist("tv_relay"),"no pretend MSX native or requested relay")
    Assert(WVPlayRequest(token,state,{kind:"movie",token:"opaque-item",category:"21",adult:true})=invalid,"adult play rejected")
    Assert(WVPlayRequest(token,state,{kind:"series",token:"opaque-item",category:"21",adult:false})=invalid,"series episodes are not falsely playable")
    state.catalog_mode="m3u"
    play = WVPlayRequest(token,state,{kind:"live",seq:12,adult:false})
    Assert(play.endpoint="catalog/play" and play.body.seq=12,"M3U authorized sequence")
    Assert(WVPlayRequest(token,state,{kind:"movie",seq:0,adult:false})=invalid,"invalid sequence denied")
    ' Mocked response records model server /catalog/vod-browse and /xtream/page.
    ' No real account, media URL, or credentials are used.
    mock = {version:"revision-fixture",items:[{name:"Título autorizado",id:"7",category:"21",token:"opaque-item",adult:false,logo:"/api/device/artwork-thumb/fixture",url:"https://upstream.invalid/secret"},{name:"Restrito",id:"8",adult:true},{name:"Outro",id:"9",logo:"http://unsafe.invalid/image.jpg"}]}
    cleaned = WVSanitizeItems(mock.items,"movie")
    Assert(cleaned.Count()=2 and cleaned[0].name="Título autorizado","mocked page filters adult title")
    Assert(cleaned[0].token="opaque-item" and cleaned[0].category="21","opaque item reference preserved")
    Assert(not cleaned[0].DoesExist("url"),"never copy raw provider media URL from catalogue")
    Assert(cleaned[1].artwork="","unsafe image omitted from mocked response")
    cat = WVSanitizeCategory({id:"| Grupo",name:"Grupo",cat_key:"opaque-group",count:1372})
    Assert(cat.id="| Grupo" and cat.cat_key="opaque-group" and cat.count=1372,"mocked category identity/count unchanged")
    many = []
    for n = 1 to 55
        many.Push({name:"Item",seq:n})
    end for
    Assert(WVSanitizeItems(many,"movie").Count()=36,"bounded native rendering")
    if m.failures = 0
        print "CONTRACT PASS"
    else
        print "CONTRACT FAILED ";m.failures
    end if
end sub

sub Assert(ok as Boolean, name as String)
    if not ok
        m.failures = m.failures+1
        print "FAIL: ";name
    end if
end sub
