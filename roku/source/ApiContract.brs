' Pure, shared request rules. No authentication bypass or provider URL construction.
function WVText(value as Dynamic) as String
    if type(value) = "String" or type(value) = "roString" then return value
    if type(value) = "Integer" or type(value) = "roInt" or type(value) = "LongInteger" then return value.ToStr()
    return ""
end function

function WVMap(value as Dynamic) as Boolean
    return type(value) = "roAssociativeArray"
end function

function WVArray(value as Dynamic) as Boolean
    return type(value) = "roArray"
end function

function WVToken(value as Dynamic) as Boolean
    s = WVText(value)
    if len(s) <> 43 then return false
    valid = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
    for i = 1 to len(s)
        if instr(1, valid, mid(s, i, 1)) = 0 then return false
    end for
    return true
end function

function WVAdult(row as Dynamic) as Boolean
    if not WVMap(row) then return true
    if row.adult = true or row.parental_adult = true then return true
    name = lcase(WVText(row.name) + "|" + WVText(row.category_name) + "|" + WVText(row.group) + "|" + WVText(row.category))
    ' The backend's canonical marker is authoritative. Conservative label check
    ' is a secondary defense on older catalogues; the beta has no unlock UI.
    for each word in ["adulto", "adult", "xxx", "porn", "18+", "+18", "erótic", "erotic", "hot sex"]
        if instr(1, name, word) > 0 then return true
    end for
    return false
end function

function WVStatusRequest(token as String) as Object
    return {token: token, supports_v3: true, supports_xtream: true, entry_diagnostics: true, catalog: false}
end function

function WVReady(state as Dynamic) as Boolean
    if not WVMap(state) then return false
    if state.status <> "active" or state.catalog_v3 <> true or state.playlist_detached = true then return false
    if WVText(state.revision) = "" then return false
    return state.catalog_mode = "xtream" or state.catalog_mode = "m3u"
end function

function WVParentalBody(body as Object, grant as String) as Object
    ' Family filter by default; a server-issued, revision-bound grant is the
    ' only way adult rows are requested, exactly like MSX/Android.
    if grant <> ""
        body.parental_grant = grant
    else
        body.parental_filter = true
    end if
    return body
end function

function WVGrantValid(grant as String, revision as String, expires as Dynamic, now as Dynamic) as Boolean
    if len(grant) < 20 or len(grant) > 128 or revision = "" then return false
    if type(expires) <> "Integer" and type(expires) <> "roInt" and type(expires) <> "LongInteger" then return false
    if type(now) <> "Integer" and type(now) <> "roInt" and type(now) <> "LongInteger" then return false
    return expires > now
end function

function WVBrowseRequest(token as String, state as Object, kind as String, category as Object, cursor as Integer, grant = "" as String) as Object
    if not WVReady(state) or cursor < 0 then return invalid
    if kind <> "movie" and kind <> "series" and kind <> "live" then return invalid
    if WVAdult(category) and grant = "" then return invalid
    body = WVParentalBody({token: token, version: state.revision, kind: kind, artwork_thumbs: true, category_keys: true, limit: 36}, grant)
    id = WVText(category.id)
    if id <> ""
        body.category = id
        key = WVText(category.cat_key)
        if key <> "" then body.cat_key = key
    end if
    if kind = "live"
        body.after = cursor
        body.live_index = true
        endpoint = "catalog/page"
        if state.catalog_mode = "xtream" then endpoint = "xtream/page"
    else
        body.offset = cursor
        body.order = "az"
        endpoint = "catalog/vod-browse"
    end if
    return {endpoint: endpoint, body: body}
end function

function WVCategoryRequest(token as String, state as Object, grant = "" as String) as Object
    body = WVParentalBody({token: token, version: state.revision, kind: "live", category_keys: true}, grant)
    endpoint = "catalog/summary"
    if state.catalog_mode = "xtream" then endpoint = "xtream/categories"
    return {endpoint: endpoint, body: body}
end function

function WVTrustedArt(value as Dynamic) as String
    url = WVText(value)
    ' No private provider artwork, arbitrary tracking domains, or HTTP.
    if left(url, 26) = "/api/device/artwork-thumb/" then return "https://tv.whovision.online" + url
    sameOrigin = "https://tv.whovision.online/api/device/artwork-thumb/"
    if left(url, len(sameOrigin)) = sameOrigin then return url
    publicOrigin = "https://image.tmdb.org/t/p/"
    if left(url, len(publicOrigin)) = publicOrigin and instr(1,url,"?") = 0 then return url
    return ""
end function

