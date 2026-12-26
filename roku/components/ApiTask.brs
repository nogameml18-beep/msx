sub init()
    m.top.functionName = "runRequest"
end sub

function post(endpoint as String, body as Object, timeoutMs = 15000 as Integer) as Object
    allowed = ["register", "status", "provider/connect", "provider/status", "catalog/vod-browse", "catalog/home", "catalog/summary", "catalog/page", "xtream/categories", "xtream/page", "catalog/play", "xtream/play", "catalog/episodes", "xtream/episodes", "xtream/resolve", "catalog/epg", "xtream/epg", "xtream/search", "movie/details", "msx/series/details", "playlists", "playlists/select", "playlists/refresh", "playlists/refresh-status", "playlists/detach", "parental"]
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
    msg = wait(timeoutMs, port)
    if type(msg) <> "roUrlEvent"
        transfer.AsyncCancel()
        return {code: 0}
    end if
    code = msg.GetResponseCode()
    raw = msg.GetString()
    if len(raw) > 3000000 then return {code: 413}
    data = ParseJson(raw)
    if code = 200 or code = 202
        if data = invalid then return {code: 502}
        return {code: code, data: data}
    end if
    ' Whitelisted, bounded failure fields only: stage/cause for the UI,
    ' never the raw upstream body, URL or credential.
    result = {code: code}
    if WVMap(data)
        result.error_code = left(WVText(data.error_code), 60)
        result.state_name = left(WVText(data.state), 40)
        message = WVText(data.message)
        if message = "" then message = WVText(data.error)
        result.server_message = left(message, 240)
        if type(data.retry_after_seconds) = "Integer" or type(data.retry_after_seconds) = "roInt" then result.retry_after = data.retry_after_seconds
    end if
    return result
end function

function containsEndpoint(values as Object, value as String) as Boolean
    for each item in values
        if item = value then return true
    end for
    return false
end function

function failure(code as Integer, response = invalid as Dynamic) as Object
    message = "Não foi possível consultar o serviço. Tente novamente."
    if code = 401 then message = "Sessão inválida. Entre em contato com o suporte."
    if code = 403 then message = "Acesso não autorizado."
    if code = 409 then message = "Lista alterada. Atualize a conexão."
    if code = 429 then message = "Aguarde antes de repetir a consulta."
    if code = 423 then message = "Conteúdo protegido."
    if code = 503 then message = "Serviço temporariamente indisponível."
    result = {ok: false, code: code, message: message}
    if WVMap(response)
        if WVText(response.error_code) <> ""
            result.error_code = response.error_code
            cause = WVCauseLabel(response.error_code)
            if cause <> "" then result.message = cause
        end if
        if WVText(response.state_name) <> "" then result.state_name = response.state_name
        if WVText(response.server_message) <> "" and WVText(response.error_code) = "" then result.message = response.server_message
        if response.retry_after <> invalid then result.retry_after = response.retry_after
    end if
    return result
end function

function storedGrant(registry as Object, state as Object) as String
    grant = registry.Read("parental_grant")
    if grant = invalid then return ""
    revision = registry.Read("parental_revision")
    expiresText = registry.Read("parental_expires")
    if revision <> state.revision or expiresText = invalid then return ""
    now = CreateObject("roDateTime").AsSeconds()
    if not WVGrantValid(grant, state.revision, expiresText.ToInt(), now) then return ""
    return grant
end function

sub clearGrant(registry as Object)
    registry.Delete("parental_grant")
    registry.Delete("parental_revision")
    registry.Delete("parental_expires")
    registry.Flush()
end sub

