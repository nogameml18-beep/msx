sub init()
    for each id in ["headerRight","entry","entryTitle","entryMessage","entryCode","entryPin","entryAction","loginProvider","loginUser","loginPassword","loginSubmit","catalog","navigation","categories","catalogTitle","catalogStatus","homePanel","homeHeroArt","homeHeroTitle","homeHeroButton","homeShelfLabel","homeMoviesGrid","homeSeriesGrid","titles","paging","pageHint","livePreview","livePreviewTitle","livePreviewGuide","livePreviewProgress","selection","selectionTitle","selectionInfo","selectionSynopsis","selectionCast","selectionPoster","selectionBackdrop","selectionPlay","selectionSeasons","selectionFavorite","selectionBack","guidePanel","guideCurrent","guideTimes","guideProgress","guideNext","guideFullButton","dayGuidePanel","dayGuideTitle","dayGuideStatus","dayGuideTabs","dayGuideRows","dayGuideBack","guideGridPanel","guideGridStatus","guideGridRows","guideGridBack","profilePanel","profileStatus","profileList","profileCreate","profileEdit","profileAvatar","profileDelete","profileBack","episodePanel","episodeSeriesTitle","episodeStatus","seasonList","episodeHeading","episodeList","episodeDetail","episodeRetry","episodeBack","settingsPanel","settingsStatus","settingsList","settingsBack","listsPanel","listsStatus","listsList","listsSelect","listsRefresh","listsChange","listsBack","video","osd","osdTitle","osdCategory","osdClock","osdQuality","osdProgram","osdProgress","osdNext","osdHint","osdGuide","osdGuideRows","warm0","warm1","warm2","warm3","heartbeat","progressTimer","osdTimer","previewTimer","warmTimer"]
        m[id] = m.top.findNode(id)
    end for
    m.top.backgroundColor = "0x090810FF"
    m.entryAction.observeField("buttonSelected","onEntryAction")
    m.loginProvider.observeField("buttonSelected","editLoginProvider")
    m.loginUser.observeField("buttonSelected","editLoginUser")
    m.loginPassword.observeField("buttonSelected","editLoginPassword")
    m.loginSubmit.observeField("buttonSelected","submitLogin")
    m.navigation.observeField("itemSelected","onNavigation")
    m.categories.observeField("itemSelected","onCategory")
    m.titles.observeField("itemSelected","onTitle")
    m.homeHeroButton.observeField("buttonSelected","onHomeHero")
    m.homeMoviesGrid.observeField("itemSelected","onHomeMovieRank")
    m.homeSeriesGrid.observeField("itemSelected","onHomeSeriesRank")
    m.titles.observeField("itemFocused","onTitleFocused")
    m.paging.observeField("buttonSelected","onPage")
    m.selectionPlay.observeField("buttonSelected","onPlay")
    m.selectionSeasons.observeField("buttonSelected","onSeasons")
    m.selectionFavorite.observeField("buttonSelected","onFavorite")
    m.guideFullButton.observeField("buttonSelected","openDayGuide")
    m.dayGuideTabs.observeField("buttonSelected","onDayTab")
    m.dayGuideBack.observeField("buttonSelected","closeDayGuide")
    m.profileList.observeField("itemSelected","onProfile")
    m.profileList.observeField("itemFocused","onProfileFocused")
    m.profileCreate.observeField("buttonSelected","createProfile")
    m.profileEdit.observeField("buttonSelected","editProfile")
    m.profileAvatar.observeField("buttonSelected","cycleAvatar")
    m.profileDelete.observeField("buttonSelected","deleteProfile")
    m.profileBack.observeField("buttonSelected","closeProfiles")
    m.guideGridBack.observeField("buttonSelected","closeGuideGrid")
    m.guideGridRows.observeField("itemSelected","onGuideGridRow")
    m.settingsList.observeField("itemSelected","onSetting")
    m.settingsBack.observeField("buttonSelected","closeSettings")
    m.listsList.observeField("itemSelected","onListRow")
    m.listsSelect.observeField("buttonSelected","selectList")
    m.listsRefresh.observeField("buttonSelected","refreshList")
    m.listsChange.observeField("buttonSelected","changeList")
    m.listsBack.observeField("buttonSelected","closeLists")
    m.osdGuideRows.observeField("itemSelected","onOsdGuideRow")
    m.episodeList.observeField("itemFocused","onEpisodeFocused")
    m.selectionBack.observeField("buttonSelected","closeSelection")
    m.seasonList.observeField("itemSelected","onSeason")
    m.episodeList.observeField("itemSelected","onEpisode")
    m.episodeRetry.observeField("buttonSelected","retryEpisodes")
    m.episodeBack.observeField("buttonSelected","closeEpisodes")
    m.video.observeField("state","onVideoState")
    m.video.observeField("duration","onResumeDuration")
    m.heartbeat.observeField("fire","onHeartbeat")
    m.progressTimer.observeField("fire","onProgressTimer")
    m.osdTimer.observeField("fire","hideOsd")
    m.previewTimer.observeField("fire","loadLivePreview")
    m.warmTimer.observeField("fire","warmStep")
    m.heartbeat.control = "start"
    m.state = {status: "unknown"}
    m.serial = 0
    m.busy = false
    m.kind = ""
    m.homeKind="movie"
    m.homeRows=[]
    m.homeMovieRows=[]
    m.homeSeriesRows=[]
    m.homeHero=invalid
    m.homeFocus=-1
    m.homeFocusKind="movie"
    m.homeCache={}
    m.homePending=""
    m.loginFields={provider:"",username:"",password:""}
    m.parental={configured:false,enabled:false,unlocked:false}
    m.settings=WVSettingsClean(invalid)
    m.playlists=[]
    m.listIndex=0
    m.profileIndex=0
    m.liveRows=[]
    m.liveIndex=-1
    m.osdGuideOpen=false
    m.warmQueue=[]
    m.warmIndex=0
    m.searchRecent=[]
    registry=CreateObject("roRegistrySection","WhoVisionNativeRoku")
    savedRecent=registry.Read("search_recent")
    if savedRecent<>invalid
        parsed=ParseJson(savedRecent)
        if WVArray(parsed) then m.searchRecent=parsed
    end if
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
    m.detailSerial = 0
    m.personalRows = []
    m.pendingPlayItem=invalid
    m.playItem=invalid
    m.pendingProgress=invalid
    m.progressConflict=false
    m.playing = false
    m.screen = "entry"
    m.navigation.content = labels(["Início","Ao vivo","Filmes","Séries","Buscar","Favoritos","Continuar assistindo","Perfis","Configurações","Listas","Guia","Atualizar lista","Futebol / Esportes"])
    m.categories.content = labels(["Todos"])
    m.loginProvider.setFocus(true)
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
            m.homeShelfLabel.text="Seleção indisponível • tente novamente"
            loadNextHomeShelf()
        else if result.action = "play" and m.screen = "selection"
            m.selectionInfo.text = result.message
        else if (result.action = "cloud" or result.action = "favorite") and m.screen = "selection"
            m.selectionInfo.text = result.message
        else if result.action="login"
            showEntry(loginFailureMessage(result))
            if WVMap(result.login) and result.login.clearPassword then m.loginFields.password=""
            paintLoginFields()
            m.loginSubmit.setFocus(true)
        else if result.action="details" and m.screen="selection"
            m.selectionSynopsis.text="Sinopse não disponibilizada pela lista."
        else if result.action="parental"
            m.settingsStatus.text=result.message
            if m.screen="settings" then m.settingsList.setFocus(true)
        else if (result.action="playlists" or result.action="playlist-select" or result.action="playlist-refresh") and m.screen="lists"
            stage=""
            if WVText(result.stage)<>"" then stage="Etapa: "+WVImportStageLabel(result.stage)+" • "
            m.listsStatus.text=stage+result.message
            m.listsList.setFocus(true)
        else if (result.action="profile-change" or result.action="settings-change")
            if m.screen="profiles" then m.profileStatus.text=result.message
            if m.screen="settings" then m.settingsStatus.text=result.message
        else if result.action="guide-grid" and m.screen="guide-grid"
            m.guideGridStatus.text=result.message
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
    if result.parental_unlocked <> invalid then m.parental.unlocked = result.parental_unlocked
    if result.state <> invalid then m.state = result.state
    if not WVReady(m.state)
        stopVideo()
        if result.action = "login"
            m.loginFields.password = ""
            showEntry("Lista conectada e importando. Aguarde a sincronização e toque em Atualizar conexão.")
        else if result.action = "playlist-detach"
            m.cloud = invalid
            m.homeCache = {}
            m.profileId = ""
            showEntry("Lista desconectada. Entre com código do provedor, usuário e senha da nova lista.")
        else
            showEntry("")
        end if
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
        m.parental.unlocked=false
        stopVideo()
        showHome()
        return
    end if
    if result.action = "login"
        m.loginFields.password = ""
        paintLoginFields()
        showHome()
    else if result.action = "parental"
        m.parental = result.parental
        if m.screen = "settings"
            m.settingsStatus.text = parentalLabel()
            drawSettings()
        end if
        if m.parental.unlocked then m.catalogStatus.text = "Controle parental desbloqueado nesta sessão."
    else if result.action = "playlists" or result.action = "playlist-select"
        m.playlists = result.playlists
        drawLists()
        if result.action = "playlist-select"
            m.cloud = invalid
            m.homeCache = {}
            m.listsStatus.text = "Lista selecionada. Catálogo atualizado."
        end if
    else if result.action = "playlist-refresh"
        m.cloud = invalid
        m.homeCache = {}
        if m.screen = "lists"
            m.listsStatus.text = "Lista atualizada (" + WVImportStageLabel(WVText(result.stage)) + ")."
            request({action:"playlists"})
        else
            showHome()
        end if
    else if result.action = "playlist-detach"
        m.cloud = invalid
        m.homeCache = {}
        m.profileId = ""
        showEntry("Lista desconectada. Entre com código do provedor, usuário e senha da nova lista.")
    else if result.action = "details" and m.screen = "selection"
        paintDetails(result.details)
    else if result.action = "guide-grid" and m.screen = "guide-grid"
        drawGuideGrid(result.guide_rows)
    else if result.action = "profile-change"
        m.cloud = result.cloud
        stillExists = false
        for each profile in m.cloud.profiles
            if profile.id = m.profileId then stillExists = true
        end for
        if not stillExists
            m.profileId = ""
            m.profileName = ""
        end if
        m.profileStatus.text = "Perfis atualizados."
        showProfiles()
    else if result.action = "settings-change"
        m.cloud = result.cloud
        applyCloudSettings()
        if m.screen = "settings"
            m.settingsStatus.text = "Configurações salvas na nuvem."
            drawSettings()
        end if
    else if result.action = "progress"
        m.cloud=result.cloud
        if WVArray(m.cloud.conflicts) and m.cloud.conflicts.Count()>0
            m.progressConflict=true
            m.pendingProgress=invalid
        end if
    else if result.action = "cloud"
        m.cloud = result.cloud
        applyCloudSettings()
        onCloudLoaded()
    else if result.action = "favorite"
        m.cloud = result.cloud
        if m.screen = "selection"
            refreshFavoriteButton()
            if result.message <> invalid then m.selectionInfo.text = result.message
        end if
    else if result.action="status" and m.screen="catalog" and m.kind=""
        loadHomeShelves()
    else if result.action = "search" and m.screen = "catalog" and m.kind="search"
        applySearch(result)
    else if result.action = "day-guide" and m.screen = "day-guide"
        m.guideDays=result.days
        drawDay(0)
    else if result.action="home" and m.screen="catalog" and m.kind=""
        applyHome(result.kind, result.home)
        loadNextHomeShelf()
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
    m.settingsPanel.visible = false
    m.listsPanel.visible = false
    m.guideGridPanel.visible = false
    m.osd.visible = false
    m.video.visible = false
    m.entryTitle.text = "Entrar no WhoVision"
    status = WVText(m.state.status)
    if status = "unregistered" or status = "pending" or status = "unknown"
        m.entryMessage.text = "Aparelho novo? Informe o código do provedor, usuário e senha da sua lista. O vínculo e a ativação mensal são automáticos, sem pré-cadastro no painel."
        m.entryAction.text = "Usar código de vínculo"
    else if status = "expired" or status = "blocked"
        m.entryMessage.text = "Sua assinatura não está ativa. Se a lista foi trocada, entre com o novo código do provedor, usuário e senha."
        m.entryAction.text = "Atualizar conexão"
    else
        m.entryMessage.text = "Aguardando uma lista autorizada ou a confirmação do serviço. Você também pode entrar com código do provedor, usuário e senha."
        m.entryAction.text = "Atualizar conexão"
    end if
    if message <> "" then m.entryMessage.text = message
    mac = WVText(m.state.mac)
    pin = WVText(m.state.pairing_pin)
    m.entryCode.text = ""
    m.entryPin.text = ""
    if mac <> "" then m.entryCode.text = "Identificador da instalação: " + mac
    if pin <> "" then m.entryPin.text = "Código de vínculo: " + pin
    paintLoginFields()
    m.loginProvider.setFocus(true)