function WVFormat(url as String) as String
    if left(url, 8) <> "https://" then return ""
    authority = mid(url,9)
    slash = instr(1,authority,"/")
    if slash = 0 then return ""
    authority = left(authority,slash-1)
    if authority = "" or instr(1,authority,"@") > 0 then return ""
    path = lcase(url)
    q = instr(1,path,"?")
    if q > 0 then path = left(path,q-1)
    if right(path,5) = ".m3u8" then return "hls"
    if right(path,4) = ".mp4" or right(path,4) = ".m4v" then return "mp4"
    return ""
end function

function WVPlayRequest(token as String, state as Object, row as Object, grant = "" as String) as Object
    if not WVReady(state) or (WVAdult(row) and grant = "") then return invalid
    if row.kind <> "movie" and row.kind <> "live" and row.kind <> "episode" then return invalid
    if row.kind = "episode" and WVText(row.series_id) = "" then return invalid
    body = WVParentalBody({token: token, version: state.revision, kind: row.kind}, grant)
    if state.catalog_mode = "xtream"
        if WVText(row.token) = "" or WVText(row.category) = "" then return invalid
        body.item_token = row.token
        body.category = WVText(row.category)
        if row.kind = "live" then body.live_output = "m3u8"
        return {endpoint: "xtream/play", body: body}
    end if
    if type(row.seq) <> "Integer" and type(row.seq) <> "roInt" then return invalid
    if row.seq < 1 then return invalid
    body.seq = row.seq
    return {endpoint: "catalog/play", body: body}
end function

function WVSanitizeCategory(row as Object, allowAdult = false as Boolean) as Object
    adult = WVAdult(row)
    return {id: WVText(row.id), name: WVText(row.name), cat_key: WVText(row.cat_key), count: row.count, adult: adult and allowAdult}
end function

function WVSanitizeItems(rows as Dynamic, kind as String, allowAdult = false as Boolean) as Object
    items = []
    if not WVArray(rows) then return items
    for each row in rows
        if WVMap(row) and (allowAdult or not WVAdult(row))
            title = WVText(row.name)
            if title <> ""
                logo = WVTrustedArt(row.poster_url)
                if logo = "" then logo = WVTrustedArt(row.thumb)
                if logo = "" then logo = WVTrustedArt(row.logo)
                backdrop = WVTrustedArt(row.backdrop_url)
                if backdrop = "" then backdrop = WVTrustedArt(row.backdrop_thumb)
                if backdrop = "" then backdrop = WVTrustedArt(row.backdrop)
                items.Push({name: title, kind: kind, adult: WVAdult(row), id: WVText(row.id), seq: row.seq, category: WVText(row.category), token: WVText(row.token), artwork: logo, backdrop: backdrop, year: WVText(row.year), category_name: WVText(row.category_name), group: WVText(row.group), plot: WVText(row.plot), rating: WVText(row.rating), duration: WVText(row.duration), genre: WVText(row.genre)})
            end if
        end if
        if items.Count() >= 36 then exit for
    end for
    return items
end function

function WVEpisodesRequest(token as String, state as Object, series as Object, grant = "" as String) as Object
    if not WVReady(state) or (WVAdult(series) and grant = "") or series.kind <> "series" then return invalid
    body = WVParentalBody({token:token,version:state.revision,artwork_thumbs:true}, grant)
    if state.catalog_mode = "xtream"
        if WVText(series.token) = "" or WVText(series.id) = "" or WVText(series.category) = "" then return invalid
        body.item_token = series.token
        return {endpoint:"xtream/episodes",body:body}
    end if
    if type(series.seq) <> "Integer" and type(series.seq) <> "roInt" then return invalid
    if series.seq < 1 then return invalid
    body.seq = series.seq
    return {endpoint:"catalog/episodes",body:body}
end function

function WVResolveRequest(token as String, state as Object, row as Object, grant = "" as String) as Object
    if not WVReady(state) or state.catalog_mode <> "xtream" or (WVAdult(row) and grant = "") then return invalid
    if row.kind <> "movie" and row.kind <> "live" and row.kind <> "series" then return invalid
    if WVText(row.id) = "" or WVText(row.category) = "" then return invalid
    return {endpoint:"xtream/resolve",body:WVParentalBody({token:token,version:state.revision,kind:row.kind,id:WVText(row.id),category:WVText(row.category)},grant)}
end function

