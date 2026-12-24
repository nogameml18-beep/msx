sub init()
    for each id in ["entry","entryTitle","entryMessage","entryCode","entryPin","entryAction","catalog","navigation","categories","catalogTitle","catalogStatus","homePanel","homeHeroArt","homeHeroTitle","homeHeroButton","homeMovies","homeSeries","homeShelfLabel","homeRanks","titles","paging","pageHint","selection","selectionTitle","selectionInfo","selectionPlay","selectionFavorite","selectionBack","guidePanel","guideCurrent","guideTimes","guideProgress","guideNext","guideFullButton","dayGuidePanel","dayGuideTitle","dayGuideStatus","dayGuideTabs","dayGuideRows","dayGuideBack","profilePanel","profileList","profileBack","episodePanel","episodeSeriesTitle","episodeStatus","seasonList","episodeHeading","episodeList","episodeRetry","episodeBack","video","heartbeat","progressTimer"]
        m[id] = m.top.findNode(id)
    end for
    m.top.backgroundColor = "0x090810FF"
    m.entryAction.observeField("buttonSelected","onEntryAction")
    m.navigation.observeField("itemSelected","onNavigation")
    m.categories.observeField("itemSelected","onCategory")
    m.titles.observeField("itemSelected","onTitle")
    m.homeMovies.observeField("buttonSelected","onHomeMovies")
    m.homeSeries.observeField("buttonSelected","onHomeSeries")
    m.homeHeroButton.observeField("buttonSelected","onHomeHero")
    m.homeRanks.observeField("itemSelected","onHomeRank")
    m.paging.observeField("buttonSelected","onPage")
    m.selectionPlay.observeField("buttonSelected","onPlay")
    m.selectionFavorite.observeField("buttonSelected","onFavorite")
    m.guideFullButton.observeField("buttonSelected","openDayGuide")
    m.dayGuideTabs.observeField("buttonSelected","onDayTab")
    m.dayGuideBack.observeField("buttonSelected","closeDayGuide")
    m.profileList.observeField("itemSelected","onProfile")
    m.profileBack.observeField("buttonSelected","closeProfiles")
    m.selectionBack.observeField("buttonSelected","closeSelection")
    m.seasonList.observeField("itemSelected","onSeason")
    m.episodeList.observeField("itemSelected","onEpisode")
    m.episodeRetry.observeField("buttonSelected","retryEpisodes")
    m.episodeBack.observeField("buttonSelected","closeEpisodes")
    m.video.observeField("state","onVideoState")
    m.video.observeField("duration","onResumeDuration")
    m.heartbeat.observeField("fire","onHeartbeat")
    m.progressTimer.observeField("fire","onProgressTimer")
    m.heartbeat.control = "start"
    m.state = {status: "unknown"}
    m.serial = 0
    m.busy = false
    m.kind = ""
    m.homeKind="movie"
    m.homeRows=[]
    m.homeHero=invalid
    m.homeFocus=-1
    m.homeCache={}
    m.cursor = 0
    m.nextCursor = invalid
    m.history = []
    m.items = []
    m.categoryRows = [{id:"",name:"Todos",adult:false}]
    m.category = m.categoryRows[0]
    m.selectedItem = invalid
    m.catalogIndex = 0
    m.episodeIndex = 0
    m.seasonIndex = 0
    m.episodeRows = []
    m.seriesItem = invalid
    m.playReturn = "catalog"
    m.cloud = invalid
    m.profileId = ""
    m.profileName = ""
    m.cloudIntent = ""
    m.presenceLease=invalid
    m.presenceSession=""
    m.presenceBusy=false
    m.presenceChoice=invalid
    m.presenceConsent=false
    m.presenceClaimed=false
    m.presenceRecovery=false
    m.resumePosition = 0
    m.guideSerial = 0
    m.personalRows = []
    m.pendingPlayItem=invalid
    m.playItem=invalid
    m.pendingProgress=invalid
    m.progressConflict=false
    m.playing = false
    m.screen = "entry"
    m.navigation.content = labels(["Início","Ao vivo","Filmes","Séries","Buscar","Favoritos","Continuar assistindo","Perfis","Atualizar","Futebol / Esportes"])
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
    if m.presenceLease<>invalid and not m.presenceBusy and WVReady(m.state)
        if m.presenceLease.revision=m.state.revision then sendPresence("heartbeat",m.presenceLease.profile,m.presenceLease.session)
    end if
end sub