end sub

sub paintLoginFields()
    provider = m.loginFields.provider
    if provider = "" then provider = "toque para informar"
    user = m.loginFields.username
    if user = "" then user = "toque para informar"
    pass = "toque para informar"
    if m.loginFields.password <> "" then pass = "••••••••"
    m.loginProvider.text = "Código do provedor: " + provider
    m.loginUser.text = "Usuário: " + user
    m.loginPassword.text = "Senha: " + pass
end sub

sub editLoginField(field as String, title as String, secure as Boolean)
    dialog = CreateObject("roSGNode","KeyboardDialog")
    dialog.title = title
    dialog.message = "Use o controle remoto para digitar e confirme."
    dialog.buttons = ["Confirmar","Cancelar"]
    if secure
        dialog.secureMode = true
        dialog.text = ""
    else
        dialog.text = m.loginFields[field]
    end if
    dialog.observeField("buttonSelected","onLoginFieldDone")
    dialog.observeField("wasClosed","loginFieldClosed")
    m.loginDialog = dialog
    m.loginField = field
    m.top.dialog = dialog
end sub

sub editLoginProvider()
    editLoginField("provider","Código do provedor",false)
end sub
sub editLoginUser()
    editLoginField("username","Usuário da lista",false)
end sub
sub editLoginPassword()
    editLoginField("password","Senha da lista",true)
end sub

sub onLoginFieldDone()
    dialog = m.loginDialog
    if dialog = invalid then return
    if dialog.buttonSelected = 0
        value = WVText(dialog.text)
        if m.loginField <> "password" then value = value.Trim()
        if value <> "" or m.loginField <> "password" then m.loginFields[m.loginField] = value
        paintLoginFields()
    end if
    dialog.close = true
end sub

sub loginFieldClosed()
    m.top.dialog = invalid
    m.loginDialog = invalid
    if m.screen = "entry" then m.loginSubmit.setFocus(true)
end sub

sub submitLogin()
    if m.busy then return
    if m.loginFields.provider = "" or m.loginFields.username = "" or m.loginFields.password = ""
        m.entryMessage.text = "Informe código do provedor, usuário e senha para entrar."
        return
    end if
    m.entryMessage.text = "Conectando ao provedor e importando sua lista… isso pode levar alguns minutos na primeira vez."
    request({action:"login",provider:m.loginFields.provider,username:m.loginFields.username,password:m.loginFields.password})
end sub

function loginFailureMessage(result as Object) as String
    stage = WVText(result.stage)
    prefix = ""
    if stage <> "" and stage <> "failed" then prefix = "Etapa: " + WVImportStageLabel(stage) + " • "
    if WVMap(result.login)
        if result.login.kind = "credential" then return prefix + result.message + " Confira usuário e senha."
        if result.login.kind = "license" then return prefix + result.message
        if result.login.kind = "rate" then return prefix + result.message + " Aguarde e toque em Entrar novamente; seus dados foram mantidos."
        if result.login.kind = "importing" then return prefix + result.message
    end if
    return prefix + result.message + " Seus dados foram mantidos; toque em Entrar para tentar novamente."