function WVSanitizeEpisodes(data as Dynamic, state as Object, series as Object, allowAdult = false as Boolean) as Dynamic
    if not WVReady(state) or (WVAdult(series) and not allowAdult) or series.kind <> "series" then return invalid
    raw = data
    if state.catalog_mode = "m3u"
        if not WVMap(data) or data.version <> state.revision then return invalid
        raw = data.items
    end if
    if not WVArray(raw) then return invalid
    episodes = []
    seen = {}
    for each row in raw
        if allowAdult or not WVAdult(row)
            valid = true
            if state.catalog_mode = "xtream"
                valid = WVText(row.series_id) = WVText(series.id) and WVText(row.token) <> "" and WVText(row.id) <> ""
            else
                valid = row.version = state.revision and row.kind = "series" and (type(row.seq) = "Integer" or type(row.seq) = "roInt") and row.seq > 0
            end if
            if valid
                ident = WVText(row.id)
                if state.catalog_mode = "m3u" then ident = WVText(row.seq)
                if not seen.DoesExist(ident)
                    seen[ident] = true
                    season = WVText(row.season)
                    episode = WVText(row.episode)
                    title = WVText(row.name)
                    if season = "" then season = "Especiais"
                    if title = "" then title = "Episódio"
                    parentId = WVText(series.id)
                    if parentId = "" then parentId = WVText(series.seq)
                    episodes.Push({kind:"episode",adult:WVAdult(row),plot:WVText(row.plot),duration:WVText(row.duration),rating:WVText(row.rating),artwork:WVTrustedArt(row.thumb),id:ident,seq:row.seq,category:WVText(series.category),token:WVText(row.token),series_id:parentId,series_seq:series.seq,series_token:WVText(series.token),seriesName:WVText(series.name),group:WVText(series.group),season:season,episode:episode,name:title})
                end if
            end if
        end if
    end for
    return episodes
end function

function WVSeasonRows(episodes as Object) as Object
    groups = {}
    seasons = []
    for each row in episodes
        name = WVText(row.season)
        if not groups.DoesExist(name)
            groups[name] = []
            seasons.Push(name)
        end if
        groups[name].Push(row)
    end for
    return {seasons:seasons,groups:groups}
end function

function WVGuideRequest(token as String,state as Object,row as Object,grant = "" as String) as Object
    if not WVReady(state) or (WVAdult(row) and grant = "") or row.kind <> "live" then return invalid
    body = WVParentalBody({token:token,version:state.revision}, grant)
    if state.catalog_mode = "xtream"
        if WVText(row.id) = "" or WVText(row.category) = "" then return invalid
        body.id = WVText(row.id)
        body.category = WVText(row.category)
        return {endpoint:"xtream/epg",body:body}
    end if
    if type(row.seq) <> "Integer" and type(row.seq) <> "roInt" then return invalid
    if row.seq < 1 then return invalid
    body.seq = row.seq
    return {endpoint:"catalog/epg",body:body}
end function

function WVGuideWindow(rows as Dynamic,epoch as Dynamic) as Object
    result = {current:invalid,next:invalid,percent:0}
    if not WVArray(rows) then return result
    for each row in rows
        if WVMap(row) and WVText(row.title) <> ""
            startAt = row.start
            endAt = row.end
            if startAt <> invalid and endAt <> invalid and endAt > startAt
                if startAt <= epoch and epoch < endAt
                    result.current = row
                    result.percent = int(100*(epoch-startAt)/(endAt-startAt))
                else if startAt >= epoch
                    if result.next = invalid or startAt < result.next.start then result.next = row
                end if
            end if
        end if
    end for
    return result
end function

function WVHex(value as Dynamic,length as Integer) as Boolean
    text = WVText(value)
    if len(text) <> length then return false
    for i = 1 to len(text)
        if instr(1,"0123456789abcdef",mid(text,i,1)) = 0 then return false
    end for
    return true
end function

function WVProfileId(value as Dynamic) as Boolean
    text = WVText(value)
    if len(text) < 1 or len(text) > 60 then return false
    for i = 1 to len(text)
        if instr(1,"abcdefghijklmnopqrstuvwxyz0123456789_-",mid(text,i,1)) = 0 then return false
    end for
    return true
end function

function WVCloudReference(state as Object,row as Object,allowAdult = false as Boolean) as Dynamic
    if not WVReady(state) or (WVAdult(row) and not allowAdult) then return invalid
    if row.kind <> "movie" and row.kind <> "episode" and row.kind <> "series" and row.kind <> "live" then return invalid
    if state.catalog_mode = "xtream"
        ref = {kind:row.kind,id:WVText(row.id),category:WVText(row.category)}
        if ref.id = "" or ref.category = "" then return invalid
        if row.kind = "episode"
            if WVText(row.series_id) = "" then return invalid
            ref.series_id = WVText(row.series_id)
        end if
        return ref
    end if
    if type(row.seq) <> "Integer" and type(row.seq) <> "roInt" then return invalid
    if row.seq < 1 then return invalid
    return {kind:row.kind,seq:row.seq}
end function