function cleanState(data as Object) as Object
    return {status: WVText(data.status), mac: WVText(data.mac), code: WVText(data.code), pairing_pin: WVText(data.pairing_pin), revision: WVText(data.revision), catalog_v3: data.catalog_v3 = true, catalog_mode: WVText(data.catalog_mode), catalog_state: WVText(data.catalog_state), playlist_detached: data.playlist_detached = true, playlist_id: WVText(data.playlist_id), provider_login: data.provider_login = true}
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
    if token = invalid then token = ""
    result = failure(400)
    if action = "login"
        result = providerLogin(registry, token, request)
    else if action = "connect" or action = "register" or action = "status"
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
                    result = failure(registration.code, registration)
                end if
            else
                result = {ok: true, state: {status: "unregistered"}}
            end if
        else
            result = checkState(registry, token)
        end if
        if result.ok and WVMap(result.state) and WVReady(result.state)
            result.parental_unlocked = storedGrant(registry, result.state) <> ""
        end if
    else if WVToken(token)
        gate = checkState(registry, token)
        if not gate.ok
            result = gate
        else if action = "parental"
            result = parentalAction(registry, token, gate.state, request)
        else if action = "playlists" or action = "playlist-select" or action = "playlist-detach"
            if gate.state.status <> "active"
                result = {ok: false, code: 403, state: gate.state, message: "Aparelho sem licença ativa."}
            else if action = "playlists"
                result = listPlaylists(token, gate.state)
            else if action = "playlist-select"
                result = selectPlaylist(token, gate.state, request)
            else
                result = detachPlaylist(registry, token, gate.state)
            end if
        else if not WVReady(gate.state)
            result = {ok: false, code: 403, state: gate.state, message: "Aparelho ou lista não está ativo."}
        else if WVText(request.revision) <> gate.state.revision and action <> "playlist-refresh"
            result = {ok: false, code: 409, state: gate.state, message: "A lista foi alterada. Atualize a conexão."}
        else
            grant = storedGrant(registry, gate.state)
            if action = "home"
                result = loadHome(token,gate.state,WVText(request.kind))
            else if action = "browse"
                result = browse(token, gate.state, request, grant)
            else if action = "guide"
                result = getGuide(token,gate.state,request.row,grant)
            else if action = "guide-grid"
                result = getGuideGrid(token,gate.state,request,grant)
            else if action = "day-guide"
                result = getDayGuide(token,gate.state,request.row,grant)
            else if action = "details"
                result = getDetails(token,gate.state,request.row,grant)
            else if action = "search"
                result = searchCatalog(token,gate.state,request,grant)
            else if action = "presence"
                result = presenceExchange(token,gate.state,request)
            else if action = "cloud"
                result = getCloud(token,gate.state,grant)
            else if action = "favorite"
                result = setFavorite(token,gate.state,request,grant)
            else if action = "progress"
                result = saveProgress(token,gate.state,request,grant)
            else if action = "profile-change"
                result = changeProfile(token,gate.state,request,grant)
            else if action = "settings-change"
                result = changeSettings(token,gate.state,request,grant)
            else if action = "playlist-refresh"
                result = refreshPlaylist(registry,token,gate.state,request)
            else if action = "episodes"
                result = getEpisodes(token, gate.state, request.row, grant)
            else if action = "play"
                result = authorize(token, gate.state, request.row, grant)
            end if
            if result.ok then result.parental_unlocked = grant <> ""
        end if
    else
        result = failure(401)
    end if
    result.serial = request.serial
    result.action = action
    result.kind = WVText(request.kind)
    ' Never return the device token, parental grant, provider credentials,
    ' upstream error body, or raw catalogue objects to the rendering thread.
    m.top.result = result
end sub

