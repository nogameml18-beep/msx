sub init()
    for each id in ["entry","entryTitle","entryMessage","entryCode","entryPin","entryAction","catalog","navigation","categories","catalogTitle","catalogStatus","homePanel","titles","paging","pageHint","selection","selectionTitle","selectionInfo","selectionPlay","selectionBack","video","heartbeat"]
        m[id] = m.top.findNode(id)
    end for
    m.top.backgroundColor = "0x090810FF"
    m.entryAction.observeField("buttonSelected","onEntryAction")
    m.navigation.observeField("itemSelected","onNavigation")
    m.categories.observeField("itemSelected","onCategory")
    m.titles.observeField("itemSelected","onTitle")
    m.paging.observeField("buttonSelected","onPage")
    m.selectionPlay.observeField("buttonSelected","onPlay")
    m.selectionBack.observeField("buttonSelected","closeSelection")
    m.video.observeField("state","onVideoState")
    m.heartbeat.observeField("fire","onHeartbeat")
    m.heartbeat.control = "start"
    m.state = {status: "unknown"}
    m.serial = 0
    m.busy = false
    m.kind = ""
    m.cursor = 0
    m.nextCursor = invalid
    m.history = []
    m.items = []
    m.categoryRows = [{id:"",name:"Todos",adult:false}]
    m.category = m.categoryRows[0]
    m.selectedItem = invalid
    m.playing = false
    m.screen = "entry"
    m.navigation.content = labels(["Início","Ao vivo","Filmes","Séries","Atualizar"])
    m.categories.content = labels(["Todos"])
    m.entryAction.setFocus(true)
    request({action:"connect"})
end sub

function labels(values as Object) as Object
    parent = CreateObject("roSGNode","ContentNode")
    for each value in values
        child = parent.createChild("ContentNode")
        child.title = value
    end for
    return parent
end function

sub request(job as Object)
    if m.busy then return
    m.busy = true
    m.serial = m.serial + 1
    job.serial = m.serial
    if m.state.revision <> invalid then job.revision = m.state.revision
    m.api = CreateObject("roSGNode","ApiTask")
    m.api.observeField("result","onApiResult")
    m.api.request = job
    m.api.control = "run"
end sub

sub onEntryAction()
    if m.state.status = "unregistered"
        request({action:"register"})
    else
        request({action:"status"})
    end if
end sub

sub onHeartbeat()
    if not m.busy and m.state.status <> "unregistered" then request({action:"status"})
end sub

sub onApiResult()
    result = m.api.result
    if not WVMap(result) or result.serial <> m.serial then return
    m.busy = false
    if not result.ok
        if result.state <> invalid then m.state = result.state
        if result.code = 401 or result.code = 403 or result.code = 409 or (m.playing and result.action = "status")
            stopVideo()
            m.state.status = "review"
            showEntry(result.message)
        else if m.screen = "entry"
            showEntry(result.message)
        else if result.action = "play" and m.screen = "selection"
            m.selectionInfo.text = result.message
        else
            m.catalogStatus.text = result.message
        end if
        return
    end if
    previous = m.state
    if result.state <> invalid then m.state = result.state
    if not WVReady(m.state)
        stopVideo()
        showEntry("")
        return
    end if
    if previous.revision <> invalid and previous.revision <> m.state.revision
        stopVideo()
        showHome()
        return
    end if
    if result.action = "browse" and m.screen = "catalog" and m.kind <> "" and result.kind = m.kind
        applyBrowse(result)
    else if result.action = "play" and m.screen = "selection"
        playVideo(result)
    else if m.screen = "entry"
        showHome()
    end if
end sub