function WVCloudSnapshot(data as Dynamic,state as Object,allowAdult = false as Boolean) as Dynamic
    if not WVReady(state) or not WVMap(data) then return invalid
    if not WVHex(data.account,32) or not WVArray(data.records) then return invalid
    profiles=[]
    records=[]
    settings=invalid
    principal=false
    for each record in data.records
        if WVMap(record) and WVProfileId(record.profile)
            if record.kind = "profile" and WVMap(record.value) and WVText(record.value.name) <> ""
                avatar=0
                if type(record.value.avatar)="Integer" or type(record.value.avatar)="roInt" then avatar=record.value.avatar
                profiles.Push({id:record.profile,name:WVText(record.value.name),avatar:avatar,updated_at:record.updated_at})
                if record.profile = "principal" then principal = true
            else if record.kind = "settings" and record.profile = "principal" and WVMap(record.value)
                settings={value:WVSettingsClean(record.value),updated_at:record.updated_at}
            else if (record.kind = "favorite" or record.kind = "progress") and WVMap(record.item) and record.item.version = state.revision and (allowAdult or not WVAdult(record.item)) and WVHex(record.key,64)
                row=record.item
                if WVCloudReference(state,row,allowAdult) <> invalid
                    art=WVTrustedArt(row.poster_url)
                    if art="" then art=WVTrustedArt(row.thumb)
                    if art="" then art=WVTrustedArt(row.logo)
                    clean={name:WVText(row.name),kind:WVText(row.kind),adult:WVAdult(row),id:WVText(row.id),seq:row.seq,category:WVText(row.category),series_id:WVText(row.series_id),group:WVText(row.group),artwork:art,category_name:WVText(row.category_name),year:WVText(row.year)}
                    records.Push({kind:record.kind,profile:record.profile,key:record.key,updated_at:record.updated_at,value:record.value,item:clean})
                end if
            end if
        end if
    end for
    if not principal then profiles.Unshift({id:"principal",name:"Principal",avatar:0,updated_at:invalid})
    return {account:data.account,profiles:profiles,records:records,settings:settings,conflicts:data.conflicts}
end function

function WVSameRef(state as Object,a as Object,b as Object,allowAdult = false as Boolean) as Boolean
    leftRef=WVCloudReference(state,a,allowAdult)
    rightRef=WVCloudReference(state,b,allowAdult)
    if leftRef=invalid or rightRef=invalid or leftRef.kind<>rightRef.kind then return false
    if state.catalog_mode="m3u" then return leftRef.seq=rightRef.seq
    return leftRef.id=rightRef.id and leftRef.category=rightRef.category and leftRef.series_id=rightRef.series_id
end function

function WVCloudRecord(state as Object,cloud as Object,profile as String,kind as String,row as Object,allowAdult = false as Boolean) as Dynamic
    if not WVArray(cloud.records) then return invalid
    for each record in cloud.records
        if record.profile=profile and record.kind=kind and WVSameRef(state,record.item,row,allowAdult) then return record
    end for
    return invalid
end function

function WVFavoriteChange(state as Object,cloud as Object,profile as String,row as Object,desired as Boolean,allowAdult = false as Boolean) as Dynamic
    if not WVReady(state) or not WVHex(cloud.account,32) or not WVProfileId(profile) then return invalid
    allowed=false
    if WVArray(cloud.profiles)
        for each p in cloud.profiles
            if p.id=profile then allowed=true
        end for
    end if
    if not allowed then return invalid
    ref=WVCloudReference(state,row,allowAdult)
    if ref=invalid or (row.kind<>"movie" and row.kind<>"live" and row.kind<>"series" and row.kind<>"episode") then return invalid
    change={kind:"favorite",profile:profile,key:"",value:desired,base_updated_at:invalid,item:ref}
    record=WVCloudRecord(state,cloud,profile,"favorite",row,allowAdult)
    if record<>invalid
        change.key=record.key
        change.base_updated_at=record.updated_at
    end if
    return {version:state.revision,account:cloud.account,changes:[change]}
end function

