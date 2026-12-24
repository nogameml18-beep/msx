sub init()
    m.top.functionName = "runRequest"
end sub

function post(endpoint as String, body as Object) as Object
    allowed = ["register", "status", "catalog/vod-browse", "catalog/home", "catalog/summary", "catalog/page", "xtream/categories", "xtream/page", "catalog/play", "xtream/play", "catalog/episodes", "xtream/episodes", "xtream/resolve", "catalog/epg", "xtream/epg", "xtream/search"]
    if not containsEndpoint(allowed, endpoint) then return {code: 400}
    transfer = CreateObject("roUrlTransfer")
    port = CreateObject("roMessagePort")
    transfer.SetMessagePort(port)
    transfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    transfer.EnablePeerVerification(true)
    transfer.EnableHostVerification(true)
    transfer.SetUrl("https://tv.whovision.online/api/device/" + endpoint)
    transfer.AddHeader("Content-Type", "application/json")
    transfer.AddHeader("Accept", "application/json")
    transfer.RetainBodyOnError(true)
    if not transfer.AsyncPostFromString(FormatJson(body)) then return {code: 0}
    msg = wait(15000, port)
    if type(msg) <> "roUrlEvent"
        transfer.AsyncCancel()
        return {code: 0}
    end if
    code = msg.GetResponseCode()
    if code <> 200 then return {code: code}
    raw = msg.GetString()
    if len(raw) > 3000000 then return {code: 413}
    data = ParseJson(raw)
    if data = invalid then return {code: 502}
    return {code: code, data: data}
end function

function containsEndpoint(values as Object, value as String) as Boolean
    for each item in values
        if item = value then return true
    end for
    return false
end function

function failure(code as Integer) as Object
    message = "Não foi possível consultar o serviço. Tente novamente."
    if code = 401 then message = "Sessão inválida. Entre em contato com o suporte."
    if code = 403 then message = "Acesso não autorizado."
    if code = 409 then message = "Lista alterada. Atualize a conexão."
    if code = 429 then message = "Aguarde antes de repetir a consulta."
    if code = 423 then message = "Conteúdo protegido."
    if code = 503 then message = "Serviço temporariamente indisponível."
    return {ok: false, code: code, message: message}
end function

function cleanState(data as Object) as Object
    return {status: WVText(data.status), mac: WVText(data.mac), code: WVText(data.code), pairing_pin: WVText(data.pairing_pin), revision: WVText(data.revision), catalog_v3: data.catalog_v3 = true, catalog_mode: WVText(data.catalog_mode), catalog_state: WVText(data.catalog_state), playlist_detached: data.playlist_detached = true}
end function

function checkState(registry as Object, token as String) as Object
    response = post("status", WVStatusRequest(token))
    if response.code <> 200 then return failure(response.code)
    if not WVMap(response.data) then return failure(502)
    state = response.data
    ' Remote revocation is fail-closed. Never silently register a new device.
    if state.force_logout_at <> invalid
        return {ok: false, code: 403, message: "Sessão encerrada pelo serviço. Procure o suporte."}
    end if
    return {ok: true, state: cleanState(state)}
end function

sub runRequest()
    request = m.top.request
    action = WVText(request.action)
    registry = CreateObject("roRegistrySection","WhoVisionNativeRoku")
    token = registry.Read("installation_token")
    result = failure(400)
    if action = "connect" or action = "register" or action = "status"
        if not WVToken(token)
            if token <> ""
                result = {ok: false, code: 401, message: "Registro local inválido. Procure o suporte."}
            else if action = "register"
                registration = post("register", {})
                if registration.code = 200 and WVMap(registration.data) and WVToken(registration.data.token)
                    token = registration.data.token
                    if registry.Write("installation_token", token) and registry.Flush()
                        result = checkState(registry, token)
                    else
                        result = {ok: false, code: 500, message: "Não foi possível salvar o registro deste Roku."}
                    end if
                else
                    result = failure(registration.code)
                end if
            else
                result = {ok: true, state: {status: "unregistered"}}
            end if
        else
            result = checkState(registry, token)
        end if
    else if WVToken(token)
        ' The revision and authorization are refreshed before catalogue or play.
        gate = checkState(registry, token)
        if not gate.ok
            result = gate
        else if not WVReady(gate.state)
            result = {ok: false, code: 403, state: gate.state, message: "Aparelho ou lista não está ativo."}
        else if WVText(request.revision) <> gate.state.revision
            result = {ok: false, code: 409, state: gate.state, message: "A lista foi alterada. Atualize a conexão."}
        else if action = "home"
            result = loadHome(token,gate.state,WVText(request.kind))
        else if action = "browse"
            result = browse(token, gate.state, request)
        else if action = "guide"
            result = getGuide(token,gate.state,request.row)
        else if action = "day-guide"
            result = getDayGuide(token,gate.state,request.row)
        else if action = "search"
            result = searchCatalog(token,gate.state,request)
        else if action = "presence"
            result = presenceExchange(token,gate.state,request)
        else if action = "cloud"
            result = getCloud(token,gate.state)
        else if action = "favorite"
            result = setFavorite(token,gate.state,request)
        else if action = "progress"
            result = saveProgress(token,gate.state,request)
        else if action = "episodes"
            result = getEpisodes(token, gate.state, request.row)
        else if action = "play"
            result = authorize(token, gate.state, request.row)
        end if
    else
        result = failure(401)
    end if
    result.serial = request.serial
    result.action = action
    result.kind = WVText(request.kind)
    ' Never return the device's authentication token, provider credentials,
    ' upstream error body, or raw catalogue objects to the rendering thread.
    m.top.result = result