sub showEntry(message as String)
    m.screen = "entry"
    m.entry.visible = true
    m.catalog.visible = false
    m.selection.visible = false
    m.video.visible = false
    m.entryTitle.text = "Conecte seu WhoVision"
    status = WVText(m.state.status)
    if status = "unregistered"
        m.entryMessage.text = "Cadastre esta instalação Roku para receber seu identificador de ativação. Não é necessário fornecer a senha do provedor."
        m.entryAction.text = "Cadastrar aparelho"
    else if status = "pending"
        m.entryMessage.text = "Aguardando ativação. Envie o identificador abaixo ao responsável pela sua assinatura e atualize a conexão."
        m.entryAction.text = "Verificar ativação"
    else if status = "expired" or status = "blocked"
        m.entryMessage.text = "Sua assinatura não está ativa. Procure o suporte."
        m.entryAction.text = "Atualizar conexão"
    else
        m.entryMessage.text = "Aguardando uma lista autorizada ou a confirmação do serviço."
        m.entryAction.text = "Atualizar conexão"
    end if
    if message <> "" then m.entryMessage.text = message
    mac = WVText(m.state.mac)
    pin = WVText(m.state.pairing_pin)
    m.entryCode.text = ""
    m.entryPin.text = ""
    if mac <> "" then m.entryCode.text = "Identificador da instalação: " + mac
    if pin <> "" then m.entryPin.text = "Código de vínculo: " + pin
    m.entryAction.setFocus(true)
end sub

sub showHome()
    m.screen = "catalog"
    m.kind = ""
    m.entry.visible = false
    m.catalog.visible = true
    m.selection.visible = false
    m.homePanel.visible = true
    m.titles.visible = false
    m.paging.visible = false
    m.catalogTitle.text = "Início"
    m.catalogStatus.text = "Conectado • Lista autorizada pelo serviço"
    m.categories.content = labels(["Todos"])
    m.navigation.setFocus(true)
end sub

sub onNavigation()
    if m.busy then return
    selected = m.navigation.itemSelected
    if selected = 0
        showHome()
        return
    else if selected = 4
        request({action:"status"})
        return
    end if
    kinds = ["","live","movie","series"]
    if selected < 1 or selected > 3 then return
    m.kind = kinds[selected]
    m.catalogTitle.text = ["","Ao vivo","Filmes","Séries"][selected]
    m.homePanel.visible = false
    m.titles.visible = true
    m.paging.visible = false
    m.categoryRows = [{id:"",name:"Todos",adult:false}]
    m.category = m.categoryRows[0]
    m.categories.content = labels(["Todos"])
    m.cursor = 0
    m.history = []
    m.items = []
    m.titles.content = CreateObject("roSGNode","ContentNode")
    loadBrowse(true)
end sub

sub loadBrowse(loadCategories as Boolean)
    m.catalogStatus.text = "Carregando catálogo…"
    request({action:"browse", kind:m.kind, category:m.category, cursor:m.cursor, loadCategories:loadCategories})
end sub

sub onCategory()
    if m.busy or m.kind = "" then return
    i = m.categories.itemSelected
    if i < 0 or i >= m.categoryRows.Count() then return
    m.category = m.categoryRows[i]
    m.cursor = 0
    m.history = []
    loadBrowse(false)
end sub

sub applyBrowse(result as Object)
    if WVArray(result.categories) and result.categories.Count() > 0
        m.categoryRows = [{id:"",name:"Todos",adult:false}]
        categoryNames = ["Todos"]
        selectedId = WVText(m.category.id)
        selectedIndex = 0
        for each category in result.categories
            if WVText(category.id) <> "" and WVText(category.name) <> ""
                m.categoryRows.Push(category)
                if category.id = selectedId then selectedIndex = m.categoryRows.Count()-1
                name = category.name
                count = WVText(category.count)
                if count <> "" then name = name + " (" + count + ")"
                categoryNames.Push(name)
            end if
        end for
        m.categories.content = labels(categoryNames)
        m.categories.jumpToItem = selectedIndex
        m.category = m.categoryRows[selectedIndex]
    end if
    m.items = result.items
    root = CreateObject("roSGNode","ContentNode")
    for each item in m.items
        node = root.createChild("ContentNode")
        node.title = item.name
        node.HDPosterUrl = item.artwork
    end for
    m.titles.content = root
    m.nextCursor = result.next
    m.catalogStatus.text = WVText(m.category.name) + " • " + m.items.Count().ToStr() + " nesta página"
    if result.partial = true then m.catalogStatus.text = "Catálogo parcial • selecione uma categoria"
    if m.items.Count() = 0 then m.catalogStatus.text = "Nenhum conteúdo disponível nesta página."
    m.paging.visible = m.history.Count() > 0 or m.nextCursor <> invalid
    if m.items.Count() > 0
        m.titles.setFocus(true)
    else
        m.categories.setFocus(true)
    end if
