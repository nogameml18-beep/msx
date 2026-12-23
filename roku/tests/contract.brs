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
    Assert(WVPlayRequest(token,state,{kind:"series",token:"opaque-item",category:"21",adult:false})=invalid,"series anchor is not falsely playable")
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
    state.catalog_mode="xtream"
    series={kind:"series",id:"11",category:"25",token:"series-token",name:"Série teste",adult:false}
    epReq=WVEpisodesRequest(token,state,series)
    Assert(epReq.endpoint="xtream/episodes" and epReq.body.item_token="series-token" and epReq.body.parental_filter,"Xtream authorized series episodes")
    mockedEpisodes=[{id:"101",series_id:"11",kind:"episode",season:"1",episode:"1",name:"Piloto",token:"ep-token"},{id:"102",series_id:"11",kind:"episode",season:"2",episode:"1",name:"Novo começo",token:"ep2-token"},{id:"999",series_id:"99",kind:"episode",season:"1",episode:"2",name:"Wrong parent",token:"foreign"},{id:"103",series_id:"11",adult:true,token:"restricted"}]
    eps=WVSanitizeEpisodes(mockedEpisodes,state,series)
    Assert(eps.Count()=2 and eps[0].id="101" and eps[0].category="25","only authorized series episodes inherited actual category")
    seasons=WVSeasonRows(eps)
    Assert(seasons.seasons.Count()=2 and seasons.groups["2"][0].id="102","real seasons preserved")
    epPlay=WVPlayRequest(token,state,eps[0])
    Assert(epPlay.endpoint="xtream/play" and epPlay.body.kind="episode" and epPlay.body.item_token="ep-token" and epPlay.body.category="25","signed episode auth")
    Assert(WVPlayRequest(token,state,{kind:"episode",token:"x",category:"25"})=invalid,"missing parent rejected")
    resolve=WVResolveRequest(token,state,series)
    Assert(resolve.endpoint="xtream/resolve" and resolve.body.kind="series" and resolve.body.id="11","refresh only authorized series anchor")
    state.catalog_mode="m3u"
    series={kind:"series",id:"7",seq:7,category:"| Série",name:"Série teste",adult:false}
    epReq=WVEpisodesRequest(token,state,series)
    Assert(epReq.endpoint="catalog/episodes" and epReq.body.seq=7,"M3U anchor reference")
    mockedM3u={version:state.revision,items:[{id:8,seq:8,version:state.revision,kind:"series",season:"1",episode:"1",name:"Piloto"},{id:9,seq:9,version:"stale",kind:"series",season:"1",episode:"2",name:"Outro"},{id:10,seq:10,version:state.revision,kind:"series",adult:true}]}
    eps=WVSanitizeEpisodes(mockedM3u,state,series)
    Assert(eps.Count()=1 and eps[0].seq=8 and eps[0].kind="episode","M3U exact episode sequence")
    epPlay=WVPlayRequest(token,state,eps[0])
    Assert(epPlay.endpoint="catalog/play" and epPlay.body.seq=8,"M3U episode seq playback")
    Assert(WVSanitizeEpisodes({version:"wrong",items:[]},state,series)=invalid,"stale episode revision refused")
    guideRows=[{title:"Agora",start:100,end:200},{title:"Depois",start:200,end:300}]
    window=WVGuideWindow(guideRows,150)
    Assert(window.current.title="Agora" and window.next.title="Depois" and window.percent=50,"real elapsed EPG percentage")
    empty=WVGuideWindow([],150)
    Assert(empty.current=invalid and empty.next=invalid,"no fictional EPG")
    guideReq=WVGuideRequest(token,state,{kind:"live",seq:3,adult:false})
    Assert(guideReq.endpoint="catalog/epg" and guideReq.body.seq=3,"actual M3U EPG")
    state.catalog_mode="xtream"
    guideReq=WVGuideRequest(token,state,{kind:"live",id:"5",category:"21",adult:false})
    Assert(guideReq.endpoint="xtream/epg" and guideReq.body.id="5" and guideReq.body.category="21","actual Xtream EPG")
    Assert(WVGuideRequest(token,state,{kind:"live",id:"5",category:"21",adult:true})=invalid,"no adult EPG")
    account="0123456789abcdef0123456789abcdef"
    recordKey=account+account
    state.revision=account
    cloudData={account:account,records:[{kind:"profile",profile:"kids",value:{name:"Crianças",avatar:1}},{kind:"favorite",profile:"kids",key:recordKey,updated_at:1234,value:true,item:{name:"Filme aprovado",kind:"movie",id:"15",category:"21",version:state.revision}},{kind:"favorite",profile:"kids",key:recordKey,value:true,item:{name:"Adulto",kind:"movie",id:"16",category:"21",adult:true,version:state.revision}}],conflicts:[]}
    cloud=WVCloudSnapshot(cloudData,state)
    Assert(cloud.profiles.Count()=2 and cloud.profiles[0].id="principal" and cloud.profiles[1].id="kids","actual cloud profile plus server default principal")
    Assert(cloud.records.Count()=1 and cloud.records[0].item.id="15","cloud family record filtering")
    row={kind:"movie",id:"15",category:"21",adult:false}
    existing=WVCloudRecord(state,cloud,"kids","favorite",row)
    Assert(existing.updated_at=1234,"matching exact profile and content key")
    change=WVFavoriteChange(state,cloud,"kids",row,false)
    Assert(change.account=account and change.changes[0].key=recordKey and change.changes[0].base_updated_at=1234 and change.changes[0].value=false,"favorite versioned mutation")
    Assert(WVFavoriteChange(state,cloud,"foreign",row,true)=invalid,"unknown profile cannot write")
    progress=WVProgressChange(state,cloud,"kids",row,120,600,false)
    Assert(progress.changes[0].kind="progress" and progress.changes[0].value.position=120 and progress.changes[0].value.duration=600,"actual checkpoint bounds")
    Assert(WVProgressChange(state,cloud,"kids",row,601,600,false)=invalid,"out of bounds checkpoint denied")
    Assert(WVProgressChange(state,cloud,"kids",{kind:"live",id:"1",category:"2"},120,600,false)=invalid,"live has no VOD progress")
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