end sub

function browse(token as String, state as Object, request as Object) as Object
    kind = WVText(request.kind)
    cat = request.category
    if not WVMap(cat) then cat = {id: "", name: "Todos"}
    cursor = request.cursor
    if type(cursor) <> "Integer" and type(cursor) <> "roInt" then return failure(400)
    sports = kind = "sport"
    if sports then kind = "live"
    categories = []
    if kind = "live" and request.loadCategories = true
        categoryResult = liveCategories(token,state)
        if categoryResult.ok <> true then return categoryResult
        categories = categoryResult.categories
        if sports
            categories = WVSportCategories(categories)
            if categories.Count() = 0 then return {ok:true,state:state,items:[],categories:[],next:invalid}
            cat = categories[0]
        end if
    end if
    if sports and not WVSportCategory(cat) then return failure(400)
    req = WVBrowseRequest(token,state,kind,cat,cursor)
    if req = invalid then return failure(400)
    response = post(req.endpoint, req.body)
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) then return failure(502)
    if data.version <> state.revision or not WVArray(data.items) then return failure(409)
    if kind <> "live" and WVArray(data.categories)
        for each group in data.categories
            if not WVAdult(group) then categories.Push(WVSanitizeCategory(group))
        end for
    end if
    items = WVSanitizeItems(data.items,kind)
    return {ok: true, state: state, items: items, categories: categories, next: data.next, partial: data.partial_all = true}
end function

function liveCategories(token as String, state as Object) as Object
    query = WVCategoryRequest(token,state)
    cr = post(query.endpoint, query.body)
    if cr.code <> 200 then return failure(cr.code)
    categories=[]
    if state.catalog_mode = "m3u"
        if not WVMap(cr.data) or cr.data.version <> state.revision or not WVArray(cr.data.groups) then return failure(409)
        for each group in cr.data.groups
            if WVMap(group) and group.kind = "live"
                group.id = group.category
                group.name = group.category
                if not WVAdult(group) then categories.Push(WVSanitizeCategory(group))
            end if
        end for
    else if WVArray(cr.data)
        for each group in cr.data
            if not WVAdult(group) then categories.Push(WVSanitizeCategory(group))
        end for
    else
        return failure(502)
    end if
    return {ok:true,categories:categories}
end function

function authorize(token as String, state as Object, row as Object) as Object
    if state.catalog_mode = "xtream" and WVText(row.token) = ""
        row = refreshPlayable(token,state,row)
        if row = invalid then return failure(403)
    end if
    req = WVPlayRequest(token,state,row)
    if req = invalid then return failure(403)
    response = post(req.endpoint, req.body)
    if response.code = 400 and state.catalog_mode = "xtream"
        row = refreshPlayable(token,state,row)
        if row = invalid then return failure(400)
        req = WVPlayRequest(token,state,row)
        if req = invalid then return failure(403)
        response = post(req.endpoint, req.body)
    end if
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) or data.parental_adult = true then return failure(403)
    url = WVText(data.url)
    format = WVFormat(url)
    if format = "" then return {ok: false, code: 422, message: "Este Roku beta reproduz somente HLS e MP4 seguros (HTTPS)."}
    return {ok: true, state: state, url: url, format: format, title: WVText(row.name)}
end function