sub onApiResult()
    result = m.api.result
    if not WVMap(result) or result.serial <> m.serial then return
    m.busy = false
    if not result.ok
        if result.action="progress"
            ' Never let a failed/contested bookmark block playback or overwrite
            ' another device's newer record. A license status error is handled below.
            m.pendingProgress=invalid
            m.progressConflict=true
            if result.code<>401 and result.code<>403 and result.code<>409 then return
        end if
        if result.state <> invalid then m.state = result.state
        if result.code = 401 or result.code = 403 or result.code = 409 or (m.playing and result.action = "status")
            stopVideo()
            m.state.status = "review"
            showEntry(result.message)
        else if m.screen = "entry"
            showEntry(result.message)
        else if result.action="home" and m.kind=""
            if m.homeRows.Count()>0
                m.homeShelfLabel.text="Seleção preservada • atualização indisponível"
            else
                m.homeShelfLabel.text="Seleção indisponível • tente novamente"
            end if
        else if result.action = "play" and m.screen = "selection"
            m.selectionInfo.text = result.message
        else if (result.action = "cloud" or result.action = "favorite") and m.screen = "selection"
            m.selectionInfo.text = result.message
        else if result.action="day-guide" and m.screen="day-guide"
            m.dayGuideStatus.text="Programação completa indisponível."
        else if (result.action = "episodes" or result.action = "play") and m.screen = "episodes"
            m.episodeStatus.text = result.message
            if result.action = "episodes"
                m.episodeRetry.visible = true
                m.episodeRetry.setFocus(true)
            else if m.episodeRows.Count() > 0
                restoreEpisodeFocus()
            end if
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
        m.cloud = invalid
        m.pendingProgress=invalid
        m.homeCache={}
        m.profileId = ""
        m.profileName = ""
        m.presenceLease=invalid
        m.presenceSession=""
        stopVideo()
        showHome()
        return
    end if
    if result.action = "progress"
        m.cloud=result.cloud
        if WVArray(m.cloud.conflicts) and m.cloud.conflicts.Count()>0
            m.progressConflict=true
            m.pendingProgress=invalid
        end if
    else if result.action = "cloud"
        m.cloud = result.cloud
        onCloudLoaded()
    else if result.action = "favorite"
        m.cloud = result.cloud
        if m.screen = "selection"
            refreshFavoriteButton()
            if result.message <> invalid then m.selectionInfo.text = result.message
        end if
    else if result.action="status" and m.screen="catalog" and m.kind=""
        cached=m.homeCache[m.homeKind]
        if cached<>invalid and cached.home.refreshing=true then request({action:"home",kind:m.homeKind})
    else if result.action = "search" and m.screen = "catalog" and m.kind="search"
        applySearch(result)
    else if result.action = "day-guide" and m.screen = "day-guide"
        m.guideDays=result.days
        drawDay(0)
    else if result.action="home" and m.screen="catalog" and m.kind="" and result.kind=m.homeKind
        applyHome(result.home)
    else if result.action = "browse" and m.screen = "catalog" and m.kind <> "" and result.kind = m.kind
        applyBrowse(result)
    else if result.action = "episodes" and m.screen = "episodes"
        applyEpisodes(result)
    else if result.action = "play" and (m.screen = "selection" or m.screen = "episodes")
        playVideo(result)
    else if m.screen = "entry"
        showHome()
    end if
    flushProgress()
end sub

sub showEntry(message as String)
    m.screen = "entry"
    m.entry.visible = true
    m.catalog.visible = false
    m.selection.visible = false
    m.episodePanel.visible = false
    m.profilePanel.visible = false
    m.dayGuidePanel.visible = false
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
    m.episodePanel.visible = false
    m.profilePanel.visible = false
    m.dayGuidePanel.visible = false
    m.homePanel.visible = true
    m.pageHint.visible=false
    m.titles.visible = false
    m.paging.visible = false
    m.catalogTitle.text = "Início"
    m.catalogStatus.text = "Conectado • Lista autorizada pelo serviço"
    if m.profileName <> "" then m.catalogStatus.text = "Perfil: "+m.profileName+" • Conectado"
    m.categories.content = labels(["Todos"])
    m.navigation.setFocus(true)
    loadHomeShelf(m.homeKind)
end sub

sub loadHomeShelf(kind as String)
    if m.busy then return
    m.homeKind=kind
    m.homeRows=[]
    m.homeHero=invalid
    m.homeRanks.content=CreateObject("roSGNode","ContentNode")
    m.homeHeroArt.uri=""
    m.homeHeroTitle.text="Seu cinema, sua escolha"
    m.homeHeroButton.text="Explorar catálogo"
    m.homeShelfLabel.text="Preparando seleção da sua lista…"
    cached=m.homeCache[kind]
    now=CreateObject("roDateTime").AsSeconds()
    if cached<>invalid and cached.revision=m.state.revision and now-cached.at<90
        applyHome(cached.home)
        if cached.home.refreshing<>true then return
    end if
    request({action:"home",kind:kind})
end sub

sub applyHome(home as Object)
    if not WVMap(home) then return
    m.homeCache[m.homeKind]={revision:m.state.revision,at:CreateObject("roDateTime").AsSeconds(),home:home}
    m.homeRows=home.top
    m.homeHero=home.hero
    root=CreateObject("roSGNode","ContentNode")
    for i=0 to m.homeRows.Count()-1
        item=m.homeRows[i]
        node=root.createChild("ContentNode")
        node.title=item.name
        node.description=(i+1).ToStr()
        node.HDPosterUrl=item.artwork
    end for
    m.homeRanks.content=root
    label="Top 10 filmes"
    if m.homeKind="series" then label="Top 10 séries"
    m.homeShelfLabel.text=label+" • "+m.homeRows.Count().ToStr()+" títulos da lista"
    if m.homeRows.Count()=0 then m.homeShelfLabel.text="Seleção ainda indisponível nesta lista"
    if home.refreshing=true then m.homeShelfLabel.text=label+" • Atualizando seleção"
    if m.homeHero<>invalid
        m.homeHeroTitle.text=m.homeHero.name
        m.homeHeroArt.uri=m.homeHero.backdrop
        if m.homeHero.backdrop="" then m.homeHeroArt.uri=m.homeHero.artwork
        m.homeHeroButton.text="Ver detalhes"
    end if
