// Byonix 0.3.3-beta. Only Dream Seeker uses Linux panels. Keep the BYOND pager on
// Microsoft's WebView2, including login. C:\byonix is a session-only mount.
#include <windows.h>
#include <cstdio>
#include <string>
#include <map>
#include <vector>
#include "WebView2.h"
using std::wstring;
static wstring spool=L"C:\\byonix\\";
static wstring inbox;
static bool isDreamSeeker() {
    wchar_t exe[MAX_PATH];
    DWORD n=GetModuleFileNameW(nullptr,exe,MAX_PATH);
    if(!n||n>=MAX_PATH)return false;
    const wchar_t *base=wcsrchr(exe,L'\\');
    return base && !_wcsicmp(base+1,L"dreamseeker.exe");
}
static bool online() {
    return GetFileAttributesW(L"C:\\byonix\\online.flag")!=INVALID_FILE_ATTRIBUTES;
}
static HMODULE stock(){
    static HMODULE dll=LoadLibraryW(L"C:\\byonix\\ByonixStock.dll");
    return dll;
}
template<typename T> static T original(const char *name){
    return stock()?reinterpret_cast<T>(GetProcAddress(stock(),name)):nullptr;
}
static void trace(const char *method) {
    FILE *f=_wfopen((spool+L"methods.log").c_str(),L"a");
    if (f) { fprintf(f,"%s\n",method);fclose(f); }
}
static HRESULT copystr(LPWSTR *out,LPCWSTR value) {
    if(!out) return E_POINTER;
    *out=(LPWSTR)CoTaskMemAlloc((wcslen(value)+1)*sizeof(WCHAR));
    if(!*out) return E_OUTOFMEMORY;
    wcscpy(*out,value); return S_OK;
}
template<class T, const IID *id> struct Ref : T {
    LONG refs=1;
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID riid,void **obj) override {
        if(!obj) return E_POINTER;
        *obj=nullptr;
        if(riid!=*id && riid!=IID_IUnknown) return E_NOINTERFACE;
        *obj=static_cast<T*>(this); AddRef(); return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override {return InterlockedIncrement(&refs);}
    ULONG STDMETHODCALLTYPE Release() override {
        LONG n=InterlockedDecrement(&refs); if(!n) delete this; return n;
    }
    virtual ~Ref()=default;
};
#include "base.inc"
#define METHOD(x) HRESULT STDMETHODCALLTYPE x
#define GET(fn,t,val) METHOD(get_##fn)(t *p) override {if(!p)return E_POINTER;*p=val;return S_OK;}
#define LISTENER(fn) \
    ICoreWebView2##fn##EventHandler *fn=nullptr; \
    METHOD(add_##fn)(ICoreWebView2##fn##EventHandler *p, EventRegistrationToken *t) override { \
        if(p)p->AddRef();if(fn)fn->Release();fn=p;if(t)t->value=1;return S_OK;} \
    METHOD(remove_##fn)(EventRegistrationToken t) override {if(fn)fn->Release();fn=nullptr;return S_OK;}
struct Starting:BaseNavigationStartingEventArgs {
    wstring url;
    BOOL cancel=FALSE;
    METHOD(get_Uri)(LPWSTR *p) override {return copystr(p,url.c_str());}
    METHOD(put_Cancel)(BOOL b) override {cancel=b;return S_OK;}
    GET(Cancel,BOOL,cancel)
    GET(IsUserInitiated,BOOL,FALSE)
    GET(IsRedirected,BOOL,FALSE)
    GET(NavigationId,UINT64,1)
};
struct Completed:BaseNavigationCompletedEventArgs {
    BOOL success=TRUE;
    GET(IsSuccess,BOOL,success)
    GET(WebErrorStatus,COREWEBVIEW2_WEB_ERROR_STATUS,COREWEBVIEW2_WEB_ERROR_STATUS_UNKNOWN)
    GET(NavigationId,UINT64,1)
};
struct Source:BaseSourceChangedEventArgs {GET(IsNewDocument,BOOL,TRUE)};
struct Loading:BaseContentLoadingEventArgs {GET(IsErrorPage,BOOL,FALSE) GET(NavigationId,UINT64,1)};
static unsigned serial;
static std::map<UINT_PTR,struct View*> views;
static void CALLBACK timer(HWND,UINT,UINT_PTR,DWORD);
// WM_TIMER can starve behind painting and input during a busy game. Keep
// the normal timer as a fallback, but wake the owning UI thread with a
// posted message if a Chromium reply is waiting on the session tmpfs.
// The worker never touches a View, invokes COM or calls Dream Seeker.
static const UINT repliesReady=WM_APP+0x34;
struct ReplyPump {
    HWND window=nullptr;
    WNDPROC previous=nullptr;
    HANDLE poll=nullptr, done=nullptr, thread=nullptr;
    HANDLE directory=INVALID_HANDLE_VALUE;
    // Chromium commits files by rename. Only watch the reply directory:
    // output commands can arrive hundreds of times per second.
    static DWORD WINAPI watch(void *context) {
        auto *p=static_cast<ReplyPump*>(context);
        OVERLAPPED ov={};
        ov.hEvent=CreateEventW(nullptr,TRUE,FALSE,nullptr);
        if(!ov.hEvent)return 1;
        HANDLE events[]={p->done,ov.hEvent};
        alignas(DWORD) BYTE data[4096];
        bool scan=true;
        while(WaitForSingleObject(p->done,0)==WAIT_TIMEOUT){
            ResetEvent(ov.hEvent);
            if(!ReadDirectoryChangesW(p->directory,data,sizeof(data),FALSE,
                    FILE_NOTIFY_CHANGE_FILE_NAME,nullptr,&ov,nullptr))break;
            // Arm first to cover replies published while the scan is in progress.
            if(scan)check(p,FALSE);
            DWORD ready=WaitForMultipleObjects(2,events,FALSE,INFINITE);
            if(ready!=WAIT_OBJECT_0+1)CancelIoEx(p->directory,&ov);
            DWORD bytes=0;
            if(!GetOverlappedResult(p->directory,&ov,&bytes,TRUE) || ready!=WAIT_OBJECT_0+1)break;
            scan=!bytes; // overflow
            for(DWORD off=0;off+sizeof(FILE_NOTIFY_INFORMATION)<=bytes;){
                auto *entry=reinterpret_cast<FILE_NOTIFY_INFORMATION*>(data+off);
                if(entry->Action==FILE_ACTION_ADDED || entry->Action==FILE_ACTION_RENAMED_NEW_NAME)
                    scan=true;
                if(!entry->NextEntryOffset || entry->NextEntryOffset>bytes-off)break;
                off+=entry->NextEntryOffset;
            }
        }
        CloseHandle(ov.hEvent);
        return 0;
    }
    LONG queued=0;
    wstring pattern;
    static void CALLBACK check(void *context,BOOLEAN) {
        auto *pump=static_cast<ReplyPump*>(context);
        if(InterlockedCompareExchange(&pump->queued,1,0))return;
        WIN32_FIND_DATAW entry;
        HANDLE scan=FindFirstFileW(pump->pattern.c_str(),&entry);
        if(scan!=INVALID_HANDLE_VALUE){
            // A bit is a hint, not an identifier. A collision just makes
            // another view check its own sequence number on the UI thread.
            unsigned mask=0;
            do {
                if(wcslen(entry.cFileName)==20 && entry.cFileName[8]==L'-')
                    mask|=1u<<(wcstoul(entry.cFileName,nullptr,10)%32);
            }while(FindNextFileW(scan,&entry));
            FindClose(scan);
            if(mask && PostMessageW(pump->window,repliesReady,mask,0))return;
        }
        InterlockedExchange(&pump->queued,0);
    }
    static LRESULT CALLBACK receive(HWND,UINT,WPARAM,LPARAM);
    void start(){
        if(window)return;
        pattern=inbox+L"*.in";
        window=CreateWindowExW(0,L"STATIC",L"",0,0,0,0,0,HWND_MESSAGE,nullptr,nullptr,nullptr);
        if(!window)return;
        previous=reinterpret_cast<WNDPROC>(SetWindowLongPtrW(window,GWLP_WNDPROC,reinterpret_cast<LONG_PTR>(receive)));
        if(!previous){DestroyWindow(window);window=nullptr;return;}
        directory=CreateFileW((spool+L"replies").c_str(),FILE_LIST_DIRECTORY,
            FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,
            FILE_FLAG_BACKUP_SEMANTICS|FILE_FLAG_OVERLAPPED,nullptr);
        if(directory!=INVALID_HANDLE_VALUE && (done=CreateEventW(nullptr,TRUE,FALSE,nullptr)))
            thread=CreateThread(nullptr,0,watch,this,0,nullptr);
        // Keep a slow recovery scan, or the original rate if notification setup fails.
        DWORD period=thread?120:12;
        CreateTimerQueueTimer(&poll,nullptr,check,this,period,period,WT_EXECUTEDEFAULT);
    }
    void stop(){
        if(!window)return;
        if(thread){SetEvent(done);WaitForSingleObject(thread,INFINITE);CloseHandle(thread);thread=nullptr;}
        if(done){CloseHandle(done);done=nullptr;}
        if(directory!=INVALID_HANDLE_VALUE){CloseHandle(directory);directory=INVALID_HANDLE_VALUE;}
        if(poll)DeleteTimerQueueTimer(nullptr,poll,INVALID_HANDLE_VALUE);
        DestroyWindow(window);
        window=nullptr;poll=nullptr;
        InterlockedExchange(&queued,0);
    }
};
static ReplyPump pump;
struct View:Base {
    UINT_PTR tid;
    unsigned id=++serial, sent=0, received=0;
    wstring url=L"about:blank";
    BaseSettings *settings=new BaseSettings;
    HWND host;
    bool closed=false,visible=true,wasHidden=false;
    RECT bounds={};
    wstring lastPlacement, lastMaps;
    DWORD nextMapCheck=0;
    // TGUI puts live BYOND maps (for example the character preview) above
    // its browser. The Linux browser is a child of the X11 top-level, so
    // use actual sibling geometry and stacking order from Wine to clip it.
    void maps(HWND top,const RECT &area,bool moved) {
        if(GetParent(host)!=top)return;
        DWORD now=GetTickCount();
        if(!moved && (LONG)(now-nextMapCheck)<0)return;
        nextMapCheck=now+80;
        wstring holes;
        unsigned count=0;
        for(HWND w=GetWindow(host,GW_HWNDPREV);w && count<8;w=GetWindow(w,GW_HWNDPREV)){
            WCHAR cls[32];
            RECT r,part;
            DWORD process=0;
            GetWindowThreadProcessId(w,&process);
            if(process!=GetCurrentProcessId() || !IsWindowVisible(w) ||
               !GetClassNameW(w,cls,32) || _wcsicmp(cls,L"Static") || !GetWindowRect(w,&r))continue;
            MapWindowPoints(NULL,top,(POINT*)&r,2);
            if(!IntersectRect(&part,&r,&area) || EqualRect(&part,&area))continue;
            wchar_t value[96];
            swprintf(value,96,L"%ld,%ld,%ld,%ld;",part.left-area.left,part.top-area.top,
                     part.right-part.left,part.bottom-part.top);
            holes+=value;
            count++;
        }
        if(lastMaps!=holes && send('M',holes.c_str()))lastMaps=holes;
    }
    void place() {
        if(closed||!IsWindow(host))return;
        // Avoid translating every off-screen panel while it stays hidden.
        BOOL show=visible && IsWindowVisible(host);
        if(!show && wasHidden)return;
        HWND top=GetAncestor(host,GA_ROOT);
        ULONG xid=(ULONG)(ULONG_PTR)GetPropW(top,L"__wine_x11_whole_window");
        if(!xid)return;
        RECT rect=bounds;
        if(IsRectEmpty(&rect)) GetClientRect(host,&rect);
        MapWindowPoints(host,top,(POINT*)&rect,2);
        // MapWindowPoints is relative to the client. The Wine X11 parent can
        // also contain its native menu bar. Measure the actual gap in Qt.
        RECT client={};
        if(GetMenu(top)) GetClientRect(top,&client);
        show=show && !IsIconic(top);
        wchar_t value[128];
        swprintf(value,128,L"%lu %ld %ld %ld %ld %d %ld",xid,rect.left,rect.top,rect.right-rect.left,rect.bottom-rect.top,show,client.bottom);
        bool moved=lastPlacement!=value;
        if(moved && send('P',value))lastPlacement=value;
        if(show)maps(top,rect,moved);
        wasHidden=!show && lastPlacement==value && !IsWindowVisible(host);
    }
    LISTENER(NavigationStarting)
    LISTENER(NavigationCompleted)
    LISTENER(SourceChanged)
    LISTENER(ContentLoading)
    View(HWND h):host(h) {
        tid=SetTimer(NULL,0,20,timer);
        if(tid){views[tid]=this;pump.start();}
    }
    void close() {
        if(closed)return;
        if(tid){
            KillTimer(NULL,tid);views.erase(tid);
            if(views.empty())pump.stop();
        }
        send(L'X',L"");
        closed=true;
        remove_NavigationStarting({}); remove_NavigationCompleted({});
        remove_SourceChanged({}); remove_ContentLoading({});
    }
    ~View() override {close();settings->Release();}
    bool send(wchar_t op,LPCWSTR data) {
        if(closed||!data||wcslen(data)>4194304||sent>99999990)return false;
        wchar_t name[100],tmp[112];
        swprintf(name,100,L"%ls%08u-%08u.out",spool.c_str(),id,sent+1);
        swprintf(tmp,112,L"%ls.tmp",name);
        FILE* f=_wfopen(tmp,L"wb");
        if(!f)return false;
        size_t n=wcslen(data);
        bool ok=fwrite(&op,2,1,f)==1 && fwrite(data,2,n,f)==n;
        if(fclose(f)||!ok||!MoveFileW(tmp,name))return false;
        sent++;return true;
    }
    bool receive() {
        wchar_t path[96];
        swprintf(path,96,L"%ls%08u-%08u.in",inbox.c_str(),id,received+1);
        if(GetFileAttributesW(path)==INVALID_FILE_ATTRIBUTES)return false;
        FILE*f=_wfopen(path,L"rb");
        if(!f)return false;
        wchar_t data[8193]={};
        size_t len=fread(data,2,8192,f);
        fclose(f);DeleteFileW(path);received++;
        if(!len||len==8192)return false;
        if(data[0]=='L' && NavigationCompleted) {
            Completed *c=new Completed;
            c->success=data[1]=='1';NavigationCompleted->Invoke(this,c);c->Release();
        }
        const bool pager = online() && (!wcscmp(data+1,L"pager://loaded") ||
            !wcscmp(data+1,L"pager://ready") || !wcscmp(data+1,L"pager://hide") ||
            !wcscmp(data+1,L"pager://more") || !wcscmp(data+1,L"pager://close") ||
            !wcscmp(data+1,L"pager://ok") || (!wcsncmp(data+1,L"pager://ok?type=",16) && len<98));
        if(data[0]=='B' && (pager || !wcsncmp(data+1,L"byond://?",9) || !wcsncmp(data+1,L"byond://winset?",15) || !wcsncmp(data+1,L"byond://winget?",15))) {
            Starting *s=new Starting;
            s->url=data+1;
            if(NavigationStarting) NavigationStarting->Invoke(this,s);
            s->Release();
        }
        return !closed;
    }
    METHOD(get_Settings)(ICoreWebView2Settings **out) override {settings->AddRef();*out=settings;return S_OK;}
    METHOD(get_Source)(LPWSTR *out) override {return copystr(out,url.c_str());}
    METHOD(Navigate)(LPCWSTR uri) override {
        if(!uri)return E_INVALIDARG;
        trace("Navigate");
        Starting *s=new Starting;
        s->url=uri;
        if(NavigationStarting) NavigationStarting->Invoke(this,s);
        BOOL cancel=s->cancel;s->Release();
        if(cancel)return S_OK;
        url=uri;
        if(SourceChanged){auto *c=new Source;SourceChanged->Invoke(this,c);c->Release();}
        if(ContentLoading){auto *l=new Loading;ContentLoading->Invoke(this,l);l->Release();}
        return send('N',uri)?S_OK:E_FAIL;
    }
    METHOD(Reload)() override {return send('N',url.c_str())?S_OK:E_FAIL;}
    METHOD(NavigateToString)(LPCWSTR html) override {return send('H',html)?S_OK:E_FAIL;}
    METHOD(ExecuteScript)(LPCWSTR js,ICoreWebView2ExecuteScriptCompletedHandler *cb) override {
        
        if(!send('J',js))return E_FAIL;
        if(cb) cb->Invoke(E_NOTIMPL,nullptr);
        return S_OK;
    }
    METHOD(AddScriptToExecuteOnDocumentCreated)(LPCWSTR js,ICoreWebView2AddScriptToExecuteOnDocumentCreatedCompletedHandler *cb) override {
        if(!send('A',js))return E_FAIL;
        if(cb) cb->Invoke(S_OK,L"1");
        return S_OK;
    }
    METHOD(AddWebResourceRequestedFilter)(LPCWSTR,COREWEBVIEW2_WEB_RESOURCE_CONTEXT) override {return S_OK;}
    GET(CanGoBack,BOOL,FALSE)
    GET(CanGoForward,BOOL,FALSE)
    GET(BrowserProcessId,UINT32,0)
    METHOD(Stop)() override {return S_OK;}
};
static void CALLBACK timer(HWND,UINT,UINT_PTR id,DWORD){
    auto i=views.find(id);
    if(i!=views.end()){auto *v=i->second;v->AddRef();v->place();for(int n=0;n<12 && v->receive();++n){}v->Release();}
}
LRESULT CALLBACK ReplyPump::receive(HWND h,UINT msg,WPARAM wp,LPARAM lp) {
    if(msg!=repliesReady || h!=pump.window)return CallWindowProcW(pump.previous,h,msg,wp,lp);
    // Allow a second wake while this batch is being processed.
    InterlockedExchange(&pump.queued,0);
    // NavigationStarting can close or create views. Revalidate each ID.
    std::vector<UINT_PTR> ids;
    for(auto &item:views)
        if(wp & (1u<<(item.second->id%32)))ids.push_back(item.first);
    for(auto id:ids){
        auto it=views.find(id);
        if(it==views.end())continue;
        auto *v=it->second;
        v->AddRef();
        if(v->receive()){
            int n=1;
            while(n<12 && v->receive())++n;
            if(n==12 && h==pump.window)check(&pump,FALSE);
            v->place();
        }
        v->Release();
    }

    return 0;
}
struct Controller:BaseController {
    HWND h; RECT rect={}; BOOL visible=TRUE; View *v;
    Controller(HWND parent):h(parent),v(new View(parent)){}
    ~Controller() override {v->Release();}
    METHOD(get_CoreWebView2)(ICoreWebView2 **out) override {v->AddRef();*out=v;return S_OK;}
    GET(ParentWindow,HWND,h)
    GET(IsVisible,BOOL,visible)
    GET(Bounds,RECT,rect)
    GET(ZoomFactor,double,1.0)
    METHOD(put_Bounds)(RECT r) override {rect=r;v->bounds=r;v->place();return S_OK;}
    METHOD(put_IsVisible)(BOOL b) override {visible=b;v->visible=b;v->place();return S_OK;}
    METHOD(put_ZoomFactor)(double) override {return S_OK;}
    METHOD(NotifyParentWindowPositionChanged)() override {v->place();return S_OK;}
    METHOD(MoveFocus)(COREWEBVIEW2_MOVE_FOCUS_REASON) override {
        if(visible && IsWindowVisible(h) && GetForegroundWindow()==GetAncestor(h,GA_ROOT))
            v->send('F',L"");
        return S_OK;
    }
    METHOD(Close)() override {v->close();return S_OK;}
};
struct Environment:BaseEnvironment {
    METHOD(CreateCoreWebView2Controller)(HWND parent,ICoreWebView2CreateCoreWebView2ControllerCompletedHandler *cb) override {
        trace("CreateController");
        if(!cb)return E_POINTER;
        Controller *c=new Controller(parent);
        HRESULT r=cb->Invoke(S_OK,c);c->Release();return r;
    }
    METHOD(get_BrowserVersionString)(LPWSTR *v) override {return copystr(v,L"140.0.0.0");}
};
STDAPI GetAvailableCoreWebView2BrowserVersionString(PCWSTR path,LPWSTR *v){
    if(online()){
        auto f=original<decltype(&GetAvailableCoreWebView2BrowserVersionString)>("GetAvailableCoreWebView2BrowserVersionString");
        return f?f(path,v):E_FAIL;
    }
    return copystr(v,L"140.0.0.0");
}
STDAPI CompareBrowserVersions(PCWSTR a,PCWSTR b,int *c){
    if(online()){
        auto f=original<decltype(&CompareBrowserVersions)>("CompareBrowserVersions");
        return f?f(a,b,c):E_FAIL;
    }
    if(!a||!b||!c)return E_POINTER;
    *c=(_wtoi(a)>_wtoi(b))-(_wtoi(a)<_wtoi(b));return S_OK;
}
STDAPI CreateCoreWebView2EnvironmentWithOptions(PCWSTR path,PCWSTR data,ICoreWebView2EnvironmentOptions* opts,ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler *cb) {
    if(!cb)return E_POINTER;
    if(online()){
        if(!isDreamSeeker()){
            auto f=original<decltype(&CreateCoreWebView2EnvironmentWithOptions)>("CreateCoreWebView2EnvironmentWithOptions");
            return f?f(path,data,opts,cb):E_FAIL;
        }
        // A new Dream Seeker has a new HTTP listener and a fresh message queue.
        if(spool==L"C:\\byonix\\"){
            wstring dir=spool+L"panel-"+std::to_wstring(GetCurrentProcessId());
            if(!CreateDirectoryW(dir.c_str(),nullptr))return E_FAIL;
            spool=dir+L"\\";
        }
    }else if(!isDreamSeeker() || GetFileAttributesW(L"C:\\byonix\\lab.flag")==INVALID_FILE_ATTRIBUTES)return E_ACCESSDENIED;
    if(inbox.empty()){
        const auto dir=spool+L"replies";
        if(!CreateDirectoryW(dir.c_str(),nullptr) && GetLastError()!=ERROR_ALREADY_EXISTS)return E_FAIL;
        DWORD attr=GetFileAttributesW(dir.c_str());
        if(attr==INVALID_FILE_ATTRIBUTES || !(attr&FILE_ATTRIBUTE_DIRECTORY) || (attr&FILE_ATTRIBUTE_REPARSE_POINT))return E_FAIL;
        inbox=dir+L"\\";
    }
    trace("CreateEnvironment");
    auto *env=new Environment; HRESULT r=cb->Invoke(S_OK,env);env->Release();return r;
}
STDAPI CreateCoreWebView2Environment(ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler *cb) {
    return CreateCoreWebView2EnvironmentWithOptions(nullptr,nullptr,nullptr,cb);
}