function refreshResolved(token as String,state as Object,row as Object) as Dynamic
    query = WVResolveRequest(token,state,row)
    if query = invalid then return invalid
    response = post(query.endpoint,query.body)
    if response.code <> 200 or not WVMap(response.data) or WVAdult(response.data) then return invalid
    if WVText(response.data.token) = "" or WVText(response.data.id) <> WVText(row.id) then return invalid
    row.token = response.data.token
    return row
end function

function getEpisodes(token as String,state as Object,series as Object) as Object
    req = WVEpisodesRequest(token,state,series)
    if req = invalid then return failure(403)
    response = post(req.endpoint,req.body)
    if response.code = 400 and state.catalog_mode = "xtream"
        series = refreshResolved(token,state,series)
        if series = invalid then return failure(400)
        req = WVEpisodesRequest(token,state,series)
        if req = invalid then return failure(403)
        response = post(req.endpoint,req.body)
    end if
    if response.code <> 200 then return failure(response.code)
    rows = WVSanitizeEpisodes(response.data,state,series)
    if rows = invalid then return failure(409)
    return {ok:true,state:state,episodes:rows}
end function

function refreshPlayable(token as String,state as Object,row as Object) as Dynamic
    if row.kind <> "episode" then return refreshResolved(token,state,row)
    ' Refresh an expired signed episode through the actual parent/episode
    ' reference. Do not construct a provider URL or use an arbitrary episode ID.
    series = {id:row.series_id,kind:"series",token:row.series_token,category:row.category,name:row.seriesName,group:row.group,adult:false}
    series = refreshResolved(token,state,series)
    if series = invalid then return invalid
    req = WVEpisodesRequest(token,state,series)
    if req = invalid then return invalid
    req.body.episode_id = row.id
    result = post(req.endpoint,req.body)
    if result.code <> 200 then return invalid
    rows = WVSanitizeEpisodes(result.data,state,series)
    if rows = invalid or rows.Count() <> 1 then return invalid
    if rows[0].id <> row.id then return invalid
    return rows[0]
end function

function getGuide(token as String,state as Object,row as Object) as Object
    req=WVGuideRequest(token,state,row)
    if req=invalid then return failure(403)
    response=post(req.endpoint,req.body)
    if response.code<>200 then return failure(response.code)
    now=CreateObject("roDateTime")
    window=WVGuideWindow(response.data,now.AsSeconds())
    result={ok:true,state:state,current:"",next:"",percent:0,times:""}
    if window.current<>invalid
        result.current=WVText(window.current.title)
        result.percent=window.percent
        result.times=programTime(window.current.start)+" – "+programTime(window.current.end)
    end if
    if window.next<>invalid then result.next=programTime(window.next.start)+" · "+WVText(window.next.title)
    return result
end function

function programTime(epoch as Dynamic) as String
    date=CreateObject("roDateTime")
    date.FromSeconds(epoch)
    date.ToLocalTime()
    return right("0"+date.GetHours().ToStr(),2)+":"+right("0"+date.GetMinutes().ToStr(),2)
end function

function cloudExchange(token as String,state as Object,body as Dynamic) as Object
    if not WVReady(state) or (not WVHex(state.revision,32) and not WVHex(state.revision,64)) then return failure(400)
    transfer=CreateObject("roUrlTransfer")
    port=CreateObject("roMessagePort")
    transfer.SetMessagePort(port)
    transfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    transfer.EnablePeerVerification(true)
    transfer.EnableHostVerification(true)
    transfer.SetUrl("https://tv.whovision.online/api/device/profile-cloud?version="+state.revision)
    transfer.AddHeader("Authorization","Bearer "+token)
    transfer.AddHeader("Accept","application/json")
    transfer.AddHeader("Content-Type","application/json")
    if body=invalid
        started=transfer.AsyncGetToString()
    else
        ' ifUrlTransfer.SetRequest overrides the default POST verb while
        ' AsyncPostFromString supplies the JSON body. Cloud accepts PUT/PATCH.
        transfer.SetRequest("PUT")
        started=transfer.AsyncPostFromString(FormatJson(body))
    end if
    if not started then return failure(0)
    response=wait(15000,port)
    if type(response)<>"roUrlEvent"
        transfer.AsyncCancel()
        return failure(0)
    end if
    code=response.GetResponseCode()
    if code<>200 then return failure(code)
    raw=response.GetString()
    if len(raw)>3000000 then return failure(413)
    cloud=WVCloudSnapshot(ParseJson(raw),state)
    if cloud=invalid then return failure(502)
    return {ok:true,state:state,cloud:cloud}
end function