function providerLogin(registry as Object, token as String, request as Object) as Object
    if not WVToken(token)
        if token <> "" then return {ok: false, code: 401, message: "Registro local inválido. Procure o suporte."}
        registration = post("register", {})
        if registration.code <> 200 or not WVMap(registration.data) or not WVToken(registration.data.token)
            return failure(registration.code, registration)
        end if
        token = registration.data.token
        if not registry.Write("installation_token", token) or not registry.Flush()
            return {ok: false, code: 500, message: "Não foi possível salvar o registro deste Roku."}
        end if
    end if
    query = WVProviderLoginRequest(token, WVText(request.provider), WVText(request.username), WVText(request.password))
    if query = invalid then return {ok: false, code: 400, message: "Informe código do provedor, usuário e senha."}
    response = post(query.endpoint, query.body, 45000)
    if response.code = 200 and WVMap(response.data) and response.data.state = "ready"
        return checkState(registry, token)
    end if
    if response.code = 202 and WVMap(response.data) and WVText(response.data.id) <> ""
        jobId = WVText(response.data.id)
        playlist = WVText(response.data.playlist)
        for attempt = 1 to 90
            sleep(2000)
            poll = post("provider/status", {token: token, id: jobId, playlist: playlist}, 10000)
            if poll.code = 200 and WVMap(poll.data)
                if poll.data.state = "ready" then return checkState(registry, token)
                if poll.data.state = "failed"
                    failed = failure(502, {error_code: WVText(poll.data.error_code), server_message: WVText(poll.data.message)})
                    failed.login = WVLoginOutcome(502, WVText(poll.data.error_code), "failed")
                    failed.stage = "failed"
                    return failed
                end if
            else if poll.code = 429
                sleep(5000)
            end if
        end for
        pending = {ok: false, code: 409, message: "A importação ainda está em andamento. Seus dados foram mantidos; tente novamente sem redigitar.", stage: "importing"}
        pending.login = WVLoginOutcome(409, "", "importing")
        return pending
    end if
    failed = failure(response.code, response)
    failed.login = WVLoginOutcome(response.code, WVText(response.error_code), WVText(response.state_name))
    failed.stage = WVText(response.state_name)
    return failed
end function

function parentalAction(registry as Object, token as String, state as Object, request as Object) as Object
    query = WVParentalRequest(token, state, WVText(request.phase), WVText(request.pin), WVText(request.new_pin))
    if query = invalid then return {ok: false, code: 400, message: "PIN deve ter 4 dígitos."}
    response = post(query.endpoint, query.body)
    if response.code <> 200 or not WVMap(response.data) then return failure(response.code, response)
    data = response.data
    unlocked = false
    if WVText(request.phase) = "unlock" and WVText(data.grant) <> ""
        expiresIn = 3600
        if type(data.expires_in) = "Integer" or type(data.expires_in) = "roInt" then expiresIn = data.expires_in
        expires = CreateObject("roDateTime").AsSeconds() + expiresIn
        registry.Write("parental_grant", WVText(data.grant))
        registry.Write("parental_revision", state.revision)
        registry.Write("parental_expires", expires.ToStr())
        registry.Flush()
        unlocked = true
    else if WVText(request.phase) <> "status"
        clearGrant(registry)
    else
        unlocked = storedGrant(registry, state) <> ""
    end if
    return {ok: true, state: state, parental: {configured: data.configured = true, enabled: data.enabled = true, unlocked: unlocked}, parental_unlocked: unlocked}
end function

function listPlaylists(token as String, state as Object) as Object
    response = post("playlists", {token: token})
    if response.code <> 200 then return failure(response.code, response)
    return {ok: true, state: state, playlists: WVPlaylistsClean(response.data)}
end function

function selectPlaylist(token as String, state as Object, request as Object) as Object
    if WVText(request.playlist) = "" then return failure(400)
    response = post("playlists/select", {token: token, playlist: WVText(request.playlist)})
    if response.code <> 200 then return failure(response.code, response)
    fresh = checkState(CreateObject("roRegistrySection","WhoVisionNativeRoku"), token)
    if not fresh.ok then return fresh
    return {ok: true, state: fresh.state, playlists: WVPlaylistsClean(response.data)}
end function

function detachPlaylist(registry as Object, token as String, state as Object) as Object
    response = post("playlists/detach", {token: token})
    if response.code <> 200 then return failure(response.code, response)
    clearGrant(registry)
    return checkState(registry, token)
end function

