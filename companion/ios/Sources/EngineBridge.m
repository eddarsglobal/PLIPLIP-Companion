#import "EngineBridge.h"
#import <Python/Python.h>
static BOOL initialized = NO;
static NSString *initializationError = nil;
static BOOL set_path(PyConfig *cfg, const char *path, wchar_t **field) {
    return !PyStatus_Exception(PyConfig_SetBytesString(cfg, field, path));
}
static NSString *errorJSON(NSString *message) {
    NSData *d=[NSJSONSerialization dataWithJSONObject:@{@"ok":@NO,@"message":message} options:0 error:nil];
    return [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding];
}
NSString *PLInitialize(void) {
    if(initialized) return @"ready";
    if(initializationError) return initializationError;
    NSString *root=NSBundle.mainBundle.resourcePath;
    NSString *home=[root stringByAppendingPathComponent:@"python"];
    NSString *lib=[home stringByAppendingPathComponent:@"lib/python3.13"];
    NSString *app=[root stringByAppendingPathComponent:@"app"];
    NSString *cert=[lib stringByAppendingPathComponent:@"site-packages/certifi/cacert.pem"];
    setenv("SSL_CERT_FILE",cert.fileSystemRepresentation,1);
    PyPreConfig pre; PyPreConfig_InitIsolatedConfig(&pre); pre.utf8_mode=1;
    PyStatus s=Py_PreInitialize(&pre);
    if(PyStatus_Exception(s)) {initializationError=@"Python preinitialization failed";return initializationError;}
    PyConfig cfg;PyConfig_InitIsolatedConfig(&cfg);
    cfg.write_bytecode=0;cfg.buffered_stdio=0;cfg.install_signal_handlers=0;cfg.site_import=0;cfg.module_search_paths_set=1;
    BOOL ok=set_path(&cfg,home.fileSystemRepresentation,&cfg.home);
    for(NSString *dir in @[lib,[lib stringByAppendingPathComponent:@"lib-dynload"],[lib stringByAppendingPathComponent:@"site-packages"],app]) {
        wchar_t *path=Py_DecodeLocale(dir.fileSystemRepresentation,NULL);
        if(!path){ok=NO;break;}
        s=PyWideStringList_Append(&cfg.module_search_paths,path);PyMem_RawFree(path);
        if(PyStatus_Exception(s)){ok=NO;break;}
    }
    if(ok)s=Py_InitializeFromConfig(&cfg);
    NSString *detail=PyStatus_Exception(s)&&s.err_msg?[NSString stringWithUTF8String:s.err_msg]:@"Python path configuration failed";
    PyConfig_Clear(&cfg);
    if(!ok||PyStatus_Exception(s)){initializationError=detail;return initializationError;}
    initialized=YES;PyEval_SaveThread();return @"ready";
}
NSString *PLInvoke(NSString *function, NSString *requestJSON) {
    NSString *state=PLInitialize();
    if(![state isEqualToString:@"ready"])return errorJSON(state);
    PyGILState_STATE gs=PyGILState_Ensure();
    PyObject *module=PyImport_ImportModule("pliplip_engine");
    PyObject *call=module?PyObject_GetAttrString(module,function.UTF8String):NULL;
    PyObject *arg=PyUnicode_FromString(requestJSON.UTF8String);
    PyObject *result=call&&arg?PyObject_CallOneArg(call,arg):NULL;
    NSString *value=nil;
    if(result&&PyUnicode_Check(result)){const char *v=PyUnicode_AsUTF8(result);if(v)value=[NSString stringWithUTF8String:v];}
    if(!value){PyErr_Print();value=errorJSON(@"Local Python engine failed");}
    Py_XDECREF(result);Py_XDECREF(arg);Py_XDECREF(call);Py_XDECREF(module);PyGILState_Release(gs);
    return value;
}