function WVProgressChange(state as Object,cloud as Object,profile as String,row as Object,playPosition as Dynamic,dur as Dynamic,completed as Boolean,allowAdult = false as Boolean) as Dynamic
    if not WVReady(state) or not WVHex(cloud.account,32) or not WVProfileId(profile) then return invalid
    if row.kind<>"movie" and row.kind<>"episode" then return invalid
    if type(playPosition)<>"Integer" and type(playPosition)<>"Float" and type(playPosition)<>"Double" and type(playPosition)<>"roInt" and type(playPosition)<>"roFloat" and type(playPosition)<>"roDouble" and type(playPosition)<>"LongInteger" and type(playPosition)<>"roLongInteger" then return invalid
    if type(dur)<>"Integer" and type(dur)<>"Float" and type(dur)<>"Double" and type(dur)<>"roInt" and type(dur)<>"roFloat" and type(dur)<>"roDouble" and type(dur)<>"LongInteger" and type(dur)<>"roLongInteger" then return invalid
    if playPosition<0 or dur<=0 or playPosition>dur or dur>432000 then return invalid
    allowed=false
    if WVArray(cloud.profiles)
        for each p in cloud.profiles
            if p.id=profile then allowed=true
        end for
    end if
    if not allowed then return invalid
    ref=WVCloudReference(state,row,allowAdult)
    if ref=invalid then return invalid
    change={kind:"progress",profile:profile,key:"",value:{position:playPosition,duration:dur,completed:completed},base_updated_at:invalid,item:ref}
    record=WVCloudRecord(state,cloud,profile,"progress",row,allowAdult)
    if record<>invalid
        change.key=record.key
        change.base_updated_at=record.updated_at
    end if
    return {version:state.revision,account:cloud.account,changes:[change]}
end function

function WVSearchRequest(token as String,state as Object,query as String,cursor as Dynamic,grant = "" as String) as Dynamic
    if not WVReady(state) then return invalid
    term=query.Trim()
    if len(term)<1 or len(term)>180 then return invalid
    body=WVParentalBody({token:token,version:state.revision,query:term,limit:36,artwork_thumbs:true},grant)
    if state.catalog_mode="xtream"
        if cursor<>invalid
            if not WVMap(cursor) then return invalid
            if cursor.kind=invalid or cursor.category=invalid or cursor.offset=invalid then return invalid
            if cursor.kind<0 or cursor.kind>2 or cursor.category<0 or cursor.offset<0 then return invalid
            body.cursor={kind:cursor.kind,category:cursor.category,offset:cursor.offset}
        end if
        return {endpoint:"xtream/search",body:body}
    end if
    if cursor=invalid then cursor=0
    if type(cursor)<>"Integer" and type(cursor)<>"roInt" then return invalid
    if cursor<0 then return invalid
    body.after=cursor
    return {endpoint:"catalog/page",body:body}
end function

function WVSearchRows(rows as Dynamic,allowAdult = false as Boolean) as Object
    results=[]
    if not WVArray(rows) then return results
    for each row in rows
        if WVMap(row) and (allowAdult or not WVAdult(row))
            kind=WVText(row.kind)
            if kind="live" or kind="movie" or kind="series"
                items=WVSanitizeItems([row],kind,allowAdult)
                if items.Count()>0 then results.Push(items[0])
            end if
        end if
        if results.Count()>=36 then exit for
    end for
    return results
end function

function WVDayGuideRequest(token as String,state as Object,row as Object,zone as String,grant = "" as String) as Dynamic
    req=WVGuideRequest(token,state,row,grant)
    if req=invalid then return invalid
    req.body.day=true
    req.body.days=2
    if len(zone)>0 and len(zone)<=80 then req.body.timezone=zone
    return req
end function

function WVGuideDays(data as Dynamic,epoch as Dynamic) as Object
    result=[]
    if not WVMap(data) then return result
    days=data.days
    if not WVArray(days) then days=[data]
    for each day in days
        if WVMap(day) and WVArray(day.programs)
            rows=[]
            for each program in day.programs
                if WVMap(program) and WVText(program.title)<>""
                    if program.start<>invalid and program.end<>invalid and program.end>program.start
                        rows.Push({title:WVText(program.title),start:program.start,end:program.end,current:program.start<=epoch and epoch<program.end})
                    end if
                end if
            end for
            result.Push({date:WVText(day.date),status:WVText(day.status),programs:rows})
        end if
        if result.Count()>=2 then exit for
    end for
    return result
end function

function WVPresenceSession(uuid as String) as String
    value=""
    for i=1 to len(uuid)
        c=lcase(mid(uuid,i,1))
        if c<>"-" then value=value+c
    end for
    if WVHex(value,32) then return value
    return ""
end function

function WVPresenceRequest(state as Object,profile as String,session as String,action as String) as Dynamic
    if not WVReady(state) or not WVProfileId(profile) or not WVHex(session,32) then return invalid
    if not WVHex(state.revision,32) and not WVHex(state.revision,64) then return invalid
    if action<>"check" and action<>"claim" and action<>"heartbeat" and action<>"release" then return invalid
    return {version:state.revision,profile:profile,session:session,action:action}
end function