function refreshPlaylist(registry as Object, token as String, state as Object, request as Object) as Object
    body = {token: token}
    if WVText(request.playlist) <> "" then body.playlist = WVText(request.playlist)
    if WVText(request.revision) <> "" then body.revision = WVText(request.revision)
    response = post("playlists/refresh", body, 30000)
    if response.code <> 200 then return failure(response.code, response)
    data = response.data
    if WVMap(data) and data.state = "ready"
        fresh = checkState(registry, token)
        if fresh.ok then fresh.stage = "ready"
        return fresh
    end if
    if WVMap(data) and WVText(data.id) <> ""
        for attempt = 1 to 60
            sleep(2000)
            poll = post("playlists/refresh-status", {token: token, playlist: WVText(request.playlist), id: WVText(data.id)}, 10000)
            if poll.code = 200 and WVMap(poll.data)
                if poll.data.state = "ready"
                    fresh = checkState(registry, token)
                    if fresh.ok then fresh.stage = "ready"
                    return fresh
                end if
                if poll.data.state = "failed"
                    return {ok: false, code: 502, state: state, stage: "failed", message: "A atualização da lista falhou na importação. A lista atual foi preservada; tente novamente."}
                end if
            end if
        end for
        return {ok: false, code: 409, state: state, stage: "importing", message: "A atualização ainda está em andamento (etapa: importação). A lista atual continua disponível."}
    end if
    fresh = checkState(registry, token)
    if fresh.ok then fresh.stage = "ready"
    return fresh
end function

function getDetails(token as String, state as Object, row as Object, grant as String) as Object
    query = WVDetailsRequest(token, state, row, grant)
    if query = invalid then return failure(403)
    response = post(query.endpoint, query.body, 12000)
    if response.code <> 200 then return failure(response.code, response)
    details = WVDetailsClean(response.data, row)
    if details = invalid then return failure(502)
    return {ok: true, state: state, details: details}
end function

function getGuideGrid(token as String, state as Object, request as Object, grant as String) as Object
    rows = []
    if not WVArray(request.rows) then return failure(400)
    now = CreateObject("roDateTime").AsSeconds()
    for each row in request.rows
        if rows.Count() >= 12 then exit for
        entry = {name: WVText(row.name), current: "", next: "", percent: 0, times: ""}
        query = WVGuideRequest(token, state, row, grant)
        if query <> invalid
            response = post(query.endpoint, query.body, 8000)
            if response.code = 200
                window = WVGuideWindow(response.data, now)
                if window.current <> invalid
                    entry.current = WVText(window.current.title)
                    entry.percent = window.percent
                    entry.times = programTime(window.current.start) + " – " + programTime(window.current.end)
                end if
                if window.next <> invalid then entry.next = programTime(window.next.start) + " · " + WVText(window.next.title)
            end if
        end if
        rows.Push(entry)
    end for
    return {ok: true, state: state, guide_rows: rows}
end function

function browse(token as String, state as Object, request as Object, grant as String) as Object
    kind = WVText(request.kind)
    cat = request.category
    if not WVMap(cat) then cat = {id: "", name: "Todos"}
    cursor = request.cursor
    if type(cursor) <> "Integer" and type(cursor) <> "roInt" then return failure(400)
    sports = kind = "sport"
    if sports then kind = "live"
    categories = []
    if kind = "live" and request.loadCategories = true
        categoryResult = liveCategories(token,state,grant)
        if categoryResult.ok <> true then return categoryResult
        categories = categoryResult.categories
        if sports
            categories = WVSportCategories(categories)
            if categories.Count() = 0 then return {ok:true,state:state,items:[],categories:[],next:invalid}
            cat = categories[0]
        end if
    end if
    if sports and not WVSportCategory(cat) then return failure(400)
    req = WVBrowseRequest(token,state,kind,cat,cursor,grant)
    if req = invalid then return failure(400)
    response = post(req.endpoint, req.body)
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) then return failure(502)
    if data.version <> state.revision or not WVArray(data.items) then return failure(409)
    if kind <> "live" and WVArray(data.categories)
        for each group in data.categories
            if grant <> "" or not WVAdult(group) then categories.Push(WVSanitizeCategory(group, grant <> ""))
        end for
    end if
    items = WVSanitizeItems(data.items,kind,grant <> "")
    return {ok: true, state: state, items: items, categories: categories, next: data.next, partial: data.partial_all = true}
