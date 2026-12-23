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

function WVBrowseRequest(token as String, state as Object, kind as String, category as Object, cursor as Integer) as Object
    if not WVReady(state) or cursor < 0 then return invalid
    if kind <> "movie" and kind <> "series" and kind <> "live" then return invalid
    if WVAdult(category) then return invalid
    body = {token: token, version: state.revision, kind: kind, parental_filter: true, artwork_thumbs: true, category_keys: true, limit: 36}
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

function WVCategoryRequest(token as String, state as Object) as Object
    body = {token: token, version: state.revision, kind: "live", parental_filter: true, category_keys: true}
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

function WVPlayRequest(token as String, state as Object, row as Object) as Object
    if not WVReady(state) or WVAdult(row) then return invalid
    if row.kind <> "movie" and row.kind <> "live" then return invalid
    body = {token: token, version: state.revision, kind: row.kind, parental_filter: true}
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

function WVSanitizeCategory(row as Object) as Object
    return {id: WVText(row.id), name: WVText(row.name), cat_key: WVText(row.cat_key), count: row.count, adult: false}
end function

function WVSanitizeItems(rows as Dynamic, kind as String) as Object
    items = []
    if not WVArray(rows) then return items
    for each row in rows
        if WVMap(row) and not WVAdult(row)
            title = WVText(row.name)
            if title <> ""
                logo = WVTrustedArt(row.poster_url)
                if logo = "" then logo = WVTrustedArt(row.thumb)
                if logo = "" then logo = WVTrustedArt(row.logo)
                items.Push({name: title, kind: kind, adult: false, id: WVText(row.id), seq: row.seq, category: WVText(row.category), token: WVText(row.token), artwork: logo, year: WVText(row.year), category_name: WVText(row.category_name), group: WVText(row.group)})
            end if
        end if
        if items.Count() >= 36 then exit for
    end for
    return items
end function