end sub

sub onPage()
    if m.busy then return
    button = m.paging.buttonSelected
    if button = 0 and m.history.Count() > 0
        m.cursor = m.history.Pop()
    else if button = 1 and m.nextCursor <> invalid
        m.history.Push(m.cursor)
        m.cursor = m.nextCursor
    else
        return
    end if
    loadBrowse(false)
end sub

sub onTitle()
    if m.busy then return
    index = m.titles.itemSelected
    if index < 0 or index >= m.items.Count() then return
    m.selectedItem = m.items[index]
    m.screen = "selection"
    m.selection.visible = true
    m.selectionTitle.text = m.selectedItem.name
    m.selectionInfo.text = "Reprodução nativa segura • HLS ou MP4"
    m.selectionPlay.visible = m.kind <> "series"
    if m.kind = "series"
        m.selectionInfo.text = "Temporadas e episódios ainda não estão disponíveis nesta versão beta."
        m.selectionBack.setFocus(true)
    else
        m.selectionPlay.setFocus(true)
    end if
end sub

sub onPlay()
    if m.busy or m.selectedItem = invalid then return
    m.selectionInfo.text = "Verificando autorização…"
    request({action:"play", row:m.selectedItem})
end sub

sub closeSelection()
    m.screen = "catalog"
    m.selection.visible = false
    m.titles.setFocus(true)
end sub

sub playVideo(result as Object)
    item = CreateObject("roSGNode","ContentNode")
    item.title = result.title
    item.url = result.url
    item.streamFormat = result.format
    m.video.content = item
    m.video.visible = true
    m.catalog.visible = false
    m.selection.visible = false
    m.screen = "video"
    m.playing = true
    m.video.setFocus(true)
    m.video.control = "play"
end sub

sub stopVideo()
    if not m.playing then return
    m.playing = false
    m.video.control = "stop"
    m.video.content = invalid
    m.video.visible = false
    m.catalog.visible = true
    m.screen = "catalog"
    m.titles.setFocus(true)
end sub

sub onVideoState()
    if not m.playing then return
    if m.video.state = "finished" or m.video.state = "error"
        stopVideo()
        m.catalogStatus.text = "Reprodução encerrada. Se necessário, escolha outro conteúdo."
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if key = "back"
        if m.screen = "video"
            stopVideo()
            return true
        else if m.screen = "selection"
            closeSelection()
            return true
        else if m.screen = "catalog" and m.kind <> ""
            showHome()
            return true
        end if
        return false
    end if
    if m.screen = "selection"
        if key = "right" then m.selectionBack.setFocus(true):return true
        if key = "left" and m.selectionPlay.visible then m.selectionPlay.setFocus(true):return true
    end if
    if m.screen <> "catalog" or m.kind = "" then return false
    if key = "right"
        if m.navigation.hasFocus()
            m.categories.setFocus(true)
            return true
        else if m.categories.hasFocus() and m.items.Count() > 0
            m.titles.setFocus(true)
            return true
        end if
    else if key = "left"
        if m.categories.hasFocus()
            m.navigation.setFocus(true)
            return true
        else if m.titles.hasFocus() or m.paging.hasFocus()
            m.categories.setFocus(true)
            return true
        end if
    else if key = "down"
        if m.titles.hasFocus() and m.paging.visible
            m.paging.setFocus(true)
            return true
        else if m.navigation.hasFocus()
            m.categories.setFocus(true)
            return true
        end if
    else if key = "up"
        if m.paging.hasFocus()
            m.titles.setFocus(true)
            return true
        else if m.categories.hasFocus()
            m.navigation.setFocus(true)
            return true
        end if
    end if
    return false
end function