end sub

sub onHomeMovies()
    loadHomeShelf("movie")
end sub
sub onHomeSeries()
    loadHomeShelf("series")
end sub
sub onHomeRank()
    if m.busy then return
    i=m.homeRanks.itemSelected
    if i<0 or i>=m.homeRows.Count() then return
    m.homeFocus=i
    openSelected(m.homeRows[i])
end sub
sub onHomeHero()
    if m.busy then return
    if m.homeHero<>invalid
        m.homeFocus=-1
        openSelected(m.homeHero)
    else
        m.navigation.setFocus(true)
    end if
end sub

sub onNavigation()
    if m.busy then return
    selected = m.navigation.itemSelected
    if selected = 0
        showHome()
        return
    else if selected = 4
        openSearch()
        return
    else if selected = 5
        selectCloud("favorites")
        return
    else if selected = 6
        selectCloud("continue")
        return
    else if selected = 7
        selectCloud("profiles")
        return
    else if selected = 8
        request({action:"status"})
        return
    end if
    kinds = ["","live","movie","series"]
    if selected = 9
        m.kind = "sport"
        m.catalogTitle.text = "Futebol e esportes"
    else
        if selected < 1 or selected > 3 then return
        m.kind = kinds[selected]
        m.catalogTitle.text = ["","Ao vivo","Filmes","Séries"][selected]
    end if
    m.homePanel.visible = false
    m.pageHint.visible=true
    m.titles.visible = true
    m.paging.visible = false
    m.categoryRows = [{id:"",name:"Todos",adult:false}]
    m.category = m.categoryRows[0]
    m.categories.content = labels(["Todos"])
    if m.kind = "sport"
        m.categoryRows = []
        m.categories.content = labels([])
    end if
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
    if m.busy or m.kind = "" or m.kind = "favorites" or m.kind = "continue" or m.kind="search" then return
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
        if m.kind = "sport"
            m.categoryRows = []
            categoryNames = []
        end if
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
    if m.kind = "sport" and m.categoryRows.Count()=0 then m.catalogStatus.text = "Nenhuma categoria de esportes na sua lista autorizada."
    m.paging.visible = m.history.Count() > 0 or m.nextCursor <> invalid
    if m.items.Count() > 0
        m.titles.setFocus(true)
    else if m.kind = "sport" and m.categoryRows.Count()=0
        m.navigation.setFocus(true)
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
    if m.kind = "favorites" or m.kind = "continue"
        applyPersonal()
    else if m.kind="search"
        loadSearch()
    else
        loadBrowse(false)
    end if
end sub

sub onTitle()
    if m.busy then return
    index = m.titles.itemSelected
    if index < 0 or index >= m.items.Count() then return
    m.catalogIndex = index
    openSelected(m.items[index])
end sub

sub openSelected(item as Object)
    m.selectedItem=item
    if m.selectedItem.kind = "series"
        openEpisodes(m.selectedItem)
        return
    end if
    m.screen = "selection"
    m.selection.visible = true
    m.selectionTitle.text = m.selectedItem.name
    m.selectionInfo.text = "Reprodução nativa segura • HLS ou MP4"
    m.selectionPlay.visible = true
    m.resumePosition = 0
    if m.selectedItem.resumePosition <> invalid
        m.resumePosition = m.selectedItem.resumePosition
        m.selectionPlay.text = "Continuar"
    else
        m.selectionPlay.text = "Assistir"
    end if
    m.guidePanel.visible = m.selectedItem.kind = "live"
    if m.guidePanel.visible then loadGuide()
    refreshFavoriteButton()
    m.selectionPlay.setFocus(true)
end sub

sub onPlay()
    if m.busy or m.selectedItem = invalid then return
    m.selectionInfo.text = "Verificando autorização…"
    m.pendingPlayItem=m.selectedItem
    request({action:"play", row:m.selectedItem})
end sub

sub closeSelection()
    m.screen = "catalog"
    m.selection.visible = false
    restoreCatalogFocus()
end sub

sub playVideo(result as Object)
    item = CreateObject("roSGNode","ContentNode")
    item.title = result.title
    item.url = result.url
    item.streamFormat = result.format
    m.playReturn = m.screen
    m.playItem=m.pendingPlayItem
    m.progressConflict=false
    m.pendingProgress=invalid
    m.progressTimer.control="start"
    m.video.content = item
    m.video.visible = true
    m.catalog.visible = false
    m.selection.visible = false
    m.episodePanel.visible = false
    m.screen = "video"
    m.playing = true
    m.video.setFocus(true)
    m.video.control = "play"
end sub

sub stopVideo()
    if not m.playing then return
    m.playing = false
    m.progressTimer.control="stop"
    m.video.control = "stop"
    m.video.content = invalid
    m.video.visible = false
    if m.playReturn = "episodes"
        m.catalog.visible = false
        m.episodePanel.visible = true
        m.screen = "episodes"
        restoreEpisodeFocus()
    else
        m.catalog.visible = true
        m.screen = "catalog"
        restoreCatalogFocus()
    end if
end sub

