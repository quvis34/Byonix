"""Generate typed defaults for public WebView2 COM interfaces from the Microsoft SDK."""
from pathlib import Path
import re
import sys
sdk = Path(sys.argv[1]).read_text()
sdk = re.sub(r'/\*.*?\*/', '', sdk, flags=re.S)
for name in ['Environment', 'Controller', '', 'Settings', 'NavigationStartingEventArgs',
             'NavigationCompletedEventArgs', 'SourceChangedEventArgs', 'ContentLoadingEventArgs']:
    iface = 'ICoreWebView2'+name
    body = re.search(r'\b'+iface+r' : public IUnknown\s*\{\s*public:(.*?)\};',sdk,re.S)[1]
    print('struct Base'+name+' : Ref<'+iface+', &IID_'+iface+'> {')
    for sig in body.split(';'):
        if not sig.strip():
            continue
        decl = ' '.join(sig.split()).split(' = 0')[0]
        method = re.search(r'STDMETHODCALLTYPE (\w+)', decl)[1]
        print('    '+decl+' override {')
        if method.startswith('remove_'):
            print('        return S_OK;')
        elif method.startswith('add_'):
            print('        if(token) token->value=1; return S_OK;')
        elif method.startswith('put_') and name=='Settings':
            print('        return S_OK;')
        else:
            print('        trace("unsupported '+name+'.'+method+'"); return E_NOTIMPL;')
        print('    }')
    print('};')