end function

function liveCategories(token as String, state as Object, grant as String) as Object
    query = WVCategoryRequest(token,state,grant)
    cr = post(query.endpoint, query.body)
    if cr.code <> 200 then return failure(cr.code)
    categories=[]
    if state.catalog_mode = "m3u"
        if not WVMap(cr.data) or cr.data.version <> state.revision or not WVArray(cr.data.groups) then return failure(409)
        for each group in cr.data.groups
            if WVMap(group) and group.kind = "live"
                group.id = group.category
                group.name = group.category
                if grant <> "" or not WVAdult(group) then categories.Push(WVSanitizeCategory(group, grant <> ""))
            end if
        end for
    else if WVArray(cr.data)
        for each group in cr.data
            if grant <> "" or not WVAdult(group) then categories.Push(WVSanitizeCategory(group, grant <> ""))
        end for
    else
        return failure(502)
    end if
    return {ok:true,categories:categories}
end function

function authorize(token as String, state as Object, row as Object, grant as String) as Object
    if state.catalog_mode = "xtream" and WVText(row.token) = ""
        row = refreshPlayable(token,state,row,grant)
        if row = invalid then return failure(403)
    end if
    req = WVPlayRequest(token,state,row,grant)
    if req = invalid then return failure(403)
    response = post(req.endpoint, req.body)
    if response.code = 400 and state.catalog_mode = "xtream"
        row = refreshPlayable(token,state,row,grant)
        if row = invalid then return failure(400)
        req = WVPlayRequest(token,state,row,grant)
        if req = invalid then return failure(403)
        response = post(req.endpoint, req.body)
    end if
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) or (data.parental_adult = true and grant = "") then return failure(403)
    url = WVText(data.url)
    format = WVFormat(url)
    if format = "" then return {ok: false, code: 422, message: "Este Roku beta reproduz somente HLS e MP4 seguros (HTTPS)."}
    return {ok: true, state: state, url: url, format: format, title: WVText(row.name)}
end function

function refreshResolved(token as String,state as Object,row as Object,grant as String) as Dynamic
    query = WVResolveRequest(token,state,row,grant)
    if query = invalid then return invalid
    response = post(query.endpoint,query.body)
    if response.code <> 200 or not WVMap(response.data) or (WVAdult(response.data) and grant = "") then return invalid
    if WVText(response.data.token) = "" or WVText(response.data.id) <> WVText(row.id) then return invalid
    row.token = response.data.token
    return row
end function

function getEpisodes(token as String,state as Object,series as Object,grant as String) as Object
    req = WVEpisodesRequest(token,state,series,grant)
    if req = invalid then return failure(403)
    response = post(req.endpoint,req.body)
    if response.code = 400 and state.catalog_mode = "xtream"
        series = refreshResolved(token,state,series,grant)
        if series = invalid then return failure(400)
        req = WVEpisodesRequest(token,state,series,grant)
        if req = invalid then return failure(403)
        response = post(req.endpoint,req.body)
    end if
    if response.code <> 200 then return failure(response.code)
    rows = WVSanitizeEpisodes(response.data,state,series,grant <> "")
    if rows = invalid then return failure(409)
    return {ok:true,state:state,episodes:rows}
end function