sub onVideoState()
    if not m.playing then return
    onResumeDuration()
    if m.video.state = "paused" then captureProgress(false)
    if m.video.state = "finished" or m.video.state = "error"
        captureProgress(m.video.state = "finished")
        stopVideo()
        if m.screen = "episodes"
            m.episodeStatus.text = "Reprodução encerrada. Selecione outro episódio."
        else
            m.catalogStatus.text = "Reprodução encerrada. Se necessário, escolha outro conteúdo."
        end if
    end if
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.top.dialog<>invalid then return false
    if key = "back"
        if m.screen = "video"
            captureProgress(false)
            stopVideo()
            return true
        else if m.screen = "selection"
            closeSelection()
            return true
        else if m.screen="day-guide"
            closeDayGuide()
            return true
        else if m.screen = "profiles"
            closeProfiles()
            return true
        else if m.screen = "episodes"
            closeEpisodes()
            return true
        else if m.screen = "catalog" and m.kind <> ""
            showHome()
            return true
        end if
        if m.presenceLease<>invalid and not m.presenceBusy
            sendPresence("release",m.presenceLease.profile,m.presenceLease.session)
        end if
        return false
    end if
    if m.screen = "selection"
        if key="up" and m.guidePanel.visible
            m.guideFullButton.setFocus(true)
            return true
        else if key="down" and m.guideFullButton.hasFocus()
            m.selectionPlay.setFocus(true)
            return true
        end if
        if key = "right" and m.selectionPlay.hasFocus()
            m.selectionFavorite.setFocus(true)
            return true
        else if key = "right" and m.selectionFavorite.hasFocus()
            m.selectionBack.setFocus(true)
            return true
        else if key = "left" and m.selectionBack.hasFocus()
            m.selectionFavorite.setFocus(true)
            return true
        else if key = "left" and m.selectionFavorite.hasFocus()
            m.selectionPlay.setFocus(true)
            return true
        end if
    end if
    if m.screen="day-guide"
        if key="down" and m.dayGuideTabs.hasFocus()
            m.dayGuideRows.setFocus(true)
            return true
        else if key="up" and m.dayGuideRows.hasFocus()
            m.dayGuideTabs.setFocus(true)
            return true
        else if key="down" and m.dayGuideRows.hasFocus()
            m.dayGuideBack.setFocus(true)
            return true
        else if key="up" and m.dayGuideBack.hasFocus()
            m.dayGuideRows.setFocus(true)
            return true
        end if
        return false
    end if
    if m.screen = "profiles"
        if key = "right" then m.profileBack.setFocus(true):return true
        if key = "left" then m.profileList.setFocus(true):return true
        return false
    end if
    if m.screen = "episodes"
        if key = "right" and m.seasonList.hasFocus() and m.episodeRows.Count() > 0
            m.episodeList.setFocus(true)
            return true
        else if key = "left" and m.episodeList.hasFocus()
            m.seasonList.setFocus(true)
            return true
        else if key = "down" and (m.seasonList.hasFocus() or m.episodeList.hasFocus())
            m.episodeBack.setFocus(true)
            return true
        else if key = "up" and m.episodeBack.hasFocus()
            if m.episodeRows.Count() > 0
                m.episodeList.setFocus(true)
            else if m.episodeRetry.visible
                m.episodeRetry.setFocus(true)
            end if
            return true
        else if key = "left" and m.episodeBack.hasFocus() and m.episodeRetry.visible
            m.episodeRetry.setFocus(true)
            return true
        else if key = "right" and m.episodeRetry.hasFocus()
            m.episodeBack.setFocus(true)
            return true
        end if
        return false
    end if
    if m.screen="catalog" and m.kind=""
        if key="right" and m.navigation.hasFocus()
            m.homeHeroButton.setFocus(true)
            return true
        else if key="left" and (m.homeHeroButton.hasFocus() or m.homeMovies.hasFocus())
            m.navigation.setFocus(true)
            return true
        else if key="down" and m.homeHeroButton.hasFocus()
            m.homeMovies.setFocus(true)
            return true
        else if key="right" and m.homeMovies.hasFocus()
            m.homeSeries.setFocus(true)
            return true
        else if key="left" and m.homeSeries.hasFocus()
            m.homeMovies.setFocus(true)
            return true
        else if key="up" and (m.homeMovies.hasFocus() or m.homeSeries.hasFocus())
            m.homeHeroButton.setFocus(true)
            return true
        else if key="down" and (m.homeMovies.hasFocus() or m.homeSeries.hasFocus()) and m.homeRows.Count()>0
            m.homeRanks.setFocus(true)
            return true
        else if key="up" and m.homeRanks.hasFocus() and m.homeRanks.itemFocused<5
            m.homeMovies.setFocus(true)
            return true
        else if key="left" and m.homeRanks.hasFocus() and m.homeRanks.itemFocused mod 5=0
            m.navigation.setFocus(true)
            return true
        end if
        return false
    end if
    if m.screen <> "catalog" then return false
    if m.kind = "sport" and m.categoryRows.Count()=0 then return false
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