function WVSportCategory(row as Dynamic) as Boolean
    if not WVMap(row) or WVAdult(row) then return false
    if WVText(row.id) = "" or WVText(row.name) = "" then return false
    name = WVText(row.name)
    for each pair in [["[áàâãäÁÀÂÃÄ]","a"],["[éèêëÉÈÊË]","e"],["[íìîïÍÌÎÏ]","i"],["[óòôõöÓÒÔÕÖ]","o"],["[úùûüÚÙÛÜ]","u"],["[çÇ]","c"]]
        rx = CreateObject("roRegex",pair[0],"")
        name = rx.ReplaceAll(name,pair[1])
    end for
    name = lcase(name)
    for each word in ["futebol","esport","sport","premiere","jogos","nba","espn","soccer"]
        if instr(1,name,word)>0 then return true
    end for
    return false
end function

function WVSportCategories(rows as Dynamic) as Object
    found=[]
    seen={}
    if not WVArray(rows) then return found
    for each row in rows
        if WVSportCategory(row)
            id=WVText(row.id)
            if not seen.DoesExist(id)
                seen[id]=true
                found.Push(WVSanitizeCategory(row))
            end if
        end if
    end for
    return found
end function

function WVHomeRequest(token as String,state as Object,kind as String) as Object
    if not WVReady(state) or (kind<>"movie" and kind<>"series") then return invalid
    return {endpoint:"catalog/home",body:{token:token,version:state.revision,kind:kind,parental_filter:true,home_fast:true,artwork_thumbs:true}}
end function

function WVHomePlan(data as Dynamic,state as Object,kind as String) as Dynamic
    if not WVMap(data) then return invalid
    if data.version<>state.revision or not WVArray(data.items) or not WVMap(data.shelves) then return invalid
    if not WVArray(data.shelves.top) or not WVArray(data.shelves.hero_candidates) then return invalid
    rows={}
    for each row in data.items
        if WVMap(row) and row.kind=kind and not WVAdult(row)
            id=WVText(row.id)
            if id="" then id=WVText(row.seq)
            if id<>"" and not rows.DoesExist(id)
                sanitized=WVSanitizeItems([row],kind)
                if sanitized.Count()>0
                    item=sanitized[0]
                    item.backdrop=WVTrustedArt(row.backdrop_url)
                    if item.backdrop="" then item.backdrop=WVTrustedArt(row.backdrop_thumb)
                    rows[id]=item
                end if
            end if
        end if
    end for
    top=[]
    seen={}
    for each ref in data.shelves.top
        id=WVText(ref)
        if rows.DoesExist(id) and not seen.DoesExist(id)
            seen[id]=true
            top.Push(rows[id])
        end if
        if top.Count()>=10 then exit for
    end for
    hero=invalid
    for each ref in data.shelves.hero_candidates
        id=WVText(ref)
        if rows.DoesExist(id)
            candidate=rows[id]
            if candidate.artwork<>"" or candidate.backdrop<>""
                hero=candidate
                exit for
            end if
        end if
    end for
    return {top:top,hero:hero,refreshing:data.refreshing=true or data.hero_refreshing=true}
end function

' ---- Paridade nativos: login provedor, detalhes, perfis, listas, parental ----
function WVProviderLoginRequest(token as String, provider as String, username as String, password as String) as Dynamic
    if not WVToken(token) then return invalid
    code = provider.Trim()
    user = username.Trim()
    if len(code) < 1 or len(code) > 300 then return invalid
    if len(user) < 1 or len(user) > 200 then return invalid
    if len(password) < 1 or len(password) > 200 then return invalid
    return {endpoint: "provider/connect", body: {token: token, provider: code, username: user, password: password, output: "m3u8"}}
end function

function WVLoginOutcome(code as Integer, errorCode as String, stateName as String) as Object
    ' Preserve typed fields on provider/network failure (paridade #216);
    ' clear the password only when the credential itself was refused.
    credential = errorCode = "unauthorized" or errorCode = "upstream_401" or errorCode = "invalid_credentials"
    if code = 401 and errorCode = "" then credential = true
    kind = "provider"
    if credential then kind = "credential"
    if stateName = "expired" or stateName = "pending" or stateName = "blocked" or stateName = "screen_limit" then kind = "license"
    if code = 429 or errorCode = "upstream_429" or errorCode = "rate_limited" then kind = "rate"
    if stateName = "importing" then kind = "importing"
    return {kind: kind, preservePassword: not credential, clearPassword: credential}
end function

function WVImportStageLabel(stage as String) as String
    stageLabels = {queued: "Na fila de importação", connecting: "Conectando ao provedor", checking: "Conectando ao provedor", downloading: "Lendo a lista", processing: "Organizando o catálogo", indexing_live: "Organizando canais ao vivo", indexing_movies: "Organizando filmes", indexing_series: "Organizando séries", committing: "Finalizando o catálogo", finalizing: "Conferindo o catálogo", ready: "Lista pronta", failed: "Importação falhou", running: "Importando a lista", importing: "Importando a lista"}
    label = stageLabels[stage]
    if label = invalid then return "Importando a lista"
    return label