function refreshPlayable(token as String,state as Object,row as Object,grant as String) as Dynamic
    if row.kind <> "episode" then return refreshResolved(token,state,row,grant)
    ' Refresh an expired signed episode through the actual parent/episode
    ' reference. Do not construct a provider URL or use an arbitrary episode ID.
    series = {id:row.series_id,kind:"series",token:row.series_token,category:row.category,name:row.seriesName,group:row.group,adult:false}
    series = refreshResolved(token,state,series,grant)
    if series = invalid then return invalid
    req = WVEpisodesRequest(token,state,series,grant)
    if req = invalid then return invalid
    req.body.episode_id = row.id
    result = post(req.endpoint,req.body)
    if result.code <> 200 then return invalid
    rows = WVSanitizeEpisodes(result.data,state,series,grant <> "")
    if rows = invalid or rows.Count() <> 1 then return invalid
    if rows[0].id <> row.id then return invalid
    return rows[0]
end function

function getGuide(token as String,state as Object,row as Object,grant as String) as Object
    req=WVGuideRequest(token,state,row,grant)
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

function cloudExchange(token as String,state as Object,body as Dynamic,grant = "" as String) as Object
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
    cloud=WVCloudSnapshot(ParseJson(raw),state,grant <> "")
    if cloud=invalid then return failure(502)
    return {ok:true,state:state,cloud:cloud}
end function

function getCloud(token as String,state as Object,grant as String) as Object
    return cloudExchange(token,state,invalid,grant)
end function

function setFavorite(token as String,state as Object,request as Object,grant as String) as Object
    if not WVMap(request.cloud) or not WVMap(request.row) then return failure(400)
    body=WVFavoriteChange(state,request.cloud,WVText(request.profile),request.row,request.desired,grant <> "")
    if body=invalid then return failure(403)
    result=cloudExchange(token,state,body,grant)
    if result.ok and WVArray(result.cloud.conflicts) and result.cloud.conflicts.Count()>0
        result.message="Favorito atualizado em outro aparelho; consulte o estado atual."
    end if
    return result
end function


function saveProgress(token as String,state as Object,request as Object,grant as String) as Object
    if not WVMap(request.cloud) or not WVMap(request.row) then return failure(400)
    body=WVProgressChange(state,request.cloud,WVText(request.profile),request.row,request.position,request.duration,request.completed,grant <> "")
    if body=invalid then return failure(403)
    return cloudExchange(token,state,body,grant)
end function

function changeProfile(token as String,state as Object,request as Object,grant as String) as Object
    if not WVMap(request.cloud) then return failure(400)
    avatar=0
    if type(request.avatar)="Integer" or type(request.avatar)="roInt" then avatar=request.avatar
    body=WVProfileChange(state,request.cloud,WVText(request.profile),WVText(request.name),avatar,request.remove=true)
    if body=invalid then return failure(400)
    return cloudExchange(token,state,body,grant)
end function

function changeSettings(token as String,state as Object,request as Object,grant as String) as Object
    if not WVMap(request.cloud) or not WVMap(request.settings) then return failure(400)
    body=WVSettingsChange(state,request.cloud,request.settings)
    if body=invalid then return failure(400)
    return cloudExchange(token,state,body,grant)
end function

function searchCatalog(token as String,state as Object,request as Object,grant as String) as Object
    cursor=request.cursor
    budget=CreateObject("roTimespan")
    budget.Mark()
    for attempt=1 to 4
        req=WVSearchRequest(token,state,WVText(request.query),cursor,grant)
        if req=invalid then return failure(400)
        response=post(req.endpoint,req.body)
        if response.code<>200 then return failure(response.code)
        data=response.data
        if not WVMap(data) or data.version<>state.revision or not WVArray(data.items) then return failure(409)
        items=WVSearchRows(data.items,grant <> "")
        cursor=data.next
        if items.Count()>0 or cursor=invalid or budget.TotalMilliseconds()>12000 then exit for
        ' Xtream scans one real category per request. Bound automatic work
        ' and retain the opaque cursor so the user can continue large lists.
    end for
    return {ok:true,state:state,items:items,next:cursor,categories:[],scanned:WVText(data.scanned)}
end function

function getDayGuide(token as String,state as Object,row as Object,grant as String) as Object
    info=CreateObject("roDeviceInfo")
    zone=info.GetTimeZone()
    req=WVDayGuideRequest(token,state,row,zone,grant)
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