sub restoreCatalogFocus()
    if m.kind=""
        if m.homeFocus>=0 and m.homeFocus<m.homeRows.Count()
            m.homeRanks.jumpToItem=m.homeFocus
            m.homeRanks.setFocus(true)
        else
            m.homeHeroButton.setFocus(true)
        end if
        return
    end if
    if m.items.Count() > 0
        if m.catalogIndex >= m.items.Count() then m.catalogIndex = 0
        m.titles.jumpToItem = m.catalogIndex
        m.titles.setFocus(true)
    else
        m.categories.setFocus(true)
    end if
end sub

sub openEpisodes(series as Object)
    m.seriesItem = series
    m.screen = "episodes"
    m.catalog.visible = false
    m.selection.visible = false
    m.episodePanel.visible = true
    m.episodeSeriesTitle.text = series.name
    m.episodeStatus.text = "Carregando temporadas e episódios autorizados…"
    m.episodeHeading.text = "EPISÓDIOS"
    m.seasonList.content = labels([])
    m.episodeList.content = labels([])
    m.episodeRows = []
    m.seasonIndex = 0
    m.episodeIndex = 0
    m.episodeRetry.visible = false
    m.episodeBack.setFocus(true)
    request({action:"episodes",row:series})
end sub

sub retryEpisodes()
    if m.busy or m.seriesItem = invalid then return
    openEpisodes(m.seriesItem)
end sub

sub closeEpisodes()
    m.episodePanel.visible = false
    m.catalog.visible = true
    m.screen = "catalog"
    restoreCatalogFocus()
end sub

sub applyEpisodes(result as Object)
    if not WVArray(result.episodes) then return
    m.seasonsModel = WVSeasonRows(result.episodes)
    seasonNames = []
    for each season in m.seasonsModel.seasons
        label = season
        if season <> "Especiais" then label = "Temporada " + season
        seasonNames.Push(label)
    end for
    m.episodeRetry.visible = false
    m.seasonList.content = labels(seasonNames)
    m.episodeStatus.text = m.seasonsModel.seasons.Count().ToStr() + " temporada(s) • " + result.episodes.Count().ToStr() + " episódio(s)"
    if m.seasonsModel.seasons.Count() = 0
        m.episodeStatus.text = "Nenhum episódio autorizado disponível."
        m.episodeBack.setFocus(true)
        return
    end if
    showSeason(0)
    m.seasonList.setFocus(true)
end sub

sub showSeason(index as Integer)
    if index < 0 or index >= m.seasonsModel.seasons.Count() then return
    m.seasonIndex = index
    season = m.seasonsModel.seasons[index]
    m.episodeRows = m.seasonsModel.groups[season]
    episodeNames = []
    for each row in m.episodeRows
        prefix = ""
        if row.episode <> "" then prefix = "E" + row.episode + " · "
        episodeNames.Push(prefix + row.name)
    end for
    m.episodeList.content = labels(episodeNames)
    m.episodeHeading.text = "Temporada " + season
    if season = "Especiais" then m.episodeHeading.text = "Especiais"
    m.episodeIndex = 0
end sub

sub onSeason()
    if m.busy or m.screen <> "episodes" or m.seasonsModel = invalid then return
    i = m.seasonList.itemSelected
    if i < 0 or i >= m.seasonsModel.seasons.Count() then return
    showSeason(i)
    if m.episodeRows.Count() > 0 then m.episodeList.setFocus(true)
end sub

sub onEpisode()
    if m.busy or m.screen <> "episodes" then return
    i = m.episodeList.itemSelected
    if i < 0 or i >= m.episodeRows.Count() then return
    m.episodeIndex = i
    m.resumePosition = 0
    if m.episodeRows[i].resumePosition <> invalid then m.resumePosition = m.episodeRows[i].resumePosition
    m.episodeStatus.text = "Verificando autorização do episódio…"
    m.pendingPlayItem=m.episodeRows[i]
    request({action:"play",row:m.episodeRows[i]})
end sub

sub restoreEpisodeFocus()
    if m.episodeRows.Count() > 0
        if m.episodeIndex >= m.episodeRows.Count() then m.episodeIndex = 0
        m.seasonList.jumpToItem = m.seasonIndex
        m.episodeList.jumpToItem = m.episodeIndex
        m.episodeList.setFocus(true)
    else
        m.episodeBack.setFocus(true)
    end if
end sub


sub loadGuide()
    m.guideCurrent.text = "Consultando programação…"
    m.guideTimes.text = ""
    m.guideNext.text = ""
    m.guideProgress.width = 0
    m.guideSerial = m.guideSerial + 1
    m.guideTask = CreateObject("roSGNode","ApiTask")
    m.guideTask.observeField("result","onGuideResult")
    m.guideTask.request = {action:"guide",revision:m.state.revision,row:m.selectedItem,serial:m.guideSerial}
    m.guideTask.control="run"
end sub

sub onGuideResult()
    if m.screen<>"selection" or not m.guidePanel.visible or m.guideTask=invalid then return
    result=m.guideTask.result
    if not WVMap(result) or result.serial<>m.guideSerial then return
    if not result.ok
        m.guideCurrent.text="Programação indisponível"
        return
    end if
    m.guideCurrent.text=result.current
    if result.current="" then m.guideCurrent.text="Programação atual indisponível"
    m.guideTimes.text=result.times
    m.guideProgress.width=1180*result.percent/100
    m.guideNext.text=""
    if result.next<>"" then m.guideNext.text="A SEGUIR · "+result.next
end sub

