// Byonix 0.3.2-beta Linux TGUI renderer. The launcher checks the network namespace.
// Never open a browser debugging port or read a user's browser profile.
#include <QtWidgets/QApplication>
#include <QtCore/QDir>
#include <QtCore/QFileSystemWatcher>
#include <QtCore/QElapsedTimer>
#include <QtGui/QRegion>
#include <QtGui/QMouseEvent>
#include <QtCore/QUrlQuery>
#include <QtCore/QTimer>
#include <QtCore/QSaveFile>
#include <QtCore/QJsonDocument>
#include <QtCore/QJsonObject>
#include <QtCore/QRegularExpression>
#include <QtWebEngineWidgets/QWebEngineView>
#include <QtWebEngineCore/QWebEngineProfile>
#include <QtWebEngineCore/QWebEnginePage>
#include <QtWebEngineCore/QWebEngineSettings>
#include <QtWebEngineCore/QWebEngineScript>
#include <QtWebEngineCore/QWebEngineScriptCollection>
#include <QtWebEngineCore/QWebEngineUrlRequestInterceptor>
#include <atomic>
#include <unistd.h>
#include <QtGui/QWindow>
#include <xcb/xcb.h>
#include <QtGui/QGuiApplication>

#include <QtCore/QCryptographicHash>
#include <QtCore/QBuffer>
#include <QtWebEngineCore/QWebEngineUrlScheme>
#include <QtWebEngineCore/QWebEngineUrlRequestJob>
#include <QtWebEngineCore/QWebEngineUrlSchemeHandler>

// Dream Seeker displays its own startup page before creating the in-game
// HTTP listener. Serve only the pinned BYOND resources from memory. Never
// enable file:// or use a server-supplied path to open a local file.
static QString clientRoot;
static bool onlineSession=false;
static void saveChatTheme(const QString &mode){
    if(mode!="light" && mode!="dark")return;
    const QString path=qEnvironmentVariable("BYONIX_SETTINGS");
    if(path.isEmpty())return;
    QJsonObject obj;
    {
        QFile f(path);
        if(f.open(QIODevice::ReadOnly)){
            const auto doc=QJsonDocument::fromJson(f.readAll());
            if(doc.isObject())obj=doc.object();
        }
    }
    if(obj.value("chat_theme").toString()==mode)return;
    obj.insert("chat_theme",mode);
    QSaveFile out(path);
    if(!out.open(QIODevice::WriteOnly))return;
    out.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
    out.commit();
}
static bool welcomeOrigin(const QUrl &u) {
    return u.userInfo().isEmpty() && u.port()==-1 &&
        ((u.scheme()=="byonix-start" && u.host()=="client") ||
         (u.scheme()=="https" && u.host()=="www.byond.com"));
}
struct Welcome final : QWebEngineUrlSchemeHandler {
    QHash<QString,QByteArray> content;
    bool prepare(const QString &name){
        if(!onlineSession || (name!="splash-ds.html" && name!="localsplash.html"))return false;
        if(content.contains(name))return true;
        const QHash<QString,QByteArray> pins={
            {"localsplash.html","bb63dda50c36a9460345c66e5999a2a0a649f7b7f531e72e4ccc8053c73bf677"},
            {"splash-ds.html","d0f19147c193da79697a6d0faa09b4466b2e03cc72a4dc0ff95eb8e182b4dea1"},
            {"jquery.js","2e179b718038b89d54d77c3a402cffad247ec5907afd051cfd1dd874608946b2"},
            {"byond_logo.png","916a5737b384da2efd7f1c41b1d4e046360bd5f29bc5aad8c6e35d8f1e9a09b8"}
        };
        QDir users(clientRoot+"/drive_c/users");
        for(const auto &user:users.entryList(QDir::Dirs|QDir::NoDotAndDotDot|QDir::NoSymLinks)){
            QString dir=users.absoluteFilePath(user)+"/Documents/BYOND/cache/";
            for(auto it=pins.cbegin();it!=pins.cend();++it){
                QFile f(dir+it.key());QFileInfo info(f);
                if(!info.isFile() || info.canonicalFilePath()!=f.fileName() ||
                   info.size()>128*1024 || !f.open(QIODevice::ReadOnly))continue;
                auto bytes=f.read(128*1024);
                if(QCryptographicHash::hash(bytes,QCryptographicHash::Sha256).toHex()==it.value())
                    content[it.key()]=bytes;
            }
        }
        return content.contains(name) && (name!="localsplash.html" || content.contains("jquery.js"));
    }
    void requestStarted(QWebEngineUrlRequestJob *job) override {
        const auto u=job->requestUrl();
        QString key=u.fileName();
        if(!welcomeOrigin(u) || u.path()!="/"+key || !content.contains(key) || job->requestMethod()!="GET"){
            job->fail(QWebEngineUrlRequestJob::RequestDenied);return;
        }
        auto *buf=new QBuffer(job);
        buf->setData(content[key]);buf->open(QIODevice::ReadOnly);
        job->reply(key.endsWith(".js")?"application/javascript":key.endsWith(".png")?"image/png":"text/html",buf);
    }
};
static Welcome *welcome;

struct Guard final : QWebEngineUrlRequestInterceptor {
    std::atomic<int> port{0};
    static bool local(const QUrl &u) {
        return u.scheme()=="http" && u.host()=="127.0.0.1" &&
               u.port()>1024 && u.port()!=2080 && u.userInfo().isEmpty();
    }
    void interceptRequest(QWebEngineUrlRequestInfo &info) override {
        if(info.requestUrl().scheme()=="file")info.block(true);
    }
};
static QString spool;
static Guard guard;
// Only bounded map controls may be attached to a TGUI window. In particular
// a page cannot reparent "map", "mainwindow" or the main chat browser.
static bool mapControl(const QList<QPair<QString,QString>> &pairs,const QString &owner) {
    static const QRegularExpression window("\\Atgui-window-[1-9][0-9]{0,2}\\z");
    static const QRegularExpression name("\\A(?:character_preview_|byondui_|map_view_|preview_|camera[-_]|mapview_|overmap_)[a-zA-Z0-9_\\[\\]-]{1,96}\\z");
    static const QRegularExpression point("\\A-?[0-9]{1,4}(?:\\.[0-9]{1,16})?,-?[0-9]{1,4}(?:\\.[0-9]{1,16})?\\z");
    static const QRegularExpression size("\\A[0-9]{1,4}(?:\\.[0-9]{1,16})?x[0-9]{1,4}(?:\\.[0-9]{1,16})?\\z");
    if(!window.match(owner).hasMatch())return false;
    QMap<QString,QString> fields;
    for(const auto &pair:pairs)fields.insert(pair.first,pair.second);
    if(fields.size()!=pairs.size() || !fields.contains("parent") || !name.match(fields.value("id")).hasMatch())return false;
    if(fields.size()==2 && fields.value("parent").isEmpty())return true;
    return fields.size()==5 && fields.value("type")=="map" && fields.value("parent")==owner &&
        point.match(fields.value("pos")).hasMatch() && size.match(fields.value("size")).hasMatch();
}