end function

sub showHome()
    m.screen = "catalog"
    m.kind = ""
    m.entry.visible = false
    m.catalog.visible = true
    m.selection.visible = false
    m.episodePanel.visible = false
    m.profilePanel.visible = false
    m.dayGuidePanel.visible = false
    m.settingsPanel.visible = false
    m.listsPanel.visible = false
    m.guideGridPanel.visible = false
    m.homePanel.visible = true
    m.livePreview.visible = false
    m.pageHint.visible = false
    m.titles.visible = false
    m.paging.visible = false
    m.catalogTitle.text = "Início"
    m.catalogStatus.text = "Conectado • Lista autorizada pelo serviço"
    if m.profileName <> "" then m.catalogStatus.text = "Perfil: " + m.profileName + " • Conectado"
    if m.parental.unlocked then m.catalogStatus.text = m.catalogStatus.text + " • Parental desbloqueado"
    m.categories.content = labels(["Todos"])
    m.navigation.setFocus(true)
    loadHomeShelves()
end sub

sub loadHomeShelves()
    ' Both Top 10 shelves at once (paridade Home): movies, then series.
    m.homePending = "movie"
    loadNextHomeShelf()
end sub

sub loadNextHomeShelf()
    if m.busy or m.screen <> "catalog" or m.kind <> "" then return
    kind = m.homePending
    if kind = "" then return
    cached = m.homeCache[kind]
    now = CreateObject("roDateTime").AsSeconds()
    if cached <> invalid and cached.revision = m.state.revision and now - cached.at < 90
        applyHome(kind, cached.home)
        if cached.home.refreshing <> true
            if kind = "movie"
                m.homePending = "series"
                loadNextHomeShelf()
            else
                m.homePending = ""
            end if
            return
        end if
    end if
    if kind = "movie"
        m.homePending = "series"
    else
        m.homePending = ""
    end if
    request({action:"home",kind:kind})
end sub

sub applyHome(kind as String, home as Object)
    if not WVMap(home) then return
    m.homeCache[kind] = {revision:m.state.revision,at:CreateObject("roDateTime").AsSeconds(),home:home}
    root = CreateObject("roSGNode","ContentNode")
    for i = 0 to home.top.Count() - 1
        item = home.top[i]
        node = root.createChild("ContentNode")
        node.title = item.name
        node.description = (i + 1).ToStr()
        node.HDPosterUrl = item.artwork
    end for
    if kind = "movie"
        m.homeMovieRows = home.top
        m.homeMoviesGrid.content = root
    else
        m.homeSeriesRows = home.top
        m.homeSeriesGrid.content = root
    end if
    m.homeRows = m.homeMovieRows
    m.homeShelfLabel.text = "Top 10 filmes • Top 10 séries • somente títulos da sua lista"
    if m.homeMovieRows.Count() = 0 and m.homeSeriesRows.Count() = 0 then m.homeShelfLabel.text = "Seleção ainda indisponível nesta lista"
    if home.refreshing = true then m.homeShelfLabel.text = "Atualizando seleção da sua lista…"
    if kind = "movie" and home.hero <> invalid
        m.homeHero = home.hero
        m.homeHeroTitle.text = home.hero.name
        m.homeHeroArt.uri = home.hero.backdrop
        if home.hero.backdrop = "" then m.homeHeroArt.uri = home.hero.artwork
        m.homeHeroButton.text = "Ver detalhes"
    end if
    warmArtwork(WVArtworkWarmPlan(home.top, 20))
end sub

sub onHomeMovieRank()
    if m.busy then return
    i = m.homeMoviesGrid.itemSelected
    if i < 0 or i >= m.homeMovieRows.Count() then return
    m.homeFocus = i
    m.homeFocusKind = "movie"
    openSelected(m.homeMovieRows[i])
end sub
sub onHomeSeriesRank()
    if m.busy then return
    i = m.homeSeriesGrid.itemSelected
    if i < 0 or i >= m.homeSeriesRows.Count() then return
    m.homeFocus = i
    m.homeFocusKind = "series"
    openSelected(m.homeSeriesRows[i])
end sub
sub onHomeHero()
    if m.busy then return
    if m.homeHero <> invalid
        m.homeFocus = -1
        openSelected(m.homeHero)
    else
        m.navigation.setFocus(true)
    end if
end sub

sub warmArtwork(urls as Object)
    for each url in urls
        m.warmQueue.Push(url)
    end for
    if m.warmQueue.Count() > 60
        trimmed = []
        for i = m.warmQueue.Count() - 60 to m.warmQueue.Count() - 1
            trimmed.Push(m.warmQueue[i])
        end for
        m.warmQueue = trimmed
    end if
    if m.warmQueue.Count() > 0 then m.warmTimer.control = "start"
end sub

sub warmStep()
    ' Bounded poster warm-up: 4 hidden posters cycle the queue so covers
    ' are in the Roku image cache before the user scrolls to them.
    if m.warmQueue.Count() = 0
        m.warmTimer.control = "stop"
        return
    end if
    posters = [m.warm0, m.warm1, m.warm2, m.warm3]
    for each poster in posters
        if m.warmQueue.Count() > 0
            poster.uri = m.warmQueue.Shift()
        end if
    end for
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
        openSettings()
        return
    else if selected = 9
        openLists()
        return
    else if selected = 10
        openGuideGrid()
        return
    else if selected = 11
        m.catalogStatus.text = "Atualizando a lista…"
        request({action:"playlist-refresh",playlist:WVText(m.state.playlist_id)})
        return
    end if
    kinds = ["","live","movie","series"]
    if selected = 12
        m.kind = "sport"
        m.catalogTitle.text = "Futebol e esportes"
    else
        if selected < 1 or selected > 3 then return
        m.kind = kinds[selected]
        m.catalogTitle.text = ["","Ao vivo","Filmes","Séries"][selected]
    end if
    m.homePanel.visible = false
    m.livePreview.visible = false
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
                if category.adult = true then name = "🔒 " + name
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
    if m.kind = "live" or m.kind = "sport" then m.liveRows = m.items
    root = CreateObject("roSGNode","ContentNode")
    for each item in m.items
        node = root.createChild("ContentNode")
        node.title = item.name
        node.HDPosterUrl = item.artwork
        node.description = "0"
        if item.resumePosition <> invalid and item.resumeDuration <> invalid
            node.description = WVProgressPercent(item.resumePosition, item.resumeDuration).ToStr()
        end if
        badge = ""
        if item.adult = true then badge = "🔒 "
        if m.kind = "search" or m.kind = "favorites" or m.kind = "continue"
            if item.kind = "live" then badge = badge + "AO VIVO"
            if item.kind = "movie" then badge = badge + "FILME"
            if item.kind = "series" then badge = badge + "SÉRIE"
            if item.kind = "episode" then badge = badge + "EPISÓDIO"
        end if
        node.shortDescriptionLine1 = badge
    end for
    warmArtwork(WVArtworkWarmPlan(m.items, 24))
    m.titles.content = root
    m.nextCursor = result.next
    m.catalogStatus.text = WVText(m.category.name) + " • " + m.items.Count().ToStr() + " nesta página"
    if result.partial = true then m.catalogStatus.text = "Catálogo parcial • selecione uma categoria"
    if m.items.Count() = 0 then m.catalogStatus.text = "Nenhum conteúdo disponível nesta página."
    if m.kind = "sport" and m.categoryRows.Count()=0 then m.catalogStatus.text = "Nenhuma categoria de esportes na sua lista autorizada."
    m.paging.visible = m.history.Count() > 0 or m.nextCursor <> invalid
    m.livePreview.visible = (m.kind = "live" or m.kind = "sport") and m.items.Count() > 0
    if m.livePreview.visible then scheduleLivePreview()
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
    m.selectedItem = item
    m.screen = "selection"
    m.selection.visible = true
    m.selectionTitle.text = item.name
    facts = []
    if WVText(item.year) <> "" then facts.Push(item.year)
    if WVText(item.category_name) <> "" then facts.Push(item.category_name)
    if WVText(item.genre) <> "" then facts.Push(item.genre)
    if WVText(item.rating) <> "" then facts.Push("Nota " + item.rating)
    if item.adult = true then facts.Push("🔒 Protegido")
    m.selectionInfo.text = joinText(facts, " • ")
    if m.selectionInfo.text = "" then m.selectionInfo.text = "WhoVision"
    m.selectionPoster.uri = WVText(item.artwork)
    m.selectionBackdrop.uri = WVText(item.backdrop)
    m.selectionSynopsis.text = WVText(item.plot)
    m.selectionCast.text = ""
    m.resumePosition = 0
    m.selectionPlay.visible = item.kind <> "series"
    m.selectionSeasons.visible = item.kind = "series"
    if item.resumePosition <> invalid
        m.resumePosition = item.resumePosition
        m.selectionPlay.text = "Continuar"
    else
        m.selectionPlay.text = "Assistir"
    end if
    m.guidePanel.visible = item.kind = "live"
    m.selectionSynopsis.visible = item.kind <> "live"
    m.selectionCast.visible = item.kind <> "live"
    if m.guidePanel.visible
        loadGuide()
    else if item.kind = "movie" or item.kind = "series"
        if m.selectionSynopsis.text = "" then m.selectionSynopsis.text = "Carregando sinopse e elenco da lista…"
        m.detailSerial = m.detailSerial + 1
        m.detailTask = CreateObject("roSGNode","ApiTask")
        m.detailTask.observeField("result","onDetailResult")
        m.detailTask.request = {action:"details",revision:m.state.revision,row:item,serial:m.detailSerial}
        m.detailTask.control = "run"
    end if
    refreshFavoriteButton()
    if item.kind = "series"
        m.selectionSeasons.setFocus(true)
    else
        m.selectionPlay.setFocus(true)
    end if