sub selectCloud(intent as String)
    if m.busy then return
    m.cloudIntent=intent
    request({action:"cloud"})
end sub

sub onCloudLoaded()
    if m.cloud=invalid then return
    validProfile=false
    for each profile in m.cloud.profiles
        if profile.id=m.profileId then validProfile=true
    end for
    if validProfile and m.cloudIntent<>"profiles"
        if m.cloudIntent="favorite-selection"
            refreshFavoriteButton()
        else
            openPersonal(m.cloudIntent)
        end if
    else
        showProfiles()
    end if
end sub

sub showProfiles()
    m.screen="profiles"
    m.catalog.visible=false
    m.selection.visible=false
    m.episodePanel.visible=false
    m.profilePanel.visible=true
    names=[]
    for each profile in m.cloud.profiles
        names.Push(profile.name)
    end for
    m.profileList.content=labels(names)
    m.profileList.setFocus(true)
end sub

sub onProfile()
    if m.presenceBusy or m.cloud=invalid then return
    i=m.profileList.itemSelected
    if i<0 or i>=m.cloud.profiles.Count() then return
    profile=m.cloud.profiles[i]
    if m.presenceLease<>invalid and m.presenceLease.profile=profile.id and m.presenceLease.revision=m.state.revision
        commitProfile(profile)
        return
    end if
    m.presenceChoice=profile
    m.presenceConsent=false
    m.presenceClaimed=false
    sendPresence("check",profile.id,m.presenceSession)
end sub

sub commitProfile(profile as Object)
    if m.profileId<>profile.id then m.pendingProgress=invalid
    m.profileId=profile.id
    m.profileName=profile.name
    m.profilePanel.visible=false
    intent=m.cloudIntent
    if intent="favorite-selection"
        m.screen="selection"
        m.catalog.visible=true
        m.selection.visible=true
        refreshFavoriteButton()
        m.selectionFavorite.setFocus(true)
    else if intent="favorites" or intent="continue"
        openPersonal(intent)
    else
        showHome()
    end if
end sub

sub closeProfiles()
    m.presenceChoice=invalid
    m.profilePanel.visible=false
    if m.cloudIntent="favorite-selection"
        m.screen="selection"
        m.catalog.visible=true
        m.selection.visible=true
        m.selectionFavorite.setFocus(true)
    else
        showHome()
    end if
end sub

sub refreshFavoriteButton()
    m.selectionFavorite.visible=true
    if m.profileId="" or m.cloud=invalid
        m.selectionFavorite.text="Escolher perfil"
        return
    end if
    record=WVCloudRecord(m.state,m.cloud,m.profileId,"favorite",m.selectedItem)
    if record<>invalid and record.value=true
        m.selectionFavorite.text="Remover favorito"
    else
        m.selectionFavorite.text="Favoritar"
    end if
end sub

sub onFavorite()
    if m.busy or m.selectedItem=invalid then return
    if m.profileId="" or m.cloud=invalid
        selectCloud("favorite-selection")
        return
    end if
    record=WVCloudRecord(m.state,m.cloud,m.profileId,"favorite",m.selectedItem)
    desired=true
    if record<>invalid and record.value=true then desired=false
    request({action:"favorite",profile:m.profileId,cloud:cloudContext("favorite",m.selectedItem),row:m.selectedItem,desired:desired})
end sub

sub openPersonal(kind as String)
    m.kind=kind
    m.screen="catalog"
    m.catalog.visible=true
    m.homePanel.visible=false
    m.pageHint.visible=true
    m.selection.visible=false
    m.profilePanel.visible=false
    m.titles.visible=true
    m.categories.content=labels(["Todos"])
    m.categoryRows=[{id:"",name:"Todos",adult:false}]
    m.category=m.categoryRows[0]
    m.cursor=0
    m.history=[]
    m.personalRows=[]
    if kind="favorites"
        m.catalogTitle.text="Favoritos"
    else
        m.catalogTitle.text="Continuar assistindo"
    end if
    for each record in m.cloud.records
        if record.profile=m.profileId
            if kind="favorites" and record.kind="favorite" and record.value=true
                m.personalRows.Push(record.item)
            else if kind="continue" and record.kind="progress" and WVMap(record.value)
                if record.value.completed<>true and record.value.position>=10 and record.value.duration>record.value.position+5
                    row=record.item
                    row.resumePosition=record.value.position
                    m.personalRows.Push(row)
                end if
            end if
        end if
    end for
    applyPersonal()
end sub

sub applyPersonal()
    items=[]
    finish=m.cursor+36
    if finish>m.personalRows.Count() then finish=m.personalRows.Count()
    if finish>m.cursor
        for i=m.cursor to finish-1
            items.Push(m.personalRows[i])
        end for
    end if
    nextCursor=invalid
    if finish<m.personalRows.Count() then nextCursor=finish
    applyBrowse({items:items,categories:[],next:nextCursor})
    if m.profileName<>"" then m.catalogStatus.text=m.profileName+" • "+m.catalogStatus.text
end sub

sub onProgressTimer()
    if m.playing then captureProgress(false)
end sub