static bool winsetCommand(const QString &uri,QString &command) {
    if(!uri.startsWith("byond://winset?") || uri.contains('#'))return false;
    const QUrl u(uri,QUrl::StrictMode);
    if(!u.isValid() || u.hasFragment() || !u.hasQuery())return false;
    const auto fields=QUrlQuery(u).queryItems(QUrl::FullyDecoded);
    if(fields.size()!=1 || fields[0].first!="command")return false;
    command=fields[0].second;
    return !command.isEmpty() && command.size()<=128 &&
        !command.contains(QChar(0)) && !command.contains('\n') && !command.contains('\r');
}
static bool safeCommandText(const QString &text) {
    static const QRegularExpression allowed(
        "\\A(?=.*[\\p{L}\\p{N}])[\\p{L}\\p{N} _.,:!?()'/#+*@-]{1,96}\\z");
    return allowed.match(text).hasMatch();
}
static bool statbrowserAutoCommand(const QString &command) {
    if(command.compare("Panel-Ready",Qt::CaseInsensitive)==0 ||
       command.compare("Update-Verbs",Qt::CaseInsensitive)==0 ||
       command.compare("Reset-Tabs",Qt::CaseInsensitive)==0)return true;
    static const QStringList prefixes={"Set-Tab ","Send-Tabs ","Remove-Tabs ","Reset-Tabs "};
    for(const auto &prefix:prefixes){
        if(command.size()>prefix.size() &&
           command.left(prefix.size()).compare(prefix,Qt::CaseInsensitive)==0 &&
           safeCommandText(command.mid(prefix.size())))return true;
    }
    return false;
}
static bool uiVerb(const QString &uri) {
    QString command;
    if(!winsetCommand(uri,command))return false;
    static const QRegularExpression allowed(
        "\\A(?:Open-Character-Preferences|Open-Game-Preferences|"
        "Character-Setup|Game-Preferences|Preferences|Show-Keybindings|Fix-Stat-Panel|"
        "Fix-chat|Refresh-TGUI|Toggle-Stat-Panel|Show-Map-Vote-Tallies|Show-Roundend-Report|"
        "Show-Station-Time|View-Manifest|Show-Manifest|View-Crew-Manifest|Check-Round-Info|"
        "Toggle-HUD|Toggle-Hotkey-Mode|Hotkeys-Help|Toggle-Inventory|Swap-Hands|"
        "Open-Backpack|Quick-Equip|Drop-Item|Activate-Held-Object|Examine|"
        "Ping-Diagnostics|Debug-Controller|Restart-Controller|Vote)\\z",
        QRegularExpression::CaseInsensitiveOption);
    if(allowed.match(command).hasMatch())return true;
    return safeCommandText(command);
}
// Online do not relay arbitrary commands, event handlers or connection URLs.
static bool safeWinset(const QString &uri,const QString &owner={}) {
    if(!uri.startsWith("byond://winset?"))return false;
    // Some servers' chat broadcasts display preferences via .output. Match
    // the complete serialized command, including the target and argument,
    // so encoded delimiters, extra parameters and other commands stay out.
    static const QRegularExpression display(
        "\\Abyond://winset\\?command=\\.output%20statbrowser%3[Aa]"
        "(?:set_theme%20(?:dark|light)|set_tabs_style%20(?:default|classic|scrollable)"
        "|set_font_size%20(?:[6-9]|[1-5][0-9]|6[0-4])px)\\z");
    if(display.match(uri).hasMatch())return true;
    // Older tooltip scripts serialize several properties with literal
    // semicolons. Never accept arbitrary semicolon-separated winset data.
    static const QRegularExpression tooltip(
        "\\Abyond://winset\\?id=mainwindow\\.tooltip;(?:anchor1=0,0;size=999x999"
        "|size=[1-9][0-9]{0,2}x[1-9][0-9]{0,2};pos=-?[0-9]{1,4},-?[0-9]{1,4};is-visible=true"
        "|is-visible=false)\\z");
    if(tooltip.match(uri).hasMatch())return true;
    const QUrl u(uri,QUrl::StrictMode);
    if(!u.isValid() || u.hasFragment())return false;
    const auto fields=QUrlQuery(u).queryItems(QUrl::FullyDecoded);
    if(fields.isEmpty())return false;
    if(u.hasQuery() && fields.size()<=5 && mapControl(fields,owner))return true;
    static const QRegularExpression prop("\\A(?:[a-zA-Z0-9_-]+\\.)*(?:id|is-visible|is-disabled|focus|is-maximized|is-minimized|is-checked|is-default|size|pos|splitter|left|right|background-color|text-color|tab-background-color|tab-text-color|prefix-color|suffix-color|font-size|alpha|can-resize|can-close|titlebar|border|anchor1|anchor2|title)\\z");
    static const QRegularExpression value("\\A[\\p{L}\\p{N} _.,:#%+()/-]{0,192}\\z");
    for(const auto &pair:fields){
        if(!prop.match(pair.first).hasMatch() || !value.match(pair.second).hasMatch())return false;
    }
    return true;
}
// Focus must stay within the owning Wine window. Never activate an unrelated
// application, even if a background web page requests focus via winset.
static void transferFocus(xcb_window_t from,xcb_window_t to){
    if(!from || !to || from==to)return;
    auto *conn=qGuiApp->nativeInterface<QNativeInterface::QX11Application>()->connection();
    auto *f=xcb_get_input_focus_reply(conn,xcb_get_input_focus(conn),nullptr);
    if(!f)return;
    if(f->focus==from){
        xcb_set_input_focus(conn,XCB_INPUT_FOCUS_PARENT,to,XCB_CURRENT_TIME);
        xcb_flush(conn);
    }
    free(f);
}
static QRegion mapRegion(const QString &s){
    QRegion holes;
    for(auto &entry:s.split(';',Qt::SkipEmptyParts)){
        auto p=entry.split(',');
        if(p.size()!=4)continue;
        int v[4];bool valid=true;
        for(int i=0;i<4;i++){
            bool ok;
            v[i]=p[i].toInt(&ok);
            if(!ok || v[i]<0 || v[i]>8192)valid=false;
        }
        if(valid && v[2] && v[3])holes+=QRect(v[0],v[1],v[2],v[3]);
    }
    return holes;
}
static QString number(int i){return QString("%1").arg(i,8,10,QChar('0'));}
struct Page final:QWebEnginePage {
    int id,seq=0;
    QStringList pending;
    bool started=false,ready=false,splash=false;
    QElapsedTimer click, focusClick;
    xcb_window_t frame=0,child=0;
    // With X focus on the parent, keys still go to a child under the
    // pointer if that child selects them. Give back only our own key bits.
    uint32_t suspendedKeys=0;
    void keyboard(bool enable){
        if(!child || enable!=bool(suspendedKeys))return;
        auto *c=qGuiApp->nativeInterface<QNativeInterface::QX11Application>()->connection();
        auto *attr=xcb_get_window_attributes_reply(c,xcb_get_window_attributes(c,child),nullptr);
        if(!attr)return;
        uint32_t mask=attr->your_event_mask;
        free(attr);
        if(enable){mask|=suspendedKeys;suspendedKeys=0;}
        else{
            suspendedKeys=mask&(XCB_EVENT_MASK_KEY_PRESS|XCB_EVENT_MASK_KEY_RELEASE);
            mask&=~suspendedKeys;
        }
        xcb_change_window_attributes(c,child,XCB_CW_EVENT_MASK,&mask);
        xcb_flush(c);
    }
    void returnFocus(){
        transferFocus(child,frame);
        keyboard(false);
    }
    bool eventFilter(QObject *obj,QEvent *event) override {
        if(event->type()==QEvent::MouseButtonPress){
            auto *widget=qobject_cast<QWidget*>(obj);
            if(widget && widget->window()==parent()){
                focusClick.invalidate();
                keyboard(true);
            }
        }
        if(event->type()==QEvent::MouseButtonRelease && static_cast<QMouseEvent*>(event)->button()==Qt::LeftButton){
            auto *widget=qobject_cast<QWidget*>(obj);
            if(widget && widget->window()==parent()){click.start();focusClick.start();}
        }
        return false;
    }
    Page(QWebEngineProfile *profile,int i,QObject *parent):QWebEnginePage(profile,parent),id(i) {
        settings()->setAttribute(QWebEngineSettings::JavascriptCanOpenWindows,false);
        settings()->setAttribute(QWebEngineSettings::JavascriptCanAccessClipboard,false);
        settings()->setAttribute(QWebEngineSettings::LocalContentCanAccessFileUrls,false);
        settings()->setAttribute(QWebEngineSettings::LocalContentCanAccessRemoteUrls,false);
        settings()->setAttribute(QWebEngineSettings::HyperlinkAuditingEnabled,false);
        settings()->setAttribute(QWebEngineSettings::DnsPrefetchEnabled,false);
        settings()->setAttribute(QWebEngineSettings::WebRTCPublicInterfacesOnly,true);
        settings()->setAttribute(QWebEngineSettings::ErrorPageEnabled,false);
        settings()->setUnknownUrlSchemePolicy(QWebEngineSettings::AllowAllUnknownUrlSchemes);
        add(QStringLiteral(R"JS(
          if(window.top===window){
            const emit=console.info.bind(console);
            window.cef_to_byond=(uri)=>{if(typeof uri==='string'&&uri.startsWith('byond://'))emit('byonix-topic '+uri)};
            // A plain action button should give movement keys back to the
            // map. Never redirect typing, selections or a newly focused edit.
            window.addEventListener('click', event => {
              if(!event.isTrusted || event.button!==0 || !(event.target instanceof Element))return;
              const editor='input,textarea,select,[contenteditable]:not([contenteditable=false]),[role=textbox],[role=combobox],[role=slider]';
              const action=event.target.closest('button,a[href],.Button,.Tabs__Tab,[role=button]');
              if(!action || event.target.closest(editor) || action.closest('[aria-haspopup]'))return;
              setTimeout(()=>{
                const el=document.activeElement;
                if(el && (el.closest(editor) || (el!==document.body && el!==action && !action.contains(el))))return;
                if(!window.getSelection()?.isCollapsed)return;
                emit('byonix-map-focus');
              },0);
            },true);
            // TGUI waits for hubStorage before it makes a window visible.
            // Use this off-the-record browser's origin-scoped storage only.
            try {
              const store=window.localStorage;
              try {
                Object.defineProperty(window,'hubStorage',{
                  configurable:true,
                  get(){return store;},
                  set(){}
                });
              } catch { if (!window.hubStorage) window.hubStorage=store; }
            } catch {}
          }
        )JS"));
        QString theme=qEnvironmentVariable("BYONIX_THEME").trimmed().toLower();
        if(theme!="dark" && theme!="midnight" && theme!="amoled")theme="light";
        const bool lightTheme=theme=="light";
        const bool legacyTheme=qEnvironmentVariable("BYONIX_LEGACY_THEME")=="1";
        QString chatBase=qEnvironmentVariable("BYONIX_CHAT_THEME").trimmed().toLower();
        if(chatBase!="light" && chatBase!="dark")chatBase=lightTheme?"light":"dark";
        QString panel,panel2,card,fullscreen,fg;
        if(theme=="midnight"){
            panel=QStringLiteral("#111a2b");panel2=QStringLiteral("#16233a");
            card=QStringLiteral("#1b2b45");fullscreen=QStringLiteral("#223553");fg=QStringLiteral("#c7d5f2");
        }else if(theme=="amoled"){
            panel=QStringLiteral("#0d0d0d");panel2=QStringLiteral("#151515");
            card=QStringLiteral("#111111");fullscreen=QStringLiteral("#1a1a1a");fg=QStringLiteral("#e6e6e6");
        }else{
            panel=QStringLiteral("#202020");panel2=QStringLiteral("#171717");
            card=QStringLiteral("#494949");fullscreen=QStringLiteral("#2a2a2a");fg=QStringLiteral("#a4bad6");
        }
        QString darkMap=QStringLiteral(
            "'infowindow.background-color':'@PANEL@','infowindow.text-color':'@FG@',"
            "'info.background-color':'@PANEL@','info.text-color':'@FG@',"
            "'browseroutput.background-color':'@PANEL@','browseroutput.text-color':'@FG@',"
            "'outputwindow.background-color':'@PANEL@','outputwindow.text-color':'@FG@',"
            "'mainwindow.background-color':'@PANEL@','split.background-color':'@PANEL@',"
            "'changelog.background-color':'@CARD@','changelog.text-color':'@FG@',"
            "'rules.background-color':'@CARD@','rules.text-color':'@FG@',"
            "'discord.background-color':'@CARD@','discord.text-color':'@FG@',"
            "'wiki.background-color':'@CARD@','wiki.text-color':'@FG@',"
            "'lore.background-color':'@CARD@','lore.text-color':'@FG@',"
            "'github.background-color':'@CARD@','github.text-color':'@FG@',"
            "'report-issue.background-color':'@CARD@','report-issue.text-color':'@FG@',"
            "'fullscreen-toggle.background-color':'@FULL@','fullscreen-toggle.text-color':'@FG@',"
            "'output.background-color':'@PANEL2@','output.text-color':'@FG@',"
            "'statwindow.background-color':'@PANEL2@','statwindow.text-color':'@FG@',"
            "'stat.background-color':'@PANEL2@','stat.tab-background-color':'@PANEL@',"
            "'stat.text-color':'@FG@','stat.tab-text-color':'@FG@',"
            "'stat.prefix-color':'@FG@','stat.suffix-color':'@FG@',"
            "'saybutton.background-color':'@PANEL@','saybutton.text-color':'@FG@',"
            "'oocbutton.background-color':'@PANEL@','oocbutton.text-color':'@FG@',"
            "'mebutton.background-color':'@PANEL@','mebutton.text-color':'@FG@',"
            "'asset_cache_browser.background-color':'@PANEL@','asset_cache_browser.text-color':'@FG@',"
            "'tooltip.background-color':'@PANEL@','tooltip.text-color':'@FG@',"
            "'input.background-color':'@PANEL2@','input.text-color':'@FG@'"
        );
        darkMap.replace("@PANEL2@",panel2).replace("@PANEL@",panel)
               .replace("@CARD@",card).replace("@FULL@",fullscreen).replace("@FG@",fg);
        QString bg=theme=="midnight"?QStringLiteral("#0b1220"):
                    theme=="amoled"?QStringLiteral("#000000"):QStringLiteral("#202020");
        QString accent=theme=="midnight"?QStringLiteral("#5b8def"):
                       theme=="amoled"?QStringLiteral("#8ab4f8"):QStringLiteral("#4972a1");
        QString button=theme=="midnight"?QStringLiteral("#1f3a5f"):
                       theme=="amoled"?QStringLiteral("#222222"):QStringLiteral("#3e6189");
        QString hover=theme=="midnight"?QStringLiteral("#2c4f80"):
                      theme=="amoled"?QStringLiteral("#303030"):QStringLiteral("#5c83b0");
        QString track=theme=="midnight"?QStringLiteral("#0b1220"):
                      theme=="amoled"?QStringLiteral("#000000"):QStringLiteral("#151515");
        QString thumb=theme=="midnight"?QStringLiteral("#2c4f80"):
                      theme=="amoled"?QStringLiteral("#2a2a2a"):QStringLiteral("#363636");
        QString thumbHover=theme=="midnight"?QStringLiteral("#5b8def"):
                           theme=="amoled"?QStringLiteral("#444444"):QStringLiteral("#525252");
        QStringList darkSels={"html.theme-dark","html.theme-nanotrasen","html.dark"};
        QStringList lightSels={"html.theme-light","html.light"};
        if(legacyTheme){
            darkSels<<"html.byonix-dark-scroll";
            if(!lightTheme)darkSels<<"html:not(.theme-light):not(.light):not(.byonix-light-scroll)";
            lightSels<<"html.byonix-light-scroll";
        }
        QString variantCss;
        auto addRules=[&](const QStringList &sels,const QString &pseudo,const QString &body){
            QStringList parts;
            for(const QString &sel:sels){parts<<sel+pseudo<<sel+" "+pseudo;}
            variantCss+=parts.join(",")+"{"+body+"}";
        };
        auto addProp=[&](const QStringList &sels,const QString &body){
            QStringList parts;
            for(const QString &sel:sels){parts<<sel<<sel+" *";}
            variantCss+=parts.join(",")+"{"+body+"}";
        };
        addRules(darkSels,"::-webkit-scrollbar",QStringLiteral("width:12px;height:12px;background:@TRACK@ !important;").replace("@TRACK@",track));
        addRules(darkSels,"::-webkit-scrollbar-track",QStringLiteral("background:@TRACK@ !important;").replace("@TRACK@",track));
        addRules(darkSels,"::-webkit-scrollbar-thumb",QStringLiteral("background:@THUMB@ !important;border:2px solid @TRACK@ !important;border-radius:6px !important;").replace("@THUMB@",thumb).replace("@TRACK@",track));
        addRules(darkSels,"::-webkit-scrollbar-thumb:hover",QStringLiteral("background:@THOVER@ !important;").replace("@THOVER@",thumbHover));
        addRules(darkSels,"::-webkit-scrollbar-corner",QStringLiteral("background:@TRACK@ !important;").replace("@TRACK@",track));
        addProp(darkSels,QStringLiteral("scrollbar-color:@THUMB@ @TRACK@;scrollbar-width:thin;").replace("@THUMB@",thumb).replace("@TRACK@",track));
        addRules(lightSels,"::-webkit-scrollbar","width:12px;height:12px;background:#ececec !important;");
        addRules(lightSels,"::-webkit-scrollbar-track","background:#ececec !important;");
        addRules(lightSels,"::-webkit-scrollbar-thumb","background:#b0b0b0 !important;border:2px solid #ececec !important;border-radius:6px !important;");
        addRules(lightSels,"::-webkit-scrollbar-thumb:hover","background:#8c8c8c !important;");
        addRules(lightSels,"::-webkit-scrollbar-corner","background:#ececec !important;");
        addProp(lightSels,"scrollbar-color:#b0b0b0 #ececec;scrollbar-width:thin;");
        if(theme=="midnight" || theme=="amoled"){
            QString extra=QStringLiteral(
                ":is(html.theme-dark,html.theme-nanotrasen) body,:is(html.theme-dark,html.theme-nanotrasen) .Window,:is(html.theme-dark,html.theme-nanotrasen) .Window__rest,"
                ":is(html.theme-dark,html.theme-nanotrasen) .Layout,:is(html.theme-dark,html.theme-nanotrasen) .Layout__content{background-color:@BG@ !important;background-image:none !important;color:@FG@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Window__titleBar,:is(html.theme-dark,html.theme-nanotrasen) .Section__titleText{color:@FG@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Section{background-color:@PANEL@ !important;color:@FG@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Section__title{border-bottom-color:@ACCENT@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Tabs{background-color:@PANEL@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Input,:is(html.theme-dark,html.theme-nanotrasen) .TextArea,:is(html.theme-dark,html.theme-nanotrasen) .NumberInput,:is(html.theme-dark,html.theme-nanotrasen) .Dropdown__control{background-color:@PANEL2@ !important;border-color:@ACCENT@ !important;color:@FG@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Button--color--default{background-color:@BUTTON@ !important;color:@FG@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Button--color--default:hover{background-color:@HOVER@ !important;}"
                ":is(html.theme-dark,html.theme-nanotrasen) .Modal,:is(html.theme-dark,html.theme-nanotrasen) .Tooltip{background-color:@PANEL@ !important;color:@FG@ !important;}"
            );
            extra=extra.replace("@BG@",bg).replace("@FG@",fg).replace("@PANEL2@",panel2)
                      .replace("@PANEL@",panel).replace("@ACCENT@",accent).replace("@BUTTON@",button).replace("@HOVER@",hover);
            variantCss+=extra;
        }
        QString script=QStringLiteral(R"JS(
          (() => {
            const baseTheme = '@BASE@';
            const legacyTheme = @LEGACY@;
            try {
              const store = window.localStorage;
              try {
                Object.defineProperty(window,'hubStorage',{
                  configurable:true,
                  get(){return store;},
                  set(){}
                });
              } catch { if (!window.hubStorage) window.hubStorage = store; }
              if (store && (location.pathname.includes('browseroutput') || location.pathname.includes('statbrowser'))) {
                for (const [key, fallbackVersion] of [['panel-settings',1],['bluemoon-panel-settings',8]]) {
                  let saved = null;
                  try { saved = JSON.parse(store.getItem(key) || 'null'); } catch {}
                  const next = (saved && typeof saved === 'object') ? saved : {version: fallbackVersion};
                  if (!next.version) next.version = fallbackVersion;
                  next.theme = baseTheme;
                  store.setItem(key, JSON.stringify(next));
                }
              }
            } catch {}
            const readTheme = () => {
              try {
                const raw = window.localStorage.getItem('panel-settings');
                if (raw) {
                  const saved = JSON.parse(raw);
                  if (saved && (saved.theme === 'light' || saved.theme === 'dark')) return saved.theme;
                }
              } catch {}
              return baseTheme === 'light' ? 'light' : 'dark';
            };
            const applyRootTheme = () => {
              const root = document.documentElement;
              if (!root) return;
              const cls = root.className || '';
              if (/(?:^|\s)theme-nanotrasen(?:\s|$)/.test(cls)) {
                const next = cls.replace(/(^|\s)theme-nanotrasen(?=\s|$)/, '$1theme-' + readTheme());
                if (next !== cls) root.className = next;
              }
            };
            const applyPageScrollClass = () => {
              const root = document.documentElement;
              if (!root) return;
              const cls = root.className || '';
              if (/(?:^|\s)(?:theme-[a-z0-9_-]+|dark|light)(?:\s|$)/.test(cls)) {
                root.classList.remove('byonix-dark-scroll','byonix-light-scroll');
                return;
              }
              const parse = (c) => {
                const m = (c || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
                if (!m) return null;
                const a = m[4] === undefined ? 1 : parseFloat(m[4]);
                if (a === 0) return null;
                return [+m[1], +m[2], +m[3]];
              };
              let c = parse(getComputedStyle(document.body || root).backgroundColor) || parse(getComputedStyle(root).backgroundColor);
              let dark = true;
              if (c) dark = (0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]) < 128;
              root.classList.toggle('byonix-dark-scroll', dark);
              root.classList.toggle('byonix-light-scroll', !dark);
            };
            const light = {
              'infowindow.background-color':'none','infowindow.text-color':'#000000',
              'info.background-color':'none','info.text-color':'#000000',
              'browseroutput.background-color':'none','browseroutput.text-color':'#000000',
              'outputwindow.background-color':'none','outputwindow.text-color':'#000000',
              'mainwindow.background-color':'none','split.background-color':'none',
              'changelog.background-color':'none','changelog.text-color':'#000000',
              'rules.background-color':'none','rules.text-color':'#000000',
              'discord.background-color':'none','discord.text-color':'#000000',
              'wiki.background-color':'none','wiki.text-color':'#000000',
              'lore.background-color':'none','lore.text-color':'#000000',
              'github.background-color':'none','github.text-color':'#000000',
              'report-issue.background-color':'none','report-issue.text-color':'#000000',
              'fullscreen-toggle.background-color':'none','fullscreen-toggle.text-color':'#000000',
              'output.background-color':'none','output.text-color':'#000000',
              'statwindow.background-color':'none','statwindow.text-color':'#000000',
              'stat.background-color':'#FFFFFF','stat.tab-background-color':'none',
              'stat.text-color':'#000000','stat.tab-text-color':'#000000',
              'stat.prefix-color':'#000000','stat.suffix-color':'#000000',
              'saybutton.background-color':'none','saybutton.text-color':'#000000',
              'oocbutton.background-color':'none','oocbutton.text-color':'#000000',
              'mebutton.background-color':'none','mebutton.text-color':'#000000',
              'asset_cache_browser.background-color':'none','asset_cache_browser.text-color':'#000000',
              'tooltip.background-color':'none','tooltip.text-color':'#000000',
              'input.background-color':'#FFFFFF','input.text-color':'#000000',
            };
            const dark = {@DARKMAP@};
            const css = `@CSS@`;
            let last = '', tries = 0;
            const ensureStyle = () => {
              if (!document.documentElement || document.getElementById('byonix-theme-style')) return;
              const style = document.createElement('style');
              style.id = 'byonix-theme-style';
              style.textContent = css;
              (document.head || document.documentElement).appendChild(style);
            };
            let chatLogged = '';
            const sync = (force) => {
              applyRootTheme();
              if (legacyTheme) applyPageScrollClass();
              const root = document.documentElement;
              if (!root) return;
              ensureStyle();
              const themeNode = document.querySelector('.theme-light, .theme-dark, .theme-nanotrasen');
              const themeClass = themeNode ? themeNode.className : root.className;
              const match = themeClass.match(/(?:^|\s)theme-([a-z0-9_-]+)/);
              let isLight;
              if (match) isLight = match[1] === 'light';
              else if (/(?:^|\s)dark(?:\s|$)/.test(themeClass)) isLight = false;
              else if (/(?:^|\s)light(?:\s|$)/.test(themeClass)) isLight = true;
              else {
                if (!legacyTheme) return;
                const darkPage = root.classList.contains('byonix-dark-scroll');
                const cs = darkPage ? 'dark' : 'light';
                if (root.style.getPropertyValue('color-scheme') !== cs)
                  root.style.setProperty('color-scheme', cs, 'important');
                return;
              }
              const mode = isLight ? 'light' : 'dark';
              if (location.pathname.includes('browseroutput') && mode !== chatLogged) {
                chatLogged = mode;
                try { console.info('byonix-chat-theme ' + mode); } catch {}
              }
              if (root.style.getPropertyValue('color-scheme') !== mode)
                root.style.setProperty('color-scheme', mode, 'important');
              if (!force && mode === last) return;
              if (typeof window.cef_to_byond !== 'function') return;
              last = mode;
              const props = isLight ? light : dark;
              let query = '';
              for (const key in props) {
                if (query) query += '&';
                query += encodeURIComponent(key) + '=' + encodeURIComponent(props[key]);
              }
              try { window.cef_to_byond('byond://winset?' + query); } catch {}
            };
            const observer = new MutationObserver(() => sync(false));
            if (document.documentElement)
              observer.observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
            window.addEventListener('storage', event => {
              if (event.key === 'panel-settings' || event.key === null) sync(false);
            });
            setInterval(() => { sync(++tries <= 12); }, 1000);
            sync(true);
          })();
        )JS");
        script.replace("@BASE@",chatBase).replace("@LEGACY@",legacyTheme?"true":"false")
              .replace("@DARKMAP@",darkMap).replace("@CSS@",variantCss);
        add(script);
        qApp->installEventFilter(this);
        connect(this,&QWebEnginePage::loadFinished,this,[this](bool ok){
            // A cancelled byond:// navigation must not stall JS updates to
            // the document which is still displayed.
            if(!ok && ready)return;
            qInfo()<<"Byonix panel"<<id<<"loaded"<<ok;
            ready=ok;reply(ok?"L1":"L0");
            if(ok)for(const QString &s:pending)runJavaScript(s);
            pending.clear();
            if(ok && url().fileName().section('.',0,0)=="browseroutput")initChat();
        });
    }
    // Some /tg/ versions mount Main but leave the chat renderer's page
    // null on a fresh profile. Select only that already active empty tab
    // to flush the waiting messages. No simulated system mouse input.
    void initChat() {
        runJavaScript(QStringLiteral(R"JS(
          (() => {
            let attempts=0;
            function check() {
              const chat=window.__chatRenderer__;
              if (!chat || !chat.loaded || !chat.rootNode) {
                if (++attempts<40) setTimeout(check,200);
                return;
              }
              if (chat.page!==null || !Array.isArray(chat.queue) ||
                  !document.querySelector('#chat-pane')?.contains(chat.rootNode) ||
                  chat.rootNode.childElementCount) return;
              const tabs=document.querySelectorAll('.Tabs--horizontal .Tabs--scrollable-content > div.Tabs__Tab');
              if (tabs.length!==1) return;
              const tab=tabs[0];
              if (tab.classList.contains('Tab--selected') && ['Main','Основная'].includes(tab.textContent.trim()) &&
                  tab.children.length===1 && tab.firstElementChild.matches('div.Tab__text') &&
                  !tab.closest('a,button,form,#chat-pane')) tab.click();
            }
            check();
          })();
        )JS"));
    }
    void add(const QString &js) {
        QWebEngineScript s;s.setInjectionPoint(QWebEngineScript::DocumentCreation);
        s.setWorldId(QWebEngineScript::MainWorld);s.setSourceCode(js);scripts().insert(s);
    }
    void reply(const QString &s) {
        if(s.size()>8100||s.contains(QChar(0))||seq>=99999990)return;
        QSaveFile f(spool+"/replies/"+number(id)+"-"+number(seq+1)+".in");
        if(f.open(QIODevice::WriteOnly) && f.write((const char*)s.utf16(),s.size()*2)==s.size()*2 && f.commit())seq++;
    }
    void topic(const QString &uri) {
        if(!Guard::local(url()) || url().port()!=guard.port.load())return;
        if(uri.size()>8099 || uri.contains(QChar(0)) || uri.contains('\n') || uri.contains('\r'))return;
        if(uri.startsWith("byond://?") || uri.startsWith("byond://winget?")){
            reply("B"+uri);return;
        }
        if(!uri.startsWith("byond://winset?"))return;
        if(uri=="byond://winset?browser-options=%2Bbyondstorage&id="){
            // Some BYOND startup scripts reset the property. Complete the
            // protocol asynchronously without enabling shared hub storage.
            runJavaScript(QStringLiteral(R"JS(
              try { window.hubStorage=window.localStorage; }
              finally { document.dispatchEvent(new Event('byondstorageupdated')); }
            )JS"));
            return;
        }
        const QString owner=url().fileName().section('.',0,0);
        QString cmd;
        if(winsetCommand(uri,cmd) && statbrowserAutoCommand(cmd)){
            reply("B"+uri);
            return;
        }
        if(uiVerb(uri)){
            if(!click.isValid() || click.elapsed()>500 || !isVisible())return;
            click.invalidate();
        }else if(!safeWinset(uri,owner))return;
        const QUrlQuery q{QUrl(uri)};
        const QString target=q.queryItemValue("id");
        if(q.queryItemValue("focus")=="true" && (target=="map" || target=="map_screen.map"))returnFocus();
        reply("B"+uri);
    }
    bool acceptNavigationRequest(const QUrl &u,NavigationType,bool main) override {
        if(splash && onlineSession && !guard.port.load() && main){
            if(welcomeOrigin(u))return true;
            if(welcomeOrigin(url()) && u.scheme()=="pager"){
                const QString msg=u.toString(QUrl::FullyEncoded);
                static const QRegularExpression allowed("\\Apager://(?:loaded|ready|more|hide|close|ok(?:\\?type=[a-zA-Z0-9_%.-]{0,80})?)\\z");
                if(allowed.match(msg).hasMatch())reply("B"+msg);
                return false;
            }
        }
        if(u.scheme()=="byond"&&main){topic(u.toString(QUrl::FullyEncoded));return false;}
        return main && Guard::local(u) && u.port()==guard.port.load();
    }
    void javaScriptConsoleMessage(JavaScriptConsoleMessageLevel level,const QString &msg,int line,const QString &) override {
        if(msg=="byonix-map-focus"){
            if(focusClick.isValid() && focusClick.elapsed()<=350 && isVisible() &&
               Guard::local(url()) && url().port()==guard.port.load()){
                focusClick.invalidate();
                returnFocus();
            }
        }else if(msg.startsWith("byonix-topic "))topic(msg.mid(13));
        else if(msg.startsWith("byonix-chat-theme "))saveChatTheme(msg.mid(18).trimmed());
        else if(level==ErrorMessageLevel)qWarning()<<"panel JS error at line"<<line<<msg.left(300);
    }
    void command(QChar type,const QString &s) {
        if(type=='N'){
            QUrl u(s,QUrl::StrictMode);
            if(onlineSession && !guard.port.load()){
                QString path=s.section('?',0,0).section('#',0,0);
                path.replace('\\','/');
                auto name=path.section('/',-1);
                if(path.startsWith("C:/",Qt::CaseInsensitive) && welcome->prepare(name)){
                    u=QUrl("byonix-start://client/"+name);
                    if(s.contains('?'))u.setQuery(s.section('?',1).section('#',0,0),QUrl::StrictMode);
                    ready=false;splash=started=true;pending.clear();load(u);return;
                }
                if(splash && u.host()=="www.byond.com" && u.userInfo().isEmpty() && u.port()==-1 &&
                   (u.scheme()=="https"||u.scheme()=="http")){
                    u.setScheme("https");
                    ready=false;pending.clear();load(u);return;
                }
            }
            if(!Guard::local(u)){reply("L0");return;}
            splash=false;
            int zero=0;
            guard.port.compare_exchange_strong(zero,u.port());
            if(u.port()!=guard.port.load())return;
            ready=false;started=true;pending.clear();load(u);
        } else if(type=='J'){
            if(!started)add(s);
            else if(ready)runJavaScript(s);
            else if(pending.size()<128)pending.append(s);
        } else if(type=='A')add(s);
    }
};
int main(int argc,char **argv){
    if((argc!=2 && argc!=3) || qEnvironmentVariableIsSet("QTWEBENGINE_DISABLE_SANDBOX") ||
       getuid()==0 || qEnvironmentVariableIsSet("QTWEBENGINE_REMOTE_DEBUGGING"))return 2;
    clientRoot=QDir(QString::fromLocal8Bit(argv[1])).canonicalPath();
    if(clientRoot.isEmpty())return 3;
    onlineSession=argc==3;
    spool=QDir(QString::fromLocal8Bit(argv[1])+"/drive_c/byonix").canonicalPath();
    if(spool.isEmpty())return 3;
    if(argc==3){
        QString id=QString::fromLatin1(argv[2]);
        if(!QRegularExpression("^panel-[0-9]{1,10}$").match(id).hasMatch() ||
           !QFileInfo::exists(spool+"/online.flag"))return 3;
        spool+="/"+id;
        if(QDir(spool).canonicalPath()!=spool)return 3;
    }else if(!QFileInfo::exists(spool+"/lab.flag"))return 3;
    qputenv("QTWEBENGINE_CHROMIUM_FLAGS","--disable-background-networking --disable-sync --no-proxy-server --renderer-process-limit=3");
    QWebEngineUrlScheme scheme("byonix-start");
    scheme.setSyntax(QWebEngineUrlScheme::Syntax::Host);
    QWebEngineUrlScheme::registerScheme(scheme);
    QApplication app(argc,argv);
    Welcome handler;
    welcome=&handler;
    app.setQuitOnLastWindowClosed(false);
    QWebEngineProfile profile;profile.setUrlRequestInterceptor(&guard);
    if(onlineSession)profile.installUrlSchemeHandler("byonix-start",welcome);
    profile.setHttpCacheType(QWebEngineProfile::MemoryHttpCache);
    profile.setHttpCacheMaximumSize(16 * 1024 * 1024);
    profile.setPersistentCookiesPolicy(QWebEngineProfile::NoPersistentCookies);
    QHash<int,QWebEngineView*> views;
    QHash<int,int> last;
    struct Box {xcb_window_t parent=0,last=0,attached=0;QRect rect;QRegion holes;bool show=false,focus=false;int clientHeight=0;};
    QHash<int,Box> boxes;
    QHash<int,QStringList> initScripts;
    auto *x11=app.nativeInterface<QNativeInterface::QX11Application>();
    if(!x11)return 4;
    auto *conn=x11->connection();
    // The adapter publishes commands by atomic rename on tmpfs. Coalesce
    // notifications within one event-loop turn, keeping a slow recovery scan.
    QFileSystemWatcher watcher;
    QTimer tick,watchdog;
    tick.setSingleShot(true);
    auto schedule=[&](){if(!tick.isActive())tick.start(0);};
    QObject::connect(&watcher,&QFileSystemWatcher::directoryChanged,&app,schedule);
    QObject::connect(&watchdog,&QTimer::timeout,&app,schedule);
    QRegularExpression re("^(\\d{8})-(\\d{8})\\.out$");
    QObject::connect(&tick,&QTimer::timeout,&app,[&](){
        const auto files=QDir(spool).entryList({"*.out"},QDir::Files|QDir::NoSymLinks,QDir::Name);
        for(const auto &name:files){
            auto m=re.match(name);if(!m.hasMatch())continue;
            int id=m.captured(1).toInt(),seq=m.captured(2).toInt();
            if(seq!=last.value(id)+1||id>4096)continue;
            QFile f(spool+"/"+name);
            if(!f.open(QIODevice::ReadOnly)||f.size()>8400000 || f.size()<2)continue;
            auto data=f.readAll();f.close();
            if(!f.remove())continue;
            last[id]=seq;
            QString msg=QString::fromUtf16((const char16_t*)data.constData(),data.size()/2);
            if(msg.isEmpty())continue;
            if(msg.front()=='X'){
                if(auto *v=views.take(id)){
                    static_cast<Page*>(v->page())->returnFocus();
                    v->hide();v->deleteLater();
                }
                boxes.remove(id);initScripts.remove(id);
                continue;
            }
            if(msg.front()=='M'){
                boxes[id].holes=mapRegion(msg.mid(1));
                boxes[id].last=0;
                continue;
            }
            if(msg.front()=='F'){
                boxes[id].focus=true;
                continue;
            }
            if(msg.front()=='P'){
                auto parts=msg.mid(1).split(' ');
                if(parts.size()!=6 && parts.size()!=7)continue;
                auto &box=boxes[id];
                box.parent=parts[0].toUInt();box.last=0;
                box.clientHeight=parts.value(6).toInt();
                box.rect=QRect(parts[1].toInt(),parts[2].toInt(),parts[3].toInt(),parts[4].toInt());
                box.show=parts[5]=="1" && box.rect.isValid() && box.rect.width()<=8192 && box.rect.height()<=8192;
                continue;
            }
            if(!views.contains(id)){
                if(msg.front()!='N'){
                    if((msg.front()=='A'||msg.front()=='J') && initScripts[id].size()<4 && msg.size()<65536)
                        initScripts[id]<<msg.mid(1);
                    continue;
                }
                if(views.size()>=16)continue;
                auto *v=new QWebEngineView();
                v->setPage(new Page(&profile,id,v));
                v->setWindowFlags(Qt::FramelessWindowHint|Qt::X11BypassWindowManagerHint);
                for(const auto &js:initScripts.take(id))static_cast<Page*>(v->page())->add(js);
                v->setAttribute(Qt::WA_ShowWithoutActivating);
                v->setAttribute(Qt::WA_NativeWindow);
                v->winId();
                v->setWindowTitle("Byonix 0.3.2-beta · Linux Chromium");
                v->setContextMenuPolicy(Qt::NoContextMenu);
                views[id]=v;
            }
            auto *v=views[id];
            static_cast<Page*>(v->page())->command(msg.front(),msg.mid(1));
        }
        for(auto it=views.begin();it!=views.end();++it) {
            auto *v=it.value();auto &box=boxes[it.key()];
            auto *page=static_cast<Page*>(v->page());
            if(!box.show || !box.parent || !static_cast<Page*>(v->page())->started){
                if(v->isVisible()){page->returnFocus();v->hide();}
                box.focus=false;
                box.last=0;continue;
            }
            if(box.last && box.last==v->winId() && v->isVisible() && !box.focus)continue;
            QRect placement=box.rect;
            if(box.clientHeight>0){
                auto *geo=xcb_get_geometry_reply(conn,xcb_get_geometry(conn,box.parent),nullptr);
                if(geo){
                    const int gap=int(geo->height)-box.clientHeight;
                    if(gap>0 && gap<=64 && placement.bottom()+gap<geo->height)
                        placement.translate(0,gap);
                    free(geo);
                }
            }
            v->setGeometry(placement);
            if(box.holes.isEmpty())v->clearMask();
            else v->setMask(QRegion(v->rect()).subtracted(box.holes));
            xcb_window_t child=v->winId();
            if(box.attached!=box.parent){
                xcb_reparent_window(conn,child,box.parent,placement.x(),placement.y());
                box.attached=box.parent;
            }
            if(!v->isVisible())v->show();
            child=v->winId();
            uint32_t values[]={(uint32_t)placement.x(),(uint32_t)placement.y(),
                               (uint32_t)box.rect.width(),(uint32_t)box.rect.height(),XCB_STACK_MODE_ABOVE};
            xcb_configure_window(conn,child,XCB_CONFIG_WINDOW_X|XCB_CONFIG_WINDOW_Y|XCB_CONFIG_WINDOW_WIDTH|
                                  XCB_CONFIG_WINDOW_HEIGHT|XCB_CONFIG_WINDOW_STACK_MODE,values);
            xcb_map_window(conn,child);xcb_flush(conn);
            const bool attachedNow=page->child!=child || page->frame!=box.parent;
            if(page->child!=child)page->suspendedKeys=0;
            page->frame=box.parent;page->child=child;
            // A newly attached status/chat panel must not swallow a release
            // merely because the pointer crossed it during a held direction.
            if(attachedNow && !box.focus)page->keyboard(false);
            if(box.focus){
                page->keyboard(true);
                transferFocus(box.parent,child);
                box.focus=false;
            }
            box.last=child;
        }
    });
    watchdog.start(watcher.addPath(spool)?500:15);
    schedule();
    QFile flag(spool+"/qt.ready");if(!flag.open(QIODevice::WriteOnly))return 5;flag.close();
    int status=app.exec();
    qDeleteAll(views);return status;
}