end sub

function joinText(parts as Object, separator as String) as String
    joined = ""
    for i = 0 to parts.Count() - 1
        if i > 0 then joined = joined + separator
        joined = joined + WVText(parts[i])
    end for
    return joined
end function

sub onDetailResult()
    if m.detailTask = invalid or m.screen <> "selection" then return
    result = m.detailTask.result
    if not WVMap(result) or result.serial <> m.detailSerial then return
    if result.ok
        paintDetails(result.details)
    else if m.selectionSynopsis.text = "Carregando sinopse e elenco da lista…"
        m.selectionSynopsis.text = "Sinopse não disponibilizada pela lista."
    end if
end sub

sub paintDetails(details as Object)
    if not WVMap(details) then return
    if details.title <> "" then m.selectionTitle.text = details.title
    facts = []
    if details.year <> "" then facts.Push(details.year)
    if details.genres <> "" then facts.Push(details.genres)
    if details.runtime <> "" then facts.Push(details.runtime)
    if details.rating <> "" then facts.Push("Nota " + details.rating)
    if details.certification <> "" then facts.Push(details.certification)
    if details.seasons <> "" then facts.Push(details.seasons + " temporada(s)")
    if facts.Count() > 0 then m.selectionInfo.text = joinText(facts, " • ")
    if details.overview <> ""
        m.selectionSynopsis.text = details.overview
    else
        m.selectionSynopsis.text = "Sinopse não disponibilizada pela lista."
    end if
    castLine = ""
    if details.cast <> "" then castLine = "Elenco: " + details.cast
    if details.directors <> ""
        if castLine <> "" then castLine = castLine + chr(10)
        castLine = castLine + "Direção: " + details.directors
    end if
    m.selectionCast.text = castLine
    if details.poster <> "" then m.selectionPoster.uri = details.poster
    if details.backdrop <> "" then m.selectionBackdrop.uri = details.backdrop
end sub

sub onSeasons()
    if m.busy or m.selectedItem = invalid then return
    openEpisodes(m.selectedItem)
end sub

sub onTitleFocused()
    if m.kind = "live" or m.kind = "sport" then scheduleLivePreview()
end sub

sub scheduleLivePreview()
    if not m.livePreview.visible then return
    index = m.titles.itemFocused
    if index < 0 or index >= m.items.Count() then return
    m.livePreviewTitle.text = m.items[index].name
    m.livePreviewGuide.text = "Consultando programação…"
    m.livePreviewProgress.width = 0
    m.previewTimer.control = "stop"
    m.previewTimer.control = "start"
end sub

sub loadLivePreview()
    if m.screen <> "catalog" or (m.kind <> "live" and m.kind <> "sport") then return
    index = m.titles.itemFocused
    if index < 0 or index >= m.items.Count() then return
    m.previewItem = m.items[index]
    m.guideSerial = m.guideSerial + 1
    m.previewTask = CreateObject("roSGNode","ApiTask")
    m.previewTask.observeField("result","onPreviewResult")
    m.previewTask.request = {action:"guide",revision:m.state.revision,row:m.previewItem,serial:m.guideSerial}
    m.previewTask.control = "run"
end sub

sub onPreviewResult()
    if m.previewTask = invalid then return
    result = m.previewTask.result
    if not WVMap(result) or result.serial <> m.guideSerial then return
    if m.screen <> "catalog" or not m.livePreview.visible then return
    if not result.ok or result.current = ""
        m.livePreviewGuide.text = "Programação indisponível na lista"
        return
    end if
    text = "AGORA " + result.times + " • " + result.current
    if result.next <> "" then text = text + "  |  A seguir " + result.next
    m.livePreviewGuide.text = text
    m.livePreviewProgress.width = 350 * result.percent / 100
end sub

sub onPlay()
    if m.busy or m.selectedItem = invalid then return
    m.selectionInfo.text = "Verificando autorização…"
    m.pendingPlayItem = m.selectedItem
    m.playReturn = "selection"
    if m.selectedItem.kind = "live"
        m.liveIndex = -1
        for i = 0 to m.liveRows.Count() - 1
            if WVSameRef(m.state, m.liveRows[i], m.selectedItem, m.parental.unlocked) then m.liveIndex = i
        end for
        if m.liveIndex < 0
            m.liveRows = [m.selectedItem]
            m.liveIndex = 0
        end if
    end if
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
    if m.playReturn = "" then m.playReturn = m.screen
    m.playItem = m.pendingPlayItem
    m.playFormat = result.format
    m.progressConflict = false
    m.pendingProgress = invalid
    m.progressTimer.control = "start"
    applyQuality()
    m.video.content = item
    m.video.visible = true
    m.catalog.visible = false
    m.selection.visible = false
    m.episodePanel.visible = false
    m.screen = "video"
    m.playing = true
    m.video.setFocus(true)
    m.video.control = "play"
    showOsd()
    if m.playItem <> invalid and m.playItem.kind = "live" then loadOsdGuide()
end sub

sub applyQuality()
    if m.settings.quality = "uhd"
        m.video.maxBandwidth = 25000
    else
        m.video.maxBandwidth = 0
    end if
end sub

sub stopVideo()
    if not m.playing then return
    m.playing = false
    m.progressTimer.control = "stop"
    m.osdTimer.control = "stop"
    m.osd.visible = false
    m.osdGuideOpen = false
    m.video.control = "stop"
    m.video.content = invalid
    m.video.visible = false
    if m.playReturn = "episodes"
        m.catalog.visible = false
        m.episodePanel.visible = true
        m.screen = "episodes"
        restoreEpisodeFocus()
    else if m.playReturn = "selection"
        m.catalog.visible = true
        m.selection.visible = true
        m.screen = "selection"
        m.selectionPlay.setFocus(true)
    else
        m.catalog.visible = true
        m.screen = "catalog"
        restoreCatalogFocus()
    end if
    m.playReturn = ""
end sub