sub captureProgress(completed as Boolean)
    if m.progressConflict or m.profileId="" or m.cloud=invalid or m.playItem=invalid or not m.playing then return
    if m.playItem.kind<>"movie" and m.playItem.kind<>"episode" then return
    position=m.video.position
    duration=m.video.duration
    if position=invalid or duration=invalid or duration<=0 or position<0 or position>duration then return
    if position<5 and not completed then return
    if completed then position=duration
    m.pendingProgress={row:m.playItem,position:position,duration:duration,completed:completed,profile:m.profileId,revision:m.state.revision}
    flushProgress()
end sub

sub flushProgress()
    if m.busy or m.progressConflict or m.pendingProgress=invalid or m.cloud=invalid or m.profileId="" or not WVReady(m.state) then return
    checkpoint=m.pendingProgress
    m.pendingProgress=invalid
    if checkpoint.profile<>m.profileId or checkpoint.revision<>m.state.revision then return
    request({action:"progress",row:checkpoint.row,position:checkpoint.position,duration:checkpoint.duration,completed:checkpoint.completed,profile:checkpoint.profile,cloud:cloudContext("progress",checkpoint.row)})
end sub


sub onResumeDuration()
    if m.playing and m.video.state = "playing" and m.resumePosition > 0
        if m.video.duration > m.resumePosition
            m.video.seek = m.resumePosition
            m.resumePosition = 0
        end if
    end if
end sub

function cloudContext(kind as String,row as Object) as Object
    records=[]
    record=WVCloudRecord(m.state,m.cloud,m.profileId,kind,row)
    if record<>invalid then records.Push(record)
    return {account:m.cloud.account,profiles:m.cloud.profiles,records:records}
end function

sub openSearch()
    dialog=CreateObject("roSGNode","KeyboardDialog")
    dialog.title="Buscar conteúdo"
    dialog.message="Digite o nome do filme, série ou canal."
    dialog.buttons=["Buscar","Cancelar"]
    dialog.text=WVText(m.searchQuery)
    dialog.observeField("buttonSelected","onSearchSubmit")
    dialog.observeField("wasClosed","searchClosed")
    m.searchDialog=dialog
    m.top.dialog=dialog
end sub

sub onSearchSubmit()
    dialog=m.searchDialog
    if dialog=invalid then return
    i=dialog.buttonSelected
    term=WVText(dialog.text).Trim()
    if i=0 and len(term)>=1 and len(term)<=180
        m.searchQuery=term
        m.kind="search"
        m.screen="catalog"
        m.catalogTitle.text="Busca"
        m.homePanel.visible=false
        m.pageHint.visible=true
        m.titles.visible=true
        m.paging.visible=false
        m.categories.content=labels(["Todos"])
        m.category={id:"",name:"Todos",adult:false}
        m.cursor=invalid
        m.nextCursor=invalid
        m.history=[]
        m.items=[]
        m.titles.content=CreateObject("roSGNode","ContentNode")
        dialog.close=true
        loadSearch()
    else if i=0
        dialog.message="Digite de 1 a 180 caracteres."
    else
        dialog.close=true
    end if
end sub

sub searchClosed()
    m.top.dialog=invalid
    m.searchDialog=invalid
    if not m.busy then m.navigation.setFocus(true)
end sub

sub loadSearch()
    m.catalogStatus.text="Buscando títulos na sua lista…"
    request({action:"search",query:m.searchQuery,cursor:m.cursor})
end sub

sub applySearch(result as Object)
    applyBrowse(result)
    m.catalogTitle.text="Busca: "+m.searchQuery
    m.catalogStatus.text=m.items.Count().ToStr()+" resultado(s) nesta página."
    if m.items.Count()=0 and m.nextCursor<>invalid
        m.catalogStatus.text="Nenhum resultado neste trecho. Continue a busca nas próximas categorias."
        m.paging.setFocus(true)
    else if m.items.Count()=0
        m.catalogStatus.text="Nenhum resultado encontrado."
        m.navigation.setFocus(true)
    end if
end sub

sub openDayGuide()
    if m.busy or m.selectedItem=invalid or m.selectedItem.kind<>"live" then return
    m.screen="day-guide"
    m.selection.visible=false
    m.catalog.visible=false
    m.dayGuidePanel.visible=true
    m.dayGuideTitle.text="Programação · "+m.selectedItem.name
    m.dayGuideStatus.text="Consultando hoje e amanhã…"
    m.dayGuideRows.content=labels([])
    m.guideDays=[]
    m.dayGuideBack.setFocus(true)
    request({action:"day-guide",row:m.selectedItem})
end sub

sub onDayTab()
    drawDay(m.dayGuideTabs.buttonSelected)
end sub

sub drawDay(index as Integer)
    if m.screen<>"day-guide" then return
    if m.guideDays=invalid or index<0 or index>=m.guideDays.Count()
        m.dayGuideStatus.text="Programação indisponível para este dia."
        m.dayGuideRows.content=labels([])
        m.dayGuideTabs.setFocus(true)
        return
    end if
    day=m.guideDays[index]
    names=[]
    for each program in day.programs
        label=program.time+"   "+program.title
        if program.current then label="● AGORA   "+label
        names.Push(label)
    end for
    m.dayGuideRows.content=labels(names)
    m.dayGuideStatus.text=day.date+" • "+names.Count().ToStr()+" programa(s)"
    if day.status="partial" then m.dayGuideStatus.text=m.dayGuideStatus.text+" • horários parciais"
    if names.Count()=0 then m.dayGuideStatus.text="Programação indisponível para este dia."
    m.dayGuideTabs.setFocus(true)
