/* Warm up the Windows GUI before starting two applications concurrently. */
#include <windows.h>
int main(void) {
    HWND h = CreateWindowW(L"STATIC",L"Byonix",WS_POPUP,0,0,16,16,NULL,NULL,NULL,NULL);
    if(!h) return 1;
    DestroyWindow(h);
    return 0;
}