sub onVideoState()
    if not m.playing then return
    onResumeDuration()
    if m.video.state = "paused" then captureProgress(false)
    if m.video.state = "finished" or m.video.state = "error"
        finished = m.video.state = "finished"
        captureProgress(finished)
        nextEpisode = invalid
        if finished and m.settings.marathon and m.playItem <> invalid and m.playItem.kind = "episode" and m.episodeRows.Count() > 0
            if m.episodeIndex + 1 < m.episodeRows.Count() then nextEpisode = m.episodeRows[m.episodeIndex + 1]
        end if
        stopVideo()
        if nextEpisode <> invalid
            m.episodeIndex = m.episodeIndex + 1
            m.episodeStatus.text = "Maratona: próximo episódio…"
            m.pendingPlayItem = nextEpisode
            m.playReturn = "episodes"
            request({action:"play",row:nextEpisode})
        else if m.screen = "episodes"
            m.episodeStatus.text = "Reprodução encerrada. Selecione outro episódio."
        else
            m.catalogStatus.text = "Reprodução encerrada. Se necessário, escolha outro conteúdo."
        end if
    end if
end sub

sub showOsd()
    if m.screen <> "video" then return
    m.osd.visible = true
    title = ""
    category = ""
    if m.playItem <> invalid
        title = m.playItem.name
        category = WVText(m.playItem.category_name)
        if category = "" then category = WVText(m.playItem.group)
        if m.playItem.kind = "live" then category = "AO VIVO • " + category
        if m.playItem.kind = "episode" then category = WVText(m.playItem.seriesName) + " • T" + WVText(m.playItem.season) + " E" + WVText(m.playItem.episode)
    end if
    m.osdTitle.text = title
    m.osdCategory.text = category
    clock = ""
    if m.settings.timing
        now = CreateObject("roDateTime")
        now.ToLocalTime()
        clock = right("0" + now.GetHours().ToStr(), 2) + ":" + right("0" + now.GetMinutes().ToStr(), 2)
    end if
    m.osdClock.text = clock
    quality = "Automática"
    if m.settings.quality = "uhd" then quality = "UHD"
    m.osdQuality.text = quality + " • " + ucase(WVText(m.playFormat))
    if m.playItem <> invalid and m.playItem.kind = "live"
        m.osdHint.text = "↑↓ trocar canal • OK mostrar/ocultar • * guia de canais • Voltar sair"
    else
        m.osdHint.text = "◀▶ avançar/voltar 30s • OK mostrar/ocultar • Play/Pause • Voltar sair"
        position = m.video.position
        duration = m.video.duration
        if duration <> invalid and duration > 0
            m.osdProgram.text = formatClock(position) + " / " + formatClock(duration)
            m.osdProgress.width = 1748 * WVProgressPercent(position, duration) / 100
        end if
    end if
    m.osdTimer.control = "stop"
    m.osdTimer.control = "start"
end sub

function formatClock(seconds as Dynamic) as String
    total = 0
    if type(seconds) = "Integer" or type(seconds) = "roInt" or type(seconds) = "Float" or type(seconds) = "Double" then total = int(seconds)
    hours = int(total / 3600)
    minutes = int((total - hours * 3600) / 60)
    secs = total - hours * 3600 - minutes * 60
    return hours.ToStr() + ":" + right("0" + minutes.ToStr(), 2) + ":" + right("0" + secs.ToStr(), 2)
end function

sub hideOsd()
    m.osd.visible = false
    m.osdGuide.visible = false
    m.osdGuideOpen = false
    if m.screen = "video" then m.video.setFocus(true)
end sub

sub loadOsdGuide()
    m.osdProgram.text = "Consultando programação…"
    m.osdNext.text = ""
    m.osdProgress.width = 0
    m.guideSerial = m.guideSerial + 1
    m.osdTask = CreateObject("roSGNode","ApiTask")
    m.osdTask.observeField("result","onOsdGuideResult")
    m.osdTask.request = {action:"guide",revision:m.state.revision,row:m.playItem,serial:m.guideSerial}
    m.osdTask.control = "run"
end sub

sub onOsdGuideResult()
    if m.osdTask = invalid or m.screen <> "video" then return
    result = m.osdTask.result
    if not WVMap(result) or result.serial <> m.guideSerial then return
    if not result.ok or result.current = ""
        m.osdProgram.text = "Programação indisponível na lista"
        return
    end if
    m.osdProgram.text = "AGORA " + result.times + " • " + result.current
    m.osdProgress.width = 1748 * result.percent / 100
    m.osdNext.text = ""
    if result.next <> "" then m.osdNext.text = "A SEGUIR • " + result.next
end sub

sub toggleOsdGuide()
    if m.playItem = invalid or m.playItem.kind <> "live" then return
    m.osdGuideOpen = not m.osdGuideOpen
    m.osd.visible = true
    m.osdGuide.visible = m.osdGuideOpen
    if m.osdGuideOpen
        names = []
        for i = 0 to m.liveRows.Count() - 1
            label = m.liveRows[i].name
            if i = m.liveIndex then label = "● ASSISTINDO  " + label
            names.Push(label)
        end for
        m.osdGuideRows.content = labels(names)
        if m.liveIndex >= 0 then m.osdGuideRows.jumpToItem = m.liveIndex
        m.osdGuideRows.setFocus(true)
        m.osdTimer.control = "stop"
    else
        m.video.setFocus(true)
        showOsd()
    end if
end sub

sub onOsdGuideRow()
    index = m.osdGuideRows.itemSelected
    if index < 0 or index >= m.liveRows.Count() then return
    zapTo(index)
end sub

sub zap(delta as Integer)
    if m.busy or m.liveRows.Count() = 0 then return
    zapTo(WVZappingIndex(m.liveIndex, delta, m.liveRows.Count()))
end sub

sub zapTo(index as Integer)
    if index < 0 or index >= m.liveRows.Count() then return
    m.liveIndex = index
    m.catalogIndex = index
    m.selectedItem = m.liveRows[index]
    m.pendingPlayItem = m.liveRows[index]
    m.osdGuide.visible = false
    m.osdGuideOpen = false
    m.osd.visible = true
    m.osdTitle.text = m.liveRows[index].name
    m.osdProgram.text = "Trocando de canal…"
    m.video.setFocus(true)
    request({action:"play",row:m.liveRows[index]})
