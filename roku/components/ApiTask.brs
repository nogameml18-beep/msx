sub init()
    m.top.functionName = "runRequest"
end sub

function post(endpoint as String, body as Object) as Object
    allowed = ["register", "status", "catalog/vod-browse", "catalog/summary", "catalog/page", "xtream/categories", "xtream/page", "catalog/play", "xtream/play"]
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
        else if action = "browse"
            result = browse(token, gate.state, request)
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
    req = WVBrowseRequest(token,state,kind,cat,cursor)
    if req = invalid then return failure(400)
    response = post(req.endpoint, req.body)
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) then return failure(502)
    if data.version <> state.revision or not WVArray(data.items) then return failure(409)
    categories = []
    if kind = "live" and request.loadCategories = true
        query = WVCategoryRequest(token,state)
        cr = post(query.endpoint, query.body)
        if cr.code <> 200 then return failure(cr.code)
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
    else if WVArray(data.categories)
        for each group in data.categories
            if not WVAdult(group) then categories.Push(WVSanitizeCategory(group))
        end for
    end if
    items = WVSanitizeItems(data.items,kind)
    return {ok: true, state: state, items: items, categories: categories, next: data.next, partial: data.partial_all = true}
end function

function authorize(token as String, state as Object, row as Object) as Object
    req = WVPlayRequest(token,state,row)
    if req = invalid then return failure(403)
    response = post(req.endpoint, req.body)
    if response.code <> 200 then return failure(response.code)
    data = response.data
    if not WVMap(data) or data.parental_adult = true then return failure(403)
    url = WVText(data.url)
    format = WVFormat(url)
    if format = "" then return {ok: false, code: 422, message: "Este Roku beta reproduz somente HLS e MP4 seguros (HTTPS)."}
    return {ok: true, state: state, url: url, format: format, title: WVText(row.name)}
end function