end function

function WVCauseLabel(errorCode as String) as String
    causeLabels = {upstream_406: "O provedor recusou a apresentação da requisição (HTTP 406). Tente novamente; seus dados foram mantidos.", upstream_401: "O provedor recusou usuário ou senha (HTTP 401).", unauthorized: "Usuário ou senha recusados pelo provedor.", upstream_403: "O provedor bloqueou o acesso (HTTP 403).", upstream_404: "Servidor do provedor não encontrado (HTTP 404).", upstream_429: "O provedor pediu para aguardar (HTTP 429).", upstream_5xx: "O servidor do provedor falhou (HTTP 5xx).", dns: "Não foi possível resolver o servidor do provedor (DNS).", ssl: "Falha de certificado/SSL no servidor do provedor.", connection: "Falha de conexão com o provedor.", timeout: "O provedor demorou demais para responder.", incomplete: "A resposta do provedor veio incompleta.", empty_catalog: "A lista retornou vazia.", catalog_shrink: "A nova lista veio muito menor que a atual e foi protegida.", account_inactive: "Conta do provedor inativa ou vencida.", api_unsupported: "A API do provedor não respondeu no formato esperado.", unsupported_encoding: "A lista veio em codificação não suportada.", invalid_source: "Endereço da lista inválido.", host_busy: "Servidor do provedor ocupado. Tente novamente.", provider_unavailable: "Provedor indisponível agora.", import_failed: "Não foi possível importar a lista."}
    label = causeLabels[errorCode]
    if label = invalid then return ""
    return label
end function

function WVDetailsRequest(token as String, state as Object, row as Object, grant = "" as String) as Dynamic
    if not WVReady(state) or (WVAdult(row) and grant = "") then return invalid
    if row.kind <> "movie" and row.kind <> "series" then return invalid
    body = WVParentalBody({token: token, version: state.revision}, grant)
    if state.catalog_mode = "xtream"
        if WVText(row.id) = "" or WVText(row.category) = "" then return invalid
        body.id = WVText(row.id)
        body.category = WVText(row.category)
    else
        if type(row.seq) <> "Integer" and type(row.seq) <> "roInt" then return invalid
        if row.seq < 1 then return invalid
        body.seq = row.seq
    end if
    endpoint = "movie/details"
    if row.kind = "series" then endpoint = "msx/series/details"
    return {endpoint: endpoint, body: body}
end function

function WVTextList(value as Dynamic, limit as Integer) as String
    parts = []
    if WVArray(value)
        for each entry in value
            name = ""
            if WVMap(entry) then name = WVText(entry.name)
            if name = "" then name = WVText(entry)
            if name <> "" then parts.Push(name)
            if parts.Count() >= limit then exit for
        end for
    else if WVText(value) <> ""
        return WVText(value)
    end if
    joined = ""
    for i = 0 to parts.Count() - 1
        if i > 0 then joined = joined + ", "
        joined = joined + parts[i]
    end for
    return joined
end function

function WVDetailsClean(data as Dynamic, row as Object) as Dynamic
    if not WVMap(data) then return invalid
    poster = WVTrustedArt(data.poster)
    if poster = "" then poster = WVText(row.artwork)
    backdrop = WVTrustedArt(data.backdrop)
    if backdrop = "" then backdrop = WVText(row.backdrop)
    overview = WVText(data.overview)
    if overview = "" then overview = WVText(data.plot)
    if overview = "" then overview = WVText(row.plot)
    rating = WVText(data.rating)
    runtime = WVText(data.runtime_minutes)
    if runtime <> "" then runtime = runtime + " min"
    if runtime = "" then runtime = WVText(row.duration)
    return {title: WVText(data.title), overview: overview, cast: WVTextList(data.cast, 12), directors: WVTextList(data.directors, 4), genres: WVTextList(data.genres, 6), year: WVText(data.year), rating: rating, runtime: runtime, certification: WVText(data.certification), poster: poster, backdrop: backdrop, seasons: WVText(data.seasons)}
end function

function WVSettingsClean(value as Dynamic) as Object
    clean = {quality: "auto", buffer: "normal", fit: "contain", timing: true, marathon: false}
    if not WVMap(value) then return clean
    if value.quality = "auto" or value.quality = "uhd" then clean.quality = value.quality
    if value.buffer = "fast" or value.buffer = "normal" or value.buffer = "stable" then clean.buffer = value.buffer
    if value.fit = "contain" or value.fit = "cover" then clean.fit = value.fit
    if value.timing = true or value.timing = false then clean.timing = value.timing
    if value.marathon = true or value.marathon = false then clean.marathon = value.marathon
    return clean