end sub

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false
    if m.top.dialog<>invalid then return false
    if key = "back"
        if m.screen = "video" and m.osdGuideOpen
            toggleOsdGuide()
            return true
        else if m.screen = "settings"
            closeSettings()
            return true
        else if m.screen = "lists"
            closeLists()
            return true
        else if m.screen = "guide-grid"
            closeGuideGrid()
            return true
        else if m.screen = "video"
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
    if m.screen = "video"
        if m.osdGuideOpen then return false
        if key = "OK"
            if m.osd.visible
                hideOsd()
            else
                showOsd()
            end if
            return true
        else if key = "options"
            toggleOsdGuide()
            return true
        else if key = "up" and m.playItem <> invalid and m.playItem.kind = "live"
            zap(1)
            return true
        else if key = "down" and m.playItem <> invalid and m.playItem.kind = "live"
            zap(-1)
            return true
        else if key = "right" or key = "fastforward"
            if m.video.duration <> invalid and m.video.duration > 0 then m.video.seek = m.video.position + 30
            showOsd()
            return true
        else if key = "left" or key = "rewind"
            target = m.video.position - 30
            if target < 0 then target = 0
            m.video.seek = target
            showOsd()
            return true
        else if key = "play"
            if m.video.state = "playing"
                m.video.control = "pause"
            else
                m.video.control = "play"
            end if
            showOsd()
            return true
        end if
        return false
    end if
    if m.screen = "entry"
        if key = "down"
            if m.loginProvider.hasFocus()
                m.loginUser.setFocus(true)
            else if m.loginUser.hasFocus()
                m.loginPassword.setFocus(true)
            else if m.loginPassword.hasFocus()
                m.loginSubmit.setFocus(true)
            end if
            return true
        else if key = "up"
            if m.loginSubmit.hasFocus() or m.entryAction.hasFocus()
                m.loginPassword.setFocus(true)
            else if m.loginPassword.hasFocus()
                m.loginUser.setFocus(true)
            else if m.loginUser.hasFocus()
                m.loginProvider.setFocus(true)
            end if
            return true
        else if key = "right" and m.loginSubmit.hasFocus()
            m.entryAction.setFocus(true)
            return true
        else if key = "left" and m.entryAction.hasFocus()
            m.loginSubmit.setFocus(true)
            return true
        end if
        return false
    end if
    if m.screen = "settings" or m.screen = "lists" or m.screen = "guide-grid"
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
            if m.selectionSeasons.visible
                m.selectionSeasons.setFocus(true)
            else
                m.selectionFavorite.setFocus(true)
            end if
            return true
        else if key = "right" and m.selectionSeasons.hasFocus()
            m.selectionFavorite.setFocus(true)
            return true
        else if key = "right" and m.selectionFavorite.hasFocus()
            m.selectionBack.setFocus(true)
            return true
        else if key = "left" and m.selectionBack.hasFocus()
            m.selectionFavorite.setFocus(true)
            return true
        else if key = "left" and m.selectionFavorite.hasFocus()
            if m.selectionSeasons.visible
                m.selectionSeasons.setFocus(true)
            else
                m.selectionPlay.setFocus(true)
            end if
            return true
        else if key = "left" and m.selectionSeasons.hasFocus()
            m.selectionBack.setFocus(true)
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
        if key = "right" and m.profileList.hasFocus()
            m.profileCreate.setFocus(true)
            return true
        else if key = "left" and not m.profileList.hasFocus()
            m.profileList.setFocus(true)
            return true
        else if key = "down"
            if m.profileCreate.hasFocus()
                m.profileEdit.setFocus(true)
            else if m.profileEdit.hasFocus()
                m.profileAvatar.setFocus(true)
            else if m.profileAvatar.hasFocus()
                m.profileDelete.setFocus(true)
            else if m.profileDelete.hasFocus()
                m.profileBack.setFocus(true)
            end if
            return true
        else if key = "up"
            if m.profileBack.hasFocus()
                m.profileDelete.setFocus(true)
            else if m.profileDelete.hasFocus()
                m.profileAvatar.setFocus(true)
            else if m.profileAvatar.hasFocus()
                m.profileEdit.setFocus(true)
            else if m.profileEdit.hasFocus()
                m.profileCreate.setFocus(true)
            end if
            return true
        end if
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
        else if key="left" and m.homeHeroButton.hasFocus()
            m.navigation.setFocus(true)
            return true
        else if key="down" and m.homeHeroButton.hasFocus() and m.homeMovieRows.Count()>0
            m.homeMoviesGrid.setFocus(true)
            return true
        else if key="up" and (m.homeMoviesGrid.hasFocus() or m.homeSeriesGrid.hasFocus())
            m.homeHeroButton.setFocus(true)
            return true
        else if key="right" and m.homeMoviesGrid.hasFocus() and m.homeMoviesGrid.itemFocused mod 2=1 and m.homeSeriesRows.Count()>0
            m.homeSeriesGrid.jumpToItem=m.homeMoviesGrid.itemFocused-1
            m.homeSeriesGrid.setFocus(true)
            return true
        else if key="left" and m.homeSeriesGrid.hasFocus() and m.homeSeriesGrid.itemFocused mod 2=0 and m.homeMovieRows.Count()>0
            m.homeMoviesGrid.jumpToItem=m.homeSeriesGrid.itemFocused+1
            m.homeMoviesGrid.setFocus(true)
            return true
        else if key="left" and m.homeMoviesGrid.hasFocus() and m.homeMoviesGrid.itemFocused mod 2=0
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
        if m.homeFocus>=0 and m.homeFocusKind="series" and m.homeFocus<m.homeSeriesRows.Count()
            m.homeSeriesGrid.jumpToItem=m.homeFocus
            m.homeSeriesGrid.setFocus(true)
        else if m.homeFocus>=0 and m.homeFocus<m.homeMovieRows.Count()
            m.homeMoviesGrid.jumpToItem=m.homeFocus
            m.homeMoviesGrid.setFocus(true)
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
    if m.seriesItem <> invalid and m.selectedItem <> invalid and m.selectedItem.kind = "series"
        m.screen = "selection"
        m.selection.visible = true
        m.selectionSeasons.setFocus(true)
    else
        m.screen = "catalog"
        restoreCatalogFocus()
    end if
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
        label = prefix + row.name
        if WVText(row.duration) <> "" then label = label + "  •  " + row.duration
        if row.resumePosition <> invalid and row.resumeDuration <> invalid
            label = label + "  •  " + WVProgressPercent(row.resumePosition,row.resumeDuration).ToStr() + "% assistido"
        end if
        episodeNames.Push(label)
    end for
    m.episodeDetail.text = ""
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

sub onEpisodeFocused()
    index = m.episodeList.itemFocused
    if index < 0 or index >= m.episodeRows.Count() then return
    row = m.episodeRows[index]
    text = row.name
    if WVText(row.plot) <> "" then text = text + " — " + row.plot
    if WVText(row.rating) <> "" then text = text + "  •  Nota " + row.rating
    m.episodeDetail.text = text
end sub

sub onEpisode()
    if m.busy or m.screen <> "episodes" then return
    i = m.episodeList.itemSelected
    if i < 0 or i >= m.episodeRows.Count() then return
    m.episodeIndex = i
    m.resumePosition = 0
    if m.episodeRows[i].resumePosition <> invalid then m.resumePosition = m.episodeRows[i].resumePosition
    m.episodeStatus.text = "Verificando autorização do episódio…"
    m.pendingPlayItem = m.episodeRows[i]
    m.playReturn = "episodes"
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
    if m.cloudIntent="settings"
        m.cloudIntent=""
        drawSettings()
        return
    end if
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
    m.settingsPanel.visible=false
    m.profileStatus.text="Escolha um perfil ou crie/edite/exclua perfis da conta."
    drawProfiles()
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
    record=WVCloudRecord(m.state,m.cloud,m.profileId,"favorite",m.selectedItem,m.parental.unlocked)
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
    record=WVCloudRecord(m.state,m.cloud,m.profileId,"favorite",m.selectedItem,m.parental.unlocked)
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
                    row.resumeDuration=record.value.duration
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
    record=WVCloudRecord(m.state,m.cloud,m.profileId,kind,row,m.parental.unlocked)
    if record<>invalid then records.Push(record)
    return {account:m.cloud.account,profiles:m.cloud.profiles,records:records}
end function

sub openSearch()
    dialog=CreateObject("roSGNode","KeyboardDialog")
    dialog.title="Buscar conteúdo"
    dialog.message="Digite o nome do filme, série ou canal."
    if m.searchRecent.Count() > 0 then dialog.message = dialog.message + " Recentes: " + joinText(m.searchRecent, ", ")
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
        m.searchRecent=WVSearchRecent(m.searchRecent,term)
        registry=CreateObject("roRegistrySection","WhoVisionNativeRoku")
        registry.Write("search_recent",FormatJson(m.searchRecent))
        registry.Flush()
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

' ---- Paridade: perfis CRUD, configurações, listas, grade, parental ----
function avatarSymbol(avatar as Integer) as String
    symbols = ["✦","●","◆","▲","♥","★"]
    index = avatar mod 6
    if index < 0 then index = 0
    return symbols[index]
end function

sub onProfileFocused()
    index = m.profileList.itemFocused
    if index >= 0 and m.cloud <> invalid and index < m.cloud.profiles.Count() then m.profileIndex = index
end sub

sub drawProfiles()
    names = []
    for each profile in m.cloud.profiles
        label = avatarSymbol(profile.avatar) + "  " + profile.name
        if profile.id = m.profileId then label = label + "  • atual"
        names.Push(label)
    end for
    m.profileList.content = labels(names)
end sub