function getCloud(token as String,state as Object) as Object
    return cloudExchange(token,state,invalid)
end function

function setFavorite(token as String,state as Object,request as Object) as Object
    if not WVMap(request.cloud) or not WVMap(request.row) then return failure(400)
    body=WVFavoriteChange(state,request.cloud,WVText(request.profile),request.row,request.desired)
    if body=invalid then return failure(403)
    result=cloudExchange(token,state,body)
    if result.ok and WVArray(result.cloud.conflicts) and result.cloud.conflicts.Count()>0
        result.message="Favorito atualizado em outro aparelho; consulte o estado atual."
    end if
    return result
end function


function saveProgress(token as String,state as Object,request as Object) as Object
    if not WVMap(request.cloud) or not WVMap(request.row) then return failure(400)
    body=WVProgressChange(state,request.cloud,WVText(request.profile),request.row,request.position,request.duration,request.completed)
    if body=invalid then return failure(403)
    return cloudExchange(token,state,body)
end function

function searchCatalog(token as String,state as Object,request as Object) as Object
    cursor=request.cursor
    budget=CreateObject("roTimespan")
    budget.Mark()
    for attempt=1 to 4
        req=WVSearchRequest(token,state,WVText(request.query),cursor)
        if req=invalid then return failure(400)
        response=post(req.endpoint,req.body)
        if response.code<>200 then return failure(response.code)
        data=response.data
        if not WVMap(data) or data.version<>state.revision or not WVArray(data.items) then return failure(409)
        items=WVSearchRows(data.items)
        cursor=data.next
        if items.Count()>0 or cursor=invalid or budget.TotalMilliseconds()>12000 then exit for
        ' Xtream scans one real category per request. Bound automatic work
        ' and retain the opaque cursor so the user can continue large lists.
    end for
    return {ok:true,state:state,items:items,next:cursor,categories:[],scanned:WVText(data.scanned)}
end function

function getDayGuide(token as String,state as Object,row as Object) as Object
    info=CreateObject("roDeviceInfo")
    zone=info.GetTimeZone()
    req=WVDayGuideRequest(token,state,row,zone)
    if req=invalid then return failure(403)
    date=CreateObject("roDateTime")
    req.body.offset_minutes=-date.GetTimeZoneOffset()
    response=post(req.endpoint,req.body)
    if response.code<>200 then return failure(response.code)
    now=CreateObject("roDateTime")
    days=WVGuideDays(response.data,now.AsSeconds())
    for each day in days
        for each program in day.programs
            program.time=programTime(program.start)+" – "+programTime(program.end)
        end for
    end for
    return {ok:true,state:state,days:days}
end function

function presenceExchange(token as String,state as Object,request as Object) as Object
    session=WVText(request.session)
    phase=WVText(request.phase)
    if session="" and phase="check"
        info=CreateObject("roDeviceInfo")
        session=WVPresenceSession(info.GetRandomUUID())
    end if
    body=WVPresenceRequest(state,WVText(request.profile),session,phase)
    if body=invalid then return failure(400)
    transfer=CreateObject("roUrlTransfer")
    port=CreateObject("roMessagePort")
    transfer.SetMessagePort(port)
    transfer.SetCertificatesFile("common:/certs/ca-bundle.crt")
    transfer.EnablePeerVerification(true)
    transfer.EnableHostVerification(true)
    transfer.SetUrl("https://tv.whovision.online/api/device/profile-cloud/presence")
    transfer.AddHeader("Authorization","Bearer "+token)
    transfer.AddHeader("Content-Type","application/json")
    transfer.AddHeader("Accept","application/json")
    if not transfer.AsyncPostFromString(FormatJson(body)) then return failure(0)
    msg=wait(10000,port)
    if type(msg)<>"roUrlEvent"
        transfer.AsyncCancel()
        return failure(0)
    end if
    code=msg.GetResponseCode()
    if code<>200 then return failure(code)
    data=ParseJson(msg.GetString())
    if not WVMap(data) then return failure(502)
    return {ok:true,profile:body.profile,session:body.session,phase:phase,revision:body.version,active:data.active=true,conflict:data.in_use=true or data.conflict=true}
end function

function loadHome(token as String,state as Object,kind as String) as Object
    query=WVHomeRequest(token,state,kind)
    if query=invalid then return failure(400)
    response=post(query.endpoint,query.body)
    if response.code<>200 then return failure(response.code)
    home=WVHomePlan(response.data,state,kind)
    if home=invalid then return failure(409)
    return {ok:true,state:state,home:home}
end function
