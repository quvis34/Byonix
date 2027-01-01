#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <string.h>

static int blocked(const char *path)
{
    return path && strcmp(path, "/dev/ntsync") == 0;
}

static int call_open(const char *symbol, const char *path, int flags, mode_t mode)
{
    int (*real)(const char *, int, ...) = dlsym(RTLD_NEXT, symbol);
    return real(path, flags, mode);
}

static int call_openat(const char *symbol, int dirfd, const char *path, int flags, mode_t mode)
{
    int (*real)(int, const char *, int, ...) = dlsym(RTLD_NEXT, symbol);
    return real(dirfd, path, flags, mode);
}

static mode_t open_mode(int flags, va_list args)
{
    if (flags & (O_CREAT | O_TMPFILE)) return va_arg(args, mode_t);
    return 0;
}

int open(const char *path, int flags, ...)
{
    mode_t mode = 0;
    if (blocked(path)) { errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list args;
        va_start(args, flags);
        mode = open_mode(flags, args);
        va_end(args);
    }
    return call_open("open", path, flags, mode);
}

int open64(const char *path, int flags, ...)
{
    mode_t mode = 0;
    if (blocked(path)) { errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list args;
        va_start(args, flags);
        mode = open_mode(flags, args);
        va_end(args);
    }
    return call_open("open64", path, flags, mode);
}

int openat(int dirfd, const char *path, int flags, ...)
{
    mode_t mode = 0;
    if (blocked(path)) { errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list args;
        va_start(args, flags);
        mode = open_mode(flags, args);
        va_end(args);
    }
    return call_openat("openat", dirfd, path, flags, mode);
}

int openat64(int dirfd, const char *path, int flags, ...)
{
    mode_t mode = 0;
    if (blocked(path)) { errno = ENOENT; return -1; }
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list args;
        va_start(args, flags);
        mode = open_mode(flags, args);
        va_end(args);
    }
    return call_openat("openat64", dirfd, path, flags, mode);
}