end sub

sub closeDayGuide()
    m.dayGuidePanel.visible=false
    m.catalog.visible=true
    m.selection.visible=true
    m.screen="selection"
    m.guideFullButton.setFocus(true)
end sub

sub sendPresence(phase as String,profile as String,session as String)
    if m.presenceBusy or not WVReady(m.state) then return
    m.presenceBusy=true
    m.presenceTask=CreateObject("roSGNode","ApiTask")
    m.presenceTask.observeField("result","onPresence")
    m.presenceTask.request={action:"presence",phase:phase,profile:profile,session:session,revision:m.state.revision,serial:1}
    m.presenceTask.control="run"
end sub

sub onPresence()
    result=m.presenceTask.result
    m.presenceBusy=false
    if not WVMap(result) or not result.ok
        if m.presenceRecovery then m.presenceRecovery=false
        if m.screen="profiles" and m.presenceChoice<>invalid
            m.presenceChoice=invalid
            notice=CreateObject("roSGNode","Dialog")
            notice.title="Não foi possível verificar o perfil"
            notice.message="Tente selecionar o perfil novamente."
            notice.buttons=["Voltar"]
            notice.observeField("buttonSelected","closePresenceNotice")
            notice.observeField("wasClosed","presenceNoticeClosed")
            m.presenceNotice=notice
            m.top.dialog=notice
        end if
        return
    end if
    if result.revision<>m.state.revision then return
    if result.phase="release"
        if m.presenceLease<>invalid and m.presenceLease.profile=result.profile then m.presenceLease=invalid
        return
    end if
    if result.phase="heartbeat"
        if not result.active
            m.presenceLease=invalid
            if m.presenceChoice=invalid and m.profileId=result.profile
                m.presenceRecovery=true
                sendPresence("check",result.profile,result.session)
            end if
        end if
        return
    end if
    m.presenceSession=result.session
    if m.presenceRecovery
        if result.profile<>m.profileId
            m.presenceRecovery=false
            return
        end if
        if result.phase="check" and not result.conflict
            sendPresence("claim",result.profile,result.session)
            return
        else if result.phase="claim" and result.active and not result.conflict
            m.presenceLease={profile:result.profile,session:result.session,revision:result.revision}
        else
            ' Do not override a new peer after the current lease expired.
            if result.phase="claim" and result.active then sendPresence("release",result.profile,result.session)
            m.progressConflict=true
            m.pendingProgress=invalid
        end if
        m.presenceRecovery=false
        return
    end if
    if m.presenceChoice=invalid or m.screen<>"profiles" or result.profile<>m.presenceChoice.id
        if result.phase="claim" and result.active then sendPresence("release",result.profile,result.session)
        return
    end if
    if result.phase="check"
        if result.conflict
            showPresenceConflict()
        else
            sendPresence("claim",result.profile,result.session)
        end if
    else if result.phase="claim"
        m.presenceClaimed=result.active
        if result.conflict and not m.presenceConsent
            showPresenceConflict()
        else
            acceptPresence()
        end if
    end if
end sub

sub showPresenceConflict()
    dialog=CreateObject("roSGNode","Dialog")
    dialog.title="Perfil em uso"
    dialog.message="Este perfil está aberto em outro aparelho. Você deseja continuar mesmo assim?"
    dialog.buttons=["Usar mesmo assim","Escolher outro"]
    dialog.observeField("buttonSelected","onPresenceDialog")
    dialog.observeField("wasClosed","onPresenceDialogClosed")
    m.presenceDialog=dialog
    m.top.dialog=dialog
end sub

sub onPresenceDialog()
    if m.presenceDialog=invalid then return
    if m.presenceDialog.buttonSelected=0
        m.presenceConsent=true
        m.presenceDialog.close=true
        if m.presenceChoice<>invalid
            if m.presenceClaimed
                acceptPresence()
            else
                sendPresence("claim",m.presenceChoice.id,m.presenceSession)
            end if
        end if
    else
        m.presenceDialog.close=true
    end if
end sub

sub onPresenceDialogClosed()
    m.top.dialog=invalid
    m.presenceDialog=invalid
    if not m.presenceConsent
        if m.presenceClaimed and m.presenceChoice<>invalid
            m.presenceLease=invalid
            sendPresence("release",m.presenceChoice.id,m.presenceSession)
        end if
        m.presenceChoice=invalid
        m.presenceClaimed=false
        if m.screen="profiles" then m.profileList.setFocus(true)
    end if
end sub

sub acceptPresence()
    profile=m.presenceChoice
    if profile=invalid then return
    if m.presenceClaimed
        m.presenceLease={profile:profile.id,session:m.presenceSession,revision:m.state.revision}
    else
        m.presenceLease=invalid
    end if
    m.presenceChoice=invalid
    m.presenceClaimed=false
    commitProfile(profile)
end sub


sub closePresenceNotice()
    if m.presenceNotice<>invalid then m.presenceNotice.close=true
end sub

sub presenceNoticeClosed()
    m.top.dialog=invalid
    m.presenceNotice=invalid
    if m.screen="profiles" then m.profileList.setFocus(true)
end sub