sub profileCloudContext() as Object
    return {account:m.cloud.account,profiles:m.cloud.profiles,records:[],settings:m.cloud.settings}
end sub

sub createProfile()
    if m.busy or m.cloud = invalid then return
    if m.cloud.profiles.Count() >= 12
        m.profileStatus.text = "Limite de 12 perfis atingido."
        return
    end if
    editTextDialog("Nome do novo perfil", "", "profile-create")
end sub

sub editProfile()
    if m.busy or m.cloud = invalid then return
    if m.profileIndex < 0 or m.profileIndex >= m.cloud.profiles.Count() then return
    editTextDialog("Editar nome do perfil", m.cloud.profiles[m.profileIndex].name, "profile-edit")
end sub

sub cycleAvatar()
    if m.busy or m.cloud = invalid then return
    if m.profileIndex < 0 or m.profileIndex >= m.cloud.profiles.Count() then return
    profile = m.cloud.profiles[m.profileIndex]
    request({action:"profile-change",cloud:profileCloudContext(),profile:profile.id,name:profile.name,avatar:(profile.avatar + 1) mod 6,remove:false})
end sub

sub deleteProfile()
    if m.busy or m.cloud = invalid then return
    if m.profileIndex < 0 or m.profileIndex >= m.cloud.profiles.Count() then return
    profile = m.cloud.profiles[m.profileIndex]
    if profile.id = "principal"
        m.profileStatus.text = "O perfil Principal não pode ser excluído."
        return
    end if
    dialog = CreateObject("roSGNode","Dialog")
    dialog.title = "Excluir perfil"
    dialog.message = "Excluir " + profile.name + "? Favoritos e progresso deste perfil deixam de aparecer."
    dialog.buttons = ["Excluir","Cancelar"]
    dialog.observeField("buttonSelected","onDeleteProfileDialog")
    dialog.observeField("wasClosed","genericDialogClosed")
    m.genericDialog = dialog
    m.top.dialog = dialog
end sub

sub onDeleteProfileDialog()
    dialog = m.genericDialog
    if dialog = invalid then return
    confirmed = dialog.buttonSelected = 0
    dialog.close = true
    if confirmed and m.cloud <> invalid and m.profileIndex < m.cloud.profiles.Count()
        profile = m.cloud.profiles[m.profileIndex]
        request({action:"profile-change",cloud:profileCloudContext(),profile:profile.id,name:profile.name,avatar:profile.avatar,remove:true})
    end if
end sub

sub genericDialogClosed()
    m.top.dialog = invalid
    m.genericDialog = invalid
end sub

sub editTextDialog(title as String, initial as String, purpose as String)
    dialog = CreateObject("roSGNode","KeyboardDialog")
    dialog.title = title
    dialog.message = "Use o controle remoto para digitar e confirme."
    dialog.buttons = ["Confirmar","Cancelar"]
    dialog.text = initial
    dialog.observeField("buttonSelected","onTextDialogDone")
    dialog.observeField("wasClosed","textDialogClosed")
    m.textDialog = dialog
    m.textPurpose = purpose
    m.top.dialog = dialog
end sub

sub onTextDialogDone()
    dialog = m.textDialog
    if dialog = invalid then return
    confirmed = dialog.buttonSelected = 0
    value = WVText(dialog.text).Trim()
    purpose = m.textPurpose
    dialog.close = true
    if not confirmed or value = "" then return
    if purpose = "profile-create" and m.cloud <> invalid
        info = CreateObject("roDeviceInfo")
        ident = "p" + left(WVPresenceSession(info.GetRandomUUID()), 12)
        request({action:"profile-change",cloud:profileCloudContext(),profile:ident,name:value,avatar:m.cloud.profiles.Count() mod 6,remove:false})
    else if purpose = "profile-edit" and m.cloud <> invalid and m.profileIndex < m.cloud.profiles.Count()
        profile = m.cloud.profiles[m.profileIndex]
        request({action:"profile-change",cloud:profileCloudContext(),profile:profile.id,name:value,avatar:profile.avatar,remove:false})
    end if
end sub

sub textDialogClosed()
    m.top.dialog = invalid
    m.textDialog = invalid
end sub

sub applyCloudSettings()
    if m.cloud <> invalid and WVMap(m.cloud.settings)
        m.settings = WVSettingsClean(m.cloud.settings.value)
    end if
end sub

function parentalLabel() as String
    if m.parental.unlocked then return "Controle parental: desbloqueado nesta sessão"
    if m.parental.configured and m.parental.enabled then return "Controle parental: ativado e bloqueado"
    if m.parental.configured then return "Controle parental: PIN configurado, desativado"
    return "Controle parental: sem PIN configurado"
end function

sub openSettings()
    m.screen = "settings"
    m.catalog.visible = false
    m.settingsPanel.visible = true
    m.settingsStatus.text = "Carregando configurações da conta…"
    drawSettings()
    m.settingsList.setFocus(true)
    if m.cloud = invalid
        m.cloudIntent = "settings"
        request({action:"cloud"})
    end if
    requestParentalStatus()
end sub

sub requestParentalStatus()
    m.parentalTask = CreateObject("roSGNode","ApiTask")
    m.parentalTask.observeField("result","onParentalStatus")
    m.parentalTask.request = {action:"parental",phase:"status",pin:"",serial:7}
    m.parentalTask.control = "run"
end sub

sub onParentalStatus()
    if m.parentalTask = invalid then return
    result = m.parentalTask.result
    if WVMap(result) and result.ok and WVMap(result.parental)
        m.parental = result.parental
        if m.screen = "settings"
            m.settingsStatus.text = parentalLabel()
            drawSettings()
        end if
    end if
end sub

sub drawSettings()
    quality = "Automática"
    if m.settings.quality = "uhd" then quality = "UHD"
    bufferLabel = m.settings.buffer
    if bufferLabel = "fast" then bufferLabel = "Rápido"
    if bufferLabel = "normal" then bufferLabel = "Normal"
    if bufferLabel = "stable" then bufferLabel = "Estável"
    fit = "Inteira (sem corte)"
    if m.settings.fit = "cover" then fit = "Preencher tela"
    timing = "Desligado"
    if m.settings.timing then timing = "Ligado"
    marathon = "Desligada"
    if m.settings.marathon then marathon = "Ligada"
    profile = m.profileName
    if profile = "" then profile = "nenhum selecionado"
    rows = [
        "Perfil atual: " + profile,
        "Qualidade de reprodução: " + quality,
        "Buffer: " + bufferLabel,
        "Ajuste de tela: " + fit,
        "Relógio no player: " + timing,
        "Maratona (próximo episódio automático): " + marathon,
        parentalLabel(),
        "Desbloquear conteúdo protegido (PIN)",
        "Bloquear agora",
        "Configurar / trocar PIN parental",
        "Ativar / desativar controle parental",
        "Minhas listas",
        "Atualizar lista agora",
        "Sair da lista / trocar de conta",
        "Aparelho: " + WVText(m.state.mac) + " • Lista: " + WVText(m.state.catalog_mode),
        "WhoVision Roku 0.2.0 • Atualizar conexão"
    ]
    m.settingsList.content = labels(rows)
end sub

sub saveSettings()
    if m.cloud = invalid
        m.settingsStatus.text = "Configurações locais aplicadas; nuvem indisponível agora."
        drawSettings()
        return
    end if
    request({action:"settings-change",cloud:profileCloudContext(),settings:m.settings})
end sub