end function

function WVSettingsChange(state as Object, cloud as Object, settings as Object) as Dynamic
    if not WVReady(state) or not WVHex(cloud.account, 32) then return invalid
    clean = WVSettingsClean(settings)
    base = invalid
    if WVMap(cloud.settings) then base = cloud.settings.updated_at
    return {version: state.revision, account: cloud.account, changes: [{kind: "settings", profile: "principal", key: "", value: clean, base_updated_at: base}]}
end function

function WVProfileChange(state as Object, cloud as Object, profileId as String, name as String, avatar as Integer, remove as Boolean) as Dynamic
    if not WVReady(state) or not WVHex(cloud.account, 32) or not WVProfileId(profileId) then return invalid
    if remove and profileId = "principal" then return invalid
    existing = invalid
    if WVArray(cloud.profiles)
        for each profile in cloud.profiles
            if profile.id = profileId then existing = profile
        end for
    end if
    if remove and existing = invalid then return invalid
    trimmed = name.Trim()
    if not remove and (len(trimmed) < 1 or len(trimmed) > 24) then return invalid
    if avatar < 0 or avatar > 31 then return invalid
    base = invalid
    if existing <> invalid then base = existing.updated_at
    value = {name: trimmed, avatar: avatar}
    if remove then value = invalid
    return {version: state.revision, account: cloud.account, changes: [{kind: "profile", profile: profileId, key: "", value: value, base_updated_at: base}]}
end function

function WVPlaylistsClean(rows as Dynamic) as Object
    lists = []
    if not WVArray(rows) then return lists
    for each row in rows
        if WVMap(row) and WVText(row.id) <> "" and WVText(row.name) <> ""
            lists.Push({id: WVText(row.id), name: WVText(row.name), mode: WVText(row.mode), count: row.count, ready: row.ready = true, selected: row.selected = true, state: WVText(row.state)})
        end if
        if lists.Count() >= 24 then exit for
    end for
    return lists
end function

function WVParentalRequest(token as String, state as Object, action as String, pin as String, newPin = "" as String) as Dynamic
    if not WVToken(token) then return invalid
    if action <> "status" and action <> "setup" and action <> "unlock" and action <> "lock" and action <> "change" and action <> "enable" and action <> "disable" then return invalid
    body = {token: token, action: action}
    if action = "unlock" then body.version = state.revision
    if action <> "status" and action <> "lock"
        if len(pin) <> 4 then return invalid
        for i = 1 to 4
            if instr(1, "0123456789", mid(pin, i, 1)) = 0 then return invalid
        end for
        body.pin = pin
    end if
    if action = "change"
        if len(newPin) <> 4 then return invalid
        for i = 1 to 4
            if instr(1, "0123456789", mid(newPin, i, 1)) = 0 then return invalid
        end for
        body.new_pin = newPin
    end if
    return {endpoint: "parental", body: body}
end function

function WVZappingIndex(current as Integer, delta as Integer, count as Integer) as Integer
    if count < 1 then return -1
    index = current + delta
    if index < 0 then index = count - 1
    if index >= count then index = 0
    return index
end function

function WVProgressPercent(position as Dynamic, duration as Dynamic) as Integer
    if type(position) <> "Integer" and type(position) <> "Float" and type(position) <> "Double" and type(position) <> "roInt" then return 0
    if type(duration) <> "Integer" and type(duration) <> "Float" and type(duration) <> "Double" and type(duration) <> "roInt" then return 0
    if duration <= 0 or position <= 0 then return 0
    percent = int(100 * position / duration)
    if percent > 100 then percent = 100
    return percent
end function

function WVArtworkWarmPlan(items as Object, limit as Integer) as Object
    urls = []
    seen = {}
    if not WVArray(items) then return urls
    for each item in items
        if WVMap(item)
            for each candidate in [WVText(item.artwork), WVText(item.backdrop)]
                if candidate <> "" and not seen.DoesExist(candidate)
                    seen[candidate] = true
                    urls.Push(candidate)
                end if
            end for
        end if
        if urls.Count() >= limit then exit for
    end for
    return urls
end function

function WVSearchRecent(existing as Object, term as String) as Object
    recent = []
    clean = term.Trim()
    if clean <> "" then recent.Push(clean)
    if WVArray(existing)
        for each entry in existing
            value = WVText(entry)
            if value <> "" and lcase(value) <> lcase(clean) then recent.Push(value)
            if recent.Count() >= 8 then exit for
        end for
    end if
    return recent
end function
