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
    search=WVSearchRequest(token,state,"  aventura  ",invalid)
    Assert(search.endpoint="xtream/search" and search.body.query="aventura" and search.body.limit=36 and search.body.parental_filter,"native global Xtream search")
    nextSearch=WVSearchRequest(token,state,"aventura",{kind:1,category:4,offset:36})
    Assert(nextSearch.body.cursor.category=4 and nextSearch.body.cursor.offset=36,"progressive category search cursor")
    Assert(WVSearchRequest(token,state," ",invalid)=invalid,"empty search denied")
    Assert(WVSearchRequest(token,state,"x",{kind:7,category:0,offset:0})=invalid,"invalid search kind cursor rejected")
    results=WVSearchRows([{name:"Filme",kind:"movie",id:"4"},{name:"Canal",kind:"live",id:"5"},{name:"Série",kind:"series",id:"6"},{name:"Restrito",kind:"movie",adult:true}])
    Assert(results.Count()=3 and results[1].kind="live" and results[2].kind="series","mixed global family results preserve actual kinds")
    state.catalog_mode="m3u"
    search=WVSearchRequest(token,state,"aventura",36)
    Assert(search.endpoint="catalog/page" and search.body.after=36 and not search.body.DoesExist("kind"),"M3U global search")
    guide=WVDayGuideRequest(token,state,{kind:"live",seq:12,adult:false},"America/Sao_Paulo")
    Assert(guide.endpoint="catalog/epg" and guide.body.day and guide.body.days=2 and guide.body.timezone="America/Sao_Paulo","real two-day guide")
    days=WVGuideDays({days:[{date:"2026-12-23",status:"available",programs:[{title:"Agora",start:100,end:200}]},{date:"2026-12-24",status:"partial",programs:[]}]},150)
    Assert(days.Count()=2 and days[0].programs[0].current and days[1].programs.Count()=0,"actual today and tomorrow, empty remains empty")
    session=WVPresenceSession("123e4567-e89b-12d3-a456-426655440000")
    Assert(session="123e4567e89b12d3a456426655440000","random UUID normalized only")
    Assert(WVPresenceSession("invalid")="","bad session denied")
    presence=WVPresenceRequest(state,"kids",session,"check")
    Assert(presence.version=state.revision and presence.profile="kids" and presence.session=session and presence.action="check","advisory presence check")
    Assert(WVPresenceRequest(state,"kids",session,"claim").action="claim","explicit claim contract")
    Assert(WVPresenceRequest(state,"kids",session,"heartbeat").action="heartbeat","heartbeat contract")
    Assert(WVPresenceRequest(state,"kids",session,"release").action="release","exact release contract")
    Assert(WVPresenceRequest(state,"kids",session,"override")=invalid,"no synthetic override endpoint")
    Assert(WVPresenceRequest(state,"bad profile",session,"claim")=invalid,"invalid profile presence denied")
    sports=WVSportCategories([{id:"football",name:"FÚTEBOL",cat_key:"real-key",count:14},{id:"espn",name:"ESPN HD",count:2},{id:"movie",name:"Filmes"},{id:"bad",name:"Sport Adulto",adult:true},{id:"nba",name:"NBA",count:9},{id:"football",name:"FUTEBOL"}])
    Assert(sports.Count()=3 and sports[0].id="football" and sports[0].cat_key="real-key" and sports[0].count=14 and sports[2].id="nba","authorized sports category taxonomy, accent fold, stable IDs, count and distinct rows")
    Assert(WVSportCategories([{id:"drama",name:"Drama"}]).Count()=0,"no sports categories remains empty")
    Assert(WVSportCategory({id:"",name:"ESPN"})=false,"no blanket sports query")
    sportReq=WVBrowseRequest(token,state,"live",sports[0],0)
    Assert(sportReq.body.category="football" and sportReq.body.cat_key="real-key" and sportReq.body.parental_filter and sportReq.body.kind="live","sports uses actual live category filter and parental controls")
    home=WVHomeRequest(token,state,"movie")
    Assert(home.endpoint="catalog/home" and home.body.kind="movie" and home.body.parental_filter and home.body.version=state.revision,"authorized family Home request")
    Assert(WVHomeRequest(token,state,"live")=invalid,"no live content on cinematic Home")
    homeRows=[{kind:"movie",id:"1",name:"Primeiro",poster_url:"https://image.tmdb.org/t/p/w342/a.jpg"},{kind:"movie",id:"2",name:"Segundo"},{kind:"live",id:"3",name:"Canal"},{kind:"movie",id:"4",name:"Adulto",adult:true},{kind:"movie",id:"5",name:"Terceiro"}]
    plan=WVHomePlan({version:state.revision,items:homeRows,shelves:{top:["2","3","4","5","2","1"],hero_candidates:["4","3","1"]}},state,"movie")
    Assert(plan.top.Count()=3 and plan.top[0].id="2" and plan.top[1].id="5" and plan.top[2].id="1","server shelf order only real family titles, no live, distinct")
    Assert(plan.hero.id="1" and plan.hero.artwork<>"","actual server hero with trusted artwork")
    empty=WVHomePlan({version:state.revision,items:homeRows,shelves:{top:[],hero_candidates:[]}},state,"movie")
    Assert(empty.top.Count()=0 and empty.hero=invalid,"no fake ranks or hero")
    Assert(WVHomePlan({version:"wrong",items:homeRows,shelves:{top:["1"]}},state,"movie")=invalid,"revision fence for Home")
    ' ---- Paridade nativos (fixtures sintéticas) ----
    login = WVProviderLoginRequest(token, " 1234 ", " usuario-teste ", "senha-teste")
    Assert(login.endpoint = "provider/connect" and login.body.provider = "1234" and login.body.username = "usuario-teste" and login.body.output = "m3u8", "provider code login request")
    Assert(WVProviderLoginRequest(token, "", "u", "p") = invalid, "empty provider code denied")
    Assert(WVProviderLoginRequest(token, "1234", "u", "") = invalid, "empty password denied")
    Assert(WVLoginOutcome(502, "upstream_406", "failed").preservePassword, "406 preserves password")
    Assert(WVLoginOutcome(401, "unauthorized", "failed").clearPassword, "credential refusal clears password")
    Assert(WVLoginOutcome(403, "", "screen_limit").kind = "license", "screen limit is license outcome")
    Assert(WVLoginOutcome(429, "upstream_429", "").kind = "rate", "429 outcome")
    Assert(WVImportStageLabel("downloading") <> "" and WVCauseLabel("upstream_406") <> "", "stage and cause labels")
    Assert(WVGrantValid("grant-fixture-1234567890", "rev", 2000, 1000), "valid parental grant window")
    Assert(not WVGrantValid("grant-fixture-1234567890", "rev", 900, 1000), "expired grant denied")
    state.catalog_mode = "xtream"
    state.revision = account
    adultRow = {kind:"movie",id:"77",category:"99",token:"adult-token",name:"Protegido",adult:true}
    Assert(WVPlayRequest(token,state,adultRow) = invalid, "adult play denied without grant")
    adultPlay = WVPlayRequest(token,state,adultRow,"grant-fixture")
    Assert(adultPlay.body.parental_grant = "grant-fixture" and not adultPlay.body.DoesExist("parental_filter"), "grant replaces family filter")
    familyPlay = WVPlayRequest(token,state,{kind:"movie",id:"1",category:"2",token:"t",adult:false})
    Assert(familyPlay.body.parental_filter = true and not familyPlay.body.DoesExist("parental_grant"), "family filter default")
    details = WVDetailsRequest(token,state,{kind:"series",id:"11",category:"25",adult:false})
    Assert(details.endpoint = "msx/series/details" and details.body.id = "11", "series details endpoint")
    state.catalog_mode = "m3u"
    details = WVDetailsRequest(token,state,{kind:"movie",seq:42,adult:false})
    Assert(details.endpoint = "movie/details" and details.body.seq = 42, "movie details endpoint")
    cleanDetails = WVDetailsClean({title:"Filme",overview:"Sinopse real",cast:[{name:"Atriz A"},{name:"Ator B"}],directors:["Diretora"],genres:["Drama"],year:"2024",rating:8.5,runtime_minutes:110,poster:"https://image.tmdb.org/t/p/w500/a.jpg",backdrop:"http://unsafe.invalid/b.jpg"}, {artwork:"",backdrop:""})
    Assert(cleanDetails.overview = "Sinopse real" and cleanDetails.cast = "Atriz A, Ator B" and cleanDetails.runtime = "110 min", "details synopsis cast runtime")
    Assert(cleanDetails.poster <> "" and cleanDetails.backdrop = "", "details trusted artwork only")
    cloud2 = WVCloudSnapshot({account:account,records:[{kind:"profile",profile:"principal",updated_at:10,value:{name:"Principal",avatar:2}},{kind:"settings",profile:"principal",updated_at:11,value:{quality:"uhd",buffer:"stable",fit:"cover",timing:false,marathon:true,evil:"x"}}],conflicts:[]}, state)
    Assert(cloud2.profiles[0].avatar = 2 and cloud2.settings.value.quality = "uhd" and cloud2.settings.value.marathon, "profile avatar and settings snapshot")
    settingsChange = WVSettingsChange(state, cloud2, {quality:"auto",buffer:"fast",fit:"contain",timing:true,marathon:false})
    Assert(settingsChange.changes[0].kind = "settings" and settingsChange.changes[0].base_updated_at = 11, "settings versioned change")
    createProfile = WVProfileChange(state, cloud2, "kids2", " Crianças ", 3, false)
    Assert(createProfile.changes[0].value.name = "Crianças" and createProfile.changes[0].value.avatar = 3, "profile create change")
    Assert(WVProfileChange(state, cloud2, "principal", "Principal", 0, true) = invalid, "principal cannot be deleted")
    deleteProfile = WVProfileChange(state, cloud2, "principal", "Principal", 0, false)
    Assert(deleteProfile.changes[0].base_updated_at = 10, "profile edit carries base revision")
    lists = WVPlaylistsClean([{id:"a",name:"Principal",mode:"xtream",count:100,ready:true,selected:true,state:"ready"},{id:"",name:"bad"}])
    Assert(lists.Count() = 1 and lists[0].selected and lists[0].count = 100, "playlists clean")
    parental = WVParentalRequest(token, state, "unlock", "1234")
    Assert(parental.endpoint = "parental" and parental.body.version = state.revision, "parental unlock bound to revision")
    Assert(WVParentalRequest(token, state, "unlock", "12") = invalid, "short PIN denied")
    Assert(WVParentalRequest(token, state, "change", "1234", "5678").body.new_pin = "5678", "parental change PIN")
    Assert(WVZappingIndex(0, -1, 10) = 9 and WVZappingIndex(9, 1, 10) = 0 and WVZappingIndex(0, 1, 0) = -1, "zapping wraps")
    Assert(WVProgressPercent(30, 120) = 25 and WVProgressPercent(200, 120) = 100 and WVProgressPercent(1, 0) = 0, "progress percent bounds")
    warm = WVArtworkWarmPlan([{artwork:"https://a.invalid/1.jpg",backdrop:"https://a.invalid/2.jpg"},{artwork:"https://a.invalid/1.jpg"}], 10)
    Assert(warm.Count() = 2, "artwork warm dedupe")
    recent = WVSearchRecent(["acao","drama"], "Acao")
    Assert(recent.Count() = 2 and recent[0] = "Acao", "search recent dedupe")
    adultItems = WVSanitizeItems([{name:"Protegido",id:"9",adult:true}], "movie", true)
    Assert(adultItems.Count() = 1 and adultItems[0].adult, "adult item only when unlocked")
    Assert(WVSanitizeItems([{name:"Protegido",id:"9",adult:true}], "movie").Count() = 0, "adult item hidden by default")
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