sub onSetting()
    if m.busy then return
    index = m.settingsList.itemSelected
    if index = 0
        m.settingsPanel.visible = false
        selectCloud("profiles")
    else if index = 1
        if m.settings.quality = "auto"
            m.settings.quality = "uhd"
        else
            m.settings.quality = "auto"
        end if
        applyQuality()
        saveSettings()
    else if index = 2
        if m.settings.buffer = "fast"
            m.settings.buffer = "normal"
        else if m.settings.buffer = "normal"
            m.settings.buffer = "stable"
        else
            m.settings.buffer = "fast"
        end if
        saveSettings()
    else if index = 3
        if m.settings.fit = "contain"
            m.settings.fit = "cover"
        else
            m.settings.fit = "contain"
        end if
        saveSettings()
    else if index = 4
        m.settings.timing = not m.settings.timing
        saveSettings()
    else if index = 5
        m.settings.marathon = not m.settings.marathon
        saveSettings()
    else if index = 7
        pinDialog("Desbloquear com PIN", "unlock")
    else if index = 8
        request({action:"parental",phase:"lock",pin:""})
    else if index = 9
        if m.parental.configured
            pinDialog("PIN atual", "change-current")
        else
            pinDialog("Criar PIN de 4 dígitos", "setup")
        end if
    else if index = 10
        if m.parental.enabled
            pinDialog("PIN para desativar", "disable")
        else
            pinDialog("PIN para ativar", "enable")
        end if
    else if index = 11
        m.settingsPanel.visible = false
        openLists()
    else if index = 12
        m.settingsStatus.text = "Atualizando a lista…"
        request({action:"playlist-refresh",playlist:WVText(m.state.playlist_id)})
    else if index = 13
        confirmDetach()
    else if index = 15
        m.settingsPanel.visible = false
        request({action:"status"})
        showHome()
    end if
end sub

sub closeSettings()
    m.settingsPanel.visible = false
    showHome()
end sub

sub pinDialog(title as String, purpose as String)
    dialog = CreateObject("roSGNode","PinDialog")
    dialog.title = title
    dialog.message = "Informe o PIN de 4 dígitos do controle parental."
    dialog.pinLength = 4
    dialog.buttons = ["Confirmar","Cancelar"]
    dialog.observeField("buttonSelected","onPinDone")
    dialog.observeField("wasClosed","pinDialogClosed")
    m.pinDialogNode = dialog
    m.pinPurpose = purpose
    m.top.dialog = dialog
end sub

sub onPinDone()
    dialog = m.pinDialogNode
    if dialog = invalid then return
    confirmed = dialog.buttonSelected = 0
    pin = WVText(dialog.pin)
    purpose = m.pinPurpose
    dialog.close = true
    if not confirmed then return
    if len(pin) <> 4
        m.settingsStatus.text = "PIN deve ter 4 dígitos."
        return
    end if
    if purpose = "change-current"
        m.pendingPin = pin
        pinDialog("Novo PIN de 4 dígitos", "change-new")
        return
    end if
    if purpose = "change-new"
        request({action:"parental",phase:"change",pin:m.pendingPin,new_pin:pin})
        m.pendingPin = ""
        return
    end if
    request({action:"parental",phase:purpose,pin:pin})
end sub

sub pinDialogClosed()
    m.top.dialog = invalid
    m.pinDialogNode = invalid
    if m.screen = "settings" and not m.busy then m.settingsList.setFocus(true)
end sub

sub confirmDetach()
    dialog = CreateObject("roSGNode","Dialog")
    dialog.title = "Sair da lista"
    dialog.message = "Desconectar a lista atual deste Roku? Depois você entra com código do provedor, usuário e senha da nova lista."
    dialog.buttons = ["Sair da lista","Cancelar"]
    dialog.observeField("buttonSelected","onDetachDialog")
    dialog.observeField("wasClosed","genericDialogClosed")
    m.genericDialog = dialog
    m.top.dialog = dialog
end sub

sub onDetachDialog()
    dialog = m.genericDialog
    if dialog = invalid then return
    confirmed = dialog.buttonSelected = 0
    dialog.close = true
    if confirmed then request({action:"playlist-detach"})
end sub

sub openLists()
    m.screen = "lists"
    m.catalog.visible = false
    m.settingsPanel.visible = false
    m.listsPanel.visible = true
    m.listsStatus.text = "Carregando listas vinculadas…"
    m.listsList.setFocus(true)
    request({action:"playlists"})
end sub

sub drawLists()
    names = []
    for each entry in m.playlists
        label = entry.name
        if entry.mode <> "" then label = label + " • " + ucase(entry.mode)
        if entry.count <> invalid then label = label + " • " + WVText(entry.count) + " itens"
        if entry.selected then label = label + "  ● em uso"
        names.Push(label)
    end for
    if names.Count() = 0 then names.Push("Nenhuma lista pronta vinculada")
    m.listsList.content = labels(names)
    if m.screen = "lists" and m.listsStatus.text = "Carregando listas vinculadas…"
        m.listsStatus.text = "Selecione uma lista pronta para usar, ou atualize a lista atual."
    end if
end sub

sub onListRow()
    index = m.listsList.itemSelected
    if index >= 0 and index < m.playlists.Count() then m.listIndex = index
    m.listsSelect.setFocus(true)
end sub

sub selectList()
    if m.busy or m.listIndex < 0 or m.listIndex >= m.playlists.Count() then return
    entry = m.playlists[m.listIndex]
    if entry.selected
        m.listsStatus.text = "Esta lista já está em uso."
        return
    end if
    m.listsStatus.text = "Selecionando " + entry.name + "…"
    request({action:"playlist-select",playlist:entry.id})
end sub

sub refreshList()
    if m.busy then return
    playlist = WVText(m.state.playlist_id)
    if m.listIndex >= 0 and m.listIndex < m.playlists.Count()
        if not m.playlists[m.listIndex].selected
            m.listsStatus.text = "Selecione esta lista primeiro; a atualização vale para a lista em uso."
            return
        end if
        playlist = m.playlists[m.listIndex].id
    end if
    m.listsStatus.text = "Etapa: " + WVImportStageLabel("connecting") + " • atualizando a lista; a atual continua disponível até a nova ficar pronta."
    request({action:"playlist-refresh",playlist:playlist})
end sub

sub changeList()
    confirmDetach()
end sub

sub closeLists()
    m.listsPanel.visible = false
    showHome()
end sub

sub openGuideGrid()
    if m.liveRows.Count() = 0
        m.catalogStatus.text = "Abra Ao vivo e escolha uma categoria para ver a grade."
        m.kind = "live"
        m.catalogTitle.text = "Ao vivo"
        m.homePanel.visible = false
        m.titles.visible = true
        m.categoryRows = [{id:"",name:"Todos",adult:false}]
        m.category = m.categoryRows[0]
        m.cursor = 0
        m.history = []
        loadBrowse(true)
        return
    end if
    m.screen = "guide-grid"
    m.catalog.visible = false
    m.guideGridPanel.visible = true
    m.guideGridStatus.text = "Consultando a programação da lista…"
    m.guideGridRows.content = labels([])
    m.guideGridBack.setFocus(true)
    rows = []
    for i = 0 to m.liveRows.Count() - 1
        if rows.Count() >= 12 then exit for
        rows.Push(m.liveRows[i])
    end for
    request({action:"guide-grid",rows:rows})
end sub

sub drawGuideGrid(rows as Object)
    names = []
    for i = 0 to rows.Count() - 1
        row = rows[i]
        label = row.name
        if i = m.liveIndex and m.playing then label = "● ASSISTINDO  " + label
        if row.current <> ""
            label = label + "  —  AGORA " + row.times + " " + row.current
            if row.next <> "" then label = label + "  |  A seguir " + row.next
        else
            label = label + "  —  programação indisponível na lista"
        end if
        names.Push(label)
    end for
    m.guideGridRows.content = labels(names)
    m.guideGridStatus.text = names.Count().ToStr() + " canal(is) • programação 100% da lista"
    if names.Count() > 0 then m.guideGridRows.setFocus(true)
end sub

sub onGuideGridRow()
    index = m.guideGridRows.itemSelected
    if index < 0 or index >= m.liveRows.Count() then return
    m.guideGridPanel.visible = false
    m.catalog.visible = true
    m.screen = "catalog"
    m.catalogIndex = index
    openSelected(m.liveRows[index])
end sub

sub closeGuideGrid()
    m.guideGridPanel.visible = false
    m.catalog.visible = true
    m.screen = "catalog"
    restoreCatalogFocus()
end sub
