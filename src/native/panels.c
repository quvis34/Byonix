/* Byonix: Windows accessibility events only, outside Dream Seeker.
   Never change the game window or the relative positions of controls. */
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

static HWND root, board, menu, container;
static DWORD pid;
static HWINEVENTHOOK hook,layout_hook;
static BOOL ours;
static const WCHAR key[]=L"Byonix.MapHidden";
static BOOL dirty;
static DWORD last_hide, menu_time, pending;
static BOOL match(HWND h,const WCHAR *s){
    WCHAR buf[100]; return h && GetClassName(h,buf,100) && !wcscmp(buf,s);
}
static BOOL own(HWND h){
    DWORD p=0; GetWindowThreadProcessId(h,&p);return p==pid;
}
static BOOL target(HWND w){
    if(!IsWindowVisible(w) || !match(w,L"#32770") || GetWindow(w,GW_OWNER))return FALSE;
    DWORD p=0;GetWindowThreadProcessId(w,&p);
    HANDLE proc=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION,FALSE,p);
    if(!proc)return FALSE;
    WCHAR path[2048];DWORD n=2048;
    BOOL ok=QueryFullProcessImageName(proc,0,path,&n);
    CloseHandle(proc);
    if(!ok)return FALSE;
    WCHAR *base=wcsrchr(path,L'\\');
    return base&&!_wcsicmp(base+1,L"dreamseeker.exe");
}
static BOOL CALLBACK findBoard(HWND w,LPARAM ignored){
    if(!match(w,L"Static") || !own(w))return TRUE;
    RECT map,game;
    GetWindowRect(w,&map);GetClientRect(root,&game);
    if(map.right-map.left<game.right/3 || map.bottom-map.top<game.bottom/2 || map.right-map.left<320)return TRUE;
    /* Some servers put the Static map directly next to the WebView.
       Others use a two-level wrapper around the map instead. */
    HWND candidates[]={w,GetParent(GetParent(w))};
    for(int i=0;i<2;++i){
        HWND panel=candidates[i],host=GetParent(panel);
        if((i && !match(panel,L"#32770")) || !match(host,L"#32770") ||
           !own(panel) || !own(host))continue;
        RECT area;GetWindowRect(panel,&area);
        if(!EqualRect(&area,&map))continue;
        if(!(GetWindowLong(panel,GWL_STYLE)&WS_VISIBLE) && !GetProp(panel,key))continue;
        for(HWND sib=GetWindow(host,GW_CHILD);sib;sib=GetWindow(sib,GW_HWNDNEXT)){
            if(sib==panel||!own(sib)||!match(sib,L"#32770"))continue;
            if(!FindWindowEx(sib,NULL,L"Chrome_WidgetWin_0",NULL))continue;
            RECT r;GetWindowRect(sib,&r);
            if(!EqualRect(&r,&map))continue;
            board=panel;menu=sib;container=host;ours=GetProp(panel,key)!=NULL;return FALSE;
        }
    }
    return TRUE;
}
static BOOL CALLBACK findRoot(HWND w,LPARAM ignored){
    if(!target(w))return TRUE;
    root=w; GetWindowThreadProcessId(w,&pid);
    EnumChildWindows(w,findBoard,0);
    if(board)return FALSE;
    root=NULL;
    return TRUE;
}
static void restore(void){
    if(ours && IsWindow(board) && own(board) && GetProp(board,key)){
        if(ShowWindowAsync(board,SW_SHOWNA)){
            RemoveProp(board,key);ours=FALSE;
            puts("map restored");fflush(stdout);
        }
    }
}
static void syncPanels(void){
    if(!IsWindow(root)||!IsWindow(board)||!IsWindow(menu))return;
    if(!IsWindowVisible(root)||IsIconic(root))return;
    if(!IsWindowVisible(menu)){restore();return;}
    RECT r,b;GetWindowRect(menu,&r);GetWindowRect(board,&b);
    if(!EqualRect(&r,&b)){restore();return;}
    if(!(GetWindowLong(board,GWL_STYLE)&WS_VISIBLE))return;
    /* ShowWindowAsync queues the change on the game thread. Don't send
       duplicate hide requests while that thread is still processing it. */
    if(ours && GetTickCount()-last_hide<100)return;
    if(!SetProp(board,key,(HANDLE)1))return;
    if(!ShowWindowAsync(board,SW_HIDE)){if(!ours)RemoveProp(board,key);return;}
    last_hide=GetTickCount();
    ours=TRUE;puts("menu shown");fflush(stdout);
}
static void CALLBACK changed(HWINEVENTHOOK h,DWORD ev,HWND w,LONG obj,LONG kid,DWORD tid,DWORD t){
    /* React to the final visibility after a burst. No calls into the
       game and no recursive ShowWindow from the notification itself. */
    if(obj!=OBJID_WINDOW || (w!=menu&&w!=board&&w!=root&&w!=container))return;
    dirty=TRUE;
    if(ev==EVENT_OBJECT_LOCATIONCHANGE)return;
    if(ev==EVENT_OBJECT_DESTROY){pending=0;return;}
    if(w==menu){menu_time=t;pending=ev;}
    else if(w==board && pending && ev!=pending){
        DWORD delay=t-menu_time;
        if(delay<2000){
            printf("Byonix panel %s event-to-event %lu ms\n",pending==EVENT_OBJECT_SHOW?"show":"hide",delay);
            fflush(stdout);
        }
        pending=0;
    }
}
int main(int argc,char **argv){
    BOOL probe=argc>1&&!strcmp(argv[1],"--check");
    HANDLE guard=CreateMutex(NULL,FALSE,L"Local\\Byonix.Menu.v1");
    if(!guard)return 1;
    if(!probe && GetLastError()==ERROR_ALREADY_EXISTS)return 0;
    DWORD started=GetTickCount();
    while(!root){
        EnumWindows(findRoot,0);
        if(root)break;
        if(probe||GetTickCount()-started>=180000)return 2;
        Sleep(125);
    }
    printf("matched game=%lx menu=%lx board=%lx visible=%d owned=%d\n",(long)(UINT_PTR)root,(long)(UINT_PTR)menu,(long)(UINT_PTR)board,IsWindowVisible(menu),ours);fflush(stdout);
    if(probe)return 0;
    /* pid already restricts notifications to this Dream Seeker instance.
       In Wine 11.23 SKIPOWNPROCESS compares the event source with that
       target PID, so combining them suppresses every matching notification. */
    hook=SetWinEventHook(EVENT_OBJECT_DESTROY,EVENT_OBJECT_HIDE,NULL,changed,pid,0,WINEVENT_OUTOFCONTEXT);
    /* WebView can receive its final rectangle after EVENT_OBJECT_SHOW.
       A separate range avoids unrelated accessibility events. */
    layout_hook=SetWinEventHook(EVENT_OBJECT_LOCATIONCHANGE,EVENT_OBJECT_LOCATIONCHANGE,
                                NULL,changed,pid,0,WINEVENT_OUTOFCONTEXT);
    printf("menu events %s, layout %s\n",hook?"enabled":"polling",layout_hook?"enabled":"polling");fflush(stdout);
    syncPanels();
    MSG m;
    DWORD checked=GetTickCount(),stop_checked=checked;
    while(IsWindow(root)&&own(root)){
        DWORD interval=(!menu||!board)?50:hook?250:16;
        if(!layout_hook && pending && GetTickCount()-menu_time<300)interval=16;
        DWORD elapsed=GetTickCount()-checked;
        DWORD result=MsgWaitForMultipleObjectsEx(0,NULL,elapsed<interval?interval-elapsed:0,
                                                 QS_ALLINPUT,MWMO_INPUTAVAILABLE);
        if(result==WAIT_FAILED)break;
        while(PeekMessage(&m,NULL,0,0,PM_REMOVE)){
            if(m.message==WM_QUIT)goto done;
            TranslateMessage(&m);DispatchMessage(&m);
        }
        if(!dirty && GetTickCount()-checked<interval)continue;
        dirty=FALSE;
        checked=GetTickCount();
        if(!IsWindow(root)||!own(root))break;
        if(!IsWindow(board)||!IsWindow(menu)||!IsChild(root,board)||!IsChild(root,menu)){
            restore();menu=board=container=NULL;ours=FALSE;
            EnumChildWindows(root,findBoard,0);
        }
        syncPanels();
        if(checked-stop_checked>=1000){
            stop_checked=checked;
            if(GetFileAttributes(L"byonix-stop.flag")!=INVALID_FILE_ATTRIBUTES)break;
        }
    }
done:
    restore();
    if(layout_hook)UnhookWinEvent(layout_hook);
    if(hook)UnhookWinEvent(hook);
    CloseHandle(guard);
    return 0;
}
