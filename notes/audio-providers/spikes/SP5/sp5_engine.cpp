// SP5: IMFMediaEngine in audio-only mode, with no window and no DXGI
// manager. A DLL with a C API so plain Python (the "console" case) and a
// running Kivy app (SDL has set up COM by then) drive the same code through
// ctypes. COM/MF setup and the IMFSourceResolver extension are copied from
// kivy/core/video/video_mediafoundation_implem.cpp, as W3 plans to do.
//
// Build (x64 Native Tools prompt): see build.bat.

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <objbase.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>
#include <mfmediaengine.h>
#include <mfreadwrite.h>
#include <atomic>
#include <string>
#include <vector>

#define API extern "C" __declspec(dllexport)

static double now_ms() {
    static LARGE_INTEGER freq = [] { LARGE_INTEGER f; QueryPerformanceFrequency(&f); return f; }();
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart * 1000.0 / freq.QuadPart;
}

static std::wstring to_source_uri(const std::wstring &url) {
    if (url.find(L"://") != std::wstring::npos) return url;
    wchar_t fullPath[MAX_PATH];
    if (!GetFullPathNameW(url.c_str(), MAX_PATH, fullPath, nullptr)) return url;
    std::wstring uri = L"file:///";
    for (wchar_t *p = fullPath; *p; p++) uri += (*p == L'\\') ? L'/' : *p;
    return uri;
}

// ---------------------------------------------------------------------
// COM/MF lifetime, as in the video provider.
// ---------------------------------------------------------------------
static int g_mf_refcount = 0;
static bool g_com_by_us = false;
static HRESULT g_last_coinit = S_OK;

static void mf_acquire() {
    if (g_mf_refcount++ == 0) {
        HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
        g_last_coinit = hr;
        g_com_by_us = SUCCEEDED(hr);
        MFStartup(MF_VERSION);
    }
}

static void mf_release() {
    if (--g_mf_refcount == 0) {
        MFShutdown();
        if (g_com_by_us) {
            CoUninitialize();
            g_com_by_us = false;
        }
    }
}

// What CoInitializeEx(STA) returns on the calling thread right now, and
// the apartment the thread is in. Balanced: leaves COM as it found it.
API int sp5_com_probe(int *apt_type, int *apt_qualifier) {
    APTTYPE t = APTTYPE_CURRENT;
    APTTYPEQUALIFIER q = APTTYPEQUALIFIER_NONE;
    HRESULT before = CoGetApartmentType(&t, &q);
    *apt_type = SUCCEEDED(before) ? (int)t : -1;
    *apt_qualifier = SUCCEEDED(before) ? (int)q : -1;
    HRESULT hr = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED);
    if (SUCCEEDED(hr)) CoUninitialize();
    return (int)hr;
}

API int sp5_last_coinit() { return (int)g_last_coinit; }

// ---------------------------------------------------------------------
// Engine callback: atomics and a Win32 event, never Python.
// ---------------------------------------------------------------------
enum { EV_LOADSTART, EV_METADATA, EV_CANPLAY, EV_PLAYING, EV_ENDED,
       EV_ERROR, EV_SEEKED, EV_COUNT };

class EngineNotify : public IMFMediaEngineNotify {
public:
    std::atomic<ULONG> ref{1};
    std::atomic<DWORD> errCode{0};
    std::atomic<HRESULT> errHr{S_OK};
    std::atomic<bool> errored{false};
    std::atomic<bool> ended{false};
    std::atomic<bool> loaded{false};
    std::atomic<int> endedCount{0};
    std::atomic<int> seekedCount{0};
    double t0 = 0;
    double first[EV_COUNT];
    HANDLE ready;  // set on LOADEDMETADATA or ERROR
    CRITICAL_SECTION lock;
    bool closed = false;

    EngineNotify() {
        for (double &v : first) v = -1;
        ready = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        InitializeCriticalSection(&lock);
    }
    virtual ~EngineNotify() {
        CloseHandle(ready);
        DeleteCriticalSection(&lock);
    }
    void mark(int ev) {
        if (first[ev] < 0) first[ev] = now_ms() - t0;
    }
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (riid == __uuidof(IMFMediaEngineNotify) || riid == IID_IUnknown) {
            *ppv = static_cast<IMFMediaEngineNotify*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++ref; }
    STDMETHODIMP_(ULONG) Release() override {
        ULONG r = --ref;
        if (r == 0) delete this;
        return r;
    }
    STDMETHODIMP EventNotify(DWORD event, DWORD_PTR param1, DWORD param2) override {
        EnterCriticalSection(&lock);
        if (!closed) {
            switch (event) {
            case MF_MEDIA_ENGINE_EVENT_LOADSTART: mark(EV_LOADSTART); break;
            case MF_MEDIA_ENGINE_EVENT_LOADEDMETADATA:
                mark(EV_METADATA);
                loaded = true;
                SetEvent(ready);
                break;
            case MF_MEDIA_ENGINE_EVENT_CANPLAY: mark(EV_CANPLAY); break;
            case MF_MEDIA_ENGINE_EVENT_PLAYING: mark(EV_PLAYING); break;
            case MF_MEDIA_ENGINE_EVENT_SEEKED: mark(EV_SEEKED); seekedCount++; break;
            case MF_MEDIA_ENGINE_EVENT_ENDED:
                mark(EV_ENDED);
                ended = true;
                endedCount++;
                break;
            case MF_MEDIA_ENGINE_EVENT_ERROR:
                mark(EV_ERROR);
                errCode = (DWORD)param1;
                errHr = (HRESULT)param2;
                errored = true;
                SetEvent(ready);
                break;
            }
        }
        LeaveCriticalSection(&lock);
        return S_OK;
    }
};

// ---------------------------------------------------------------------
// Source resolver extension, copied from the video provider.
// ---------------------------------------------------------------------
class ResolveCallback : public IMFAsyncCallback {
public:
    std::atomic<ULONG> ref{1};
    IMFSourceResolver *resolver;
    bool fromByteStream;
    IMFAsyncCallback *engineCb;
    IUnknown *engineState;
    ResolveCallback(IMFSourceResolver *r, bool bs, IMFAsyncCallback *cb, IUnknown *st)
        : resolver(r), fromByteStream(bs), engineCb(cb), engineState(st) {
        resolver->AddRef();
        engineCb->AddRef();
        if (engineState) engineState->AddRef();
    }
    virtual ~ResolveCallback() {
        resolver->Release();
        engineCb->Release();
        if (engineState) engineState->Release();
    }
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (riid == __uuidof(IMFAsyncCallback) || riid == IID_IUnknown) {
            *ppv = static_cast<IMFAsyncCallback*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++ref; }
    STDMETHODIMP_(ULONG) Release() override {
        ULONG r = --ref;
        if (r == 0) delete this;
        return r;
    }
    STDMETHODIMP GetParameters(DWORD *, DWORD *) override { return E_NOTIMPL; }
    STDMETHODIMP Invoke(IMFAsyncResult *result) override {
        MF_OBJECT_TYPE type = MF_OBJECT_INVALID;
        IUnknown *source = nullptr;
        HRESULT hr = fromByteStream
            ? resolver->EndCreateObjectFromByteStream(result, &type, &source)
            : resolver->EndCreateObjectFromURL(result, &type, &source);
        IMFAsyncResult *out = nullptr;
        if (SUCCEEDED(MFCreateAsyncResult(source, engineCb, engineState, &out))) {
            out->SetStatus(hr);
            MFInvokeCallback(out);
            out->Release();
        }
        if (source) source->Release();
        Release();
        return S_OK;
    }
};

class SourceExtension : public IMFMediaEngineExtension {
public:
    std::atomic<ULONG> ref{1};
    STDMETHODIMP QueryInterface(REFIID riid, void **ppv) override {
        if (riid == __uuidof(IMFMediaEngineExtension) || riid == IID_IUnknown) {
            *ppv = static_cast<IMFMediaEngineExtension*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ++ref; }
    STDMETHODIMP_(ULONG) Release() override {
        ULONG r = --ref;
        if (r == 0) delete this;
        return r;
    }
    STDMETHODIMP CanPlayType(BOOL, BSTR, MF_MEDIA_ENGINE_CANPLAY *answer) override {
        *answer = MF_MEDIA_ENGINE_CANPLAY_MAYBE;
        return S_OK;
    }
    STDMETHODIMP BeginCreateObject(BSTR url, IMFByteStream *byteStream,
                                   MF_OBJECT_TYPE type, IUnknown **cancelCookie,
                                   IMFAsyncCallback *callback, IUnknown *state) override {
        if (cancelCookie) *cancelCookie = nullptr;
        if (type != MF_OBJECT_MEDIASOURCE) return MF_E_UNSUPPORTED_BYTESTREAM_TYPE;
        IMFSourceResolver *resolver = nullptr;
        HRESULT hr = MFCreateSourceResolver(&resolver);
        if (FAILED(hr)) return hr;
        const DWORD flags = MF_RESOLUTION_MEDIASOURCE |
            MF_RESOLUTION_CONTENT_DOES_NOT_HAVE_TO_MATCH_EXTENSION_OR_MIME_TYPE;
        ResolveCallback *cb = new ResolveCallback(resolver, byteStream != nullptr,
                                                  callback, state);
        hr = byteStream
            ? resolver->BeginCreateObjectFromByteStream(byteStream, url, flags, nullptr,
                                                        nullptr, cb, nullptr)
            : resolver->BeginCreateObjectFromURL(url, flags, nullptr, nullptr, cb, nullptr);
        resolver->Release();
        if (FAILED(hr)) cb->Release();
        return hr;
    }
    STDMETHODIMP CancelObjectCreation(IUnknown *) override { return E_NOTIMPL; }
    STDMETHODIMP EndCreateObject(IMFAsyncResult *result, IUnknown **object) override {
        *object = nullptr;
        HRESULT hr = result->GetStatus();
        if (FAILED(hr)) return hr;
        return result->GetObject(object);
    }
};

// ---------------------------------------------------------------------
// Player
// ---------------------------------------------------------------------
struct Player {
    IMFMediaEngine *engine = nullptr;
    IMFMediaEngineEx *engineEx = nullptr;
    EngineNotify *notify = nullptr;
    HRESULT createHr = S_OK;
    double createMs = 0;
};

static thread_local HRESULT t_last_hr = S_OK;
API int sp5_last_hr() { return (int)t_last_hr; }

API Player *sp5_open(const wchar_t *url, int use_extension) {
    mf_acquire();
    Player *p = new Player();
    p->notify = new EngineNotify();
    double t = now_ms();
    IMFAttributes *attrs = nullptr;
    HRESULT hr = MFCreateAttributes(&attrs, 3);
    if (SUCCEEDED(hr)) {
        attrs->SetUnknown(MF_MEDIA_ENGINE_CALLBACK, p->notify);
        if (use_extension) {
            SourceExtension *ext = new SourceExtension();
            attrs->SetUnknown(MF_MEDIA_ENGINE_EXTENSION, ext);
            ext->Release();
        }
        IMFMediaEngineClassFactory *factory = nullptr;
        hr = CoCreateInstance(CLSID_MFMediaEngineClassFactory, nullptr, CLSCTX_INPROC_SERVER,
                              __uuidof(IMFMediaEngineClassFactory), (void**)&factory);
        if (SUCCEEDED(hr)) {
            hr = factory->CreateInstance(MF_MEDIA_ENGINE_AUDIOONLY, attrs, &p->engine);
            factory->Release();
        }
        attrs->Release();
    }
    p->createMs = now_ms() - t;
    p->createHr = hr;
    t_last_hr = hr;
    if (FAILED(hr)) {
        p->notify->Release();
        delete p;
        mf_release();
        return nullptr;
    }
    p->engine->QueryInterface(__uuidof(IMFMediaEngineEx), (void**)&p->engineEx);
    std::wstring uri = to_source_uri(url);
    BSTR bstr = SysAllocString(uri.c_str());
    p->notify->t0 = now_ms();
    hr = p->engine->SetSource(bstr);
    SysFreeString(bstr);
    t_last_hr = hr;
    return p;
}

API double sp5_create_ms(Player *p) { return p->createMs; }

// 1: metadata loaded, -1: error, 0: timeout.
API int sp5_wait_ready(Player *p, int timeout_ms) {
    WaitForSingleObject(p->notify->ready, timeout_ms);
    if (p->notify->errored) return -1;
    return p->notify->loaded ? 1 : 0;
}

API double sp5_event_ms(Player *p, int ev) { return p->notify->first[ev]; }
API int sp5_ended_count(Player *p) { return p->notify->endedCount; }
API int sp5_ended(Player *p) { return p->notify->ended ? 1 : 0; }
API int sp5_error(Player *p, int *code, int *hr) {
    *code = (int)p->notify->errCode.load();
    *hr = (int)p->notify->errHr.load();
    return p->notify->errored ? 1 : 0;
}

API int sp5_play(Player *p) {
    p->notify->ended = false;
    return (int)p->engine->Play();
}
API int sp5_pause(Player *p) { return (int)p->engine->Pause(); }
API int sp5_seek(Player *p, double s) { return (int)p->engine->SetCurrentTime(s); }
API double sp5_position(Player *p) { return p->engine->GetCurrentTime(); }
API double sp5_duration(Player *p) { return p->engine->GetDuration(); }
API int sp5_set_volume(Player *p, double v) { return (int)p->engine->SetVolume(v); }
API int sp5_set_loop(Player *p, int on) { return (int)p->engine->SetLoop(on ? TRUE : FALSE); }
API int sp5_set_rate(Player *p, double r) {
    p->engine->SetDefaultPlaybackRate(r);
    return (int)p->engine->SetPlaybackRate(r);
}
API double sp5_get_rate(Player *p) { return p->engine->GetPlaybackRate(); }
API int sp5_paused(Player *p) { return p->engine->IsPaused() ? 1 : 0; }
API int sp5_ready_state(Player *p) { return (int)p->engine->GetReadyState(); }
API int sp5_has_audio(Player *p) { return p->engine->HasAudio() ? 1 : 0; }

API void sp5_close(Player *p) {
    if (!p) return;
    EnterCriticalSection(&p->notify->lock);
    p->notify->closed = true;
    SetEvent(p->notify->ready);
    LeaveCriticalSection(&p->notify->lock);
    if (p->engine) {
        p->engine->Shutdown();
        if (p->engineEx) p->engineEx->Release();
        p->engine->Release();
    }
    p->notify->Release();
    delete p;
    mf_release();
}

// ---------------------------------------------------------------------
// WMA fixture: transcode a file Media Foundation reads (the wav fixture)
// with Windows' WMA encoder. Returns an HRESULT.
// ---------------------------------------------------------------------
API int sp5_make_wma(const wchar_t *in_path, const wchar_t *out_path) {
    mf_acquire();
    IMFSourceReader *reader = nullptr;
    IMFSinkWriter *writer = nullptr;
    IMFMediaType *pcm = nullptr, *outType = nullptr, *nativeType = nullptr;
    IMFCollection *types = nullptr;
    DWORD stream = 0;
    HRESULT hr = MFCreateSourceReaderFromURL(in_path, nullptr, &reader);
    if (SUCCEEDED(hr)) hr = MFCreateMediaType(&pcm);
    if (SUCCEEDED(hr)) {
        pcm->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
        pcm->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
        hr = reader->SetCurrentMediaType(MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, pcm);
    }
    if (SUCCEEDED(hr)) {
        pcm->Release();
        pcm = nullptr;
        hr = reader->GetCurrentMediaType(MF_SOURCE_READER_FIRST_AUDIO_STREAM, &pcm);
    }
    UINT32 rate = 0, channels = 0;
    if (SUCCEEDED(hr)) {
        pcm->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
        pcm->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &channels);
        hr = MFTranscodeGetAudioOutputAvailableTypes(MFAudioFormat_WMAudioV8,
                                                     MFT_ENUM_FLAG_ALL, nullptr, &types);
    }
    if (SUCCEEDED(hr)) {
        // The encoder lists fixed rate/channel/bitrate combinations. Prefer
        // the input's rate and channels, then the input's rate, then 44.1
        // kHz; within each, the highest bitrate. The source reader converts
        // the PCM to the chosen rate and channel count.
        DWORD n = 0;
        types->GetElementCount(&n);
        int bestScore = -1;
        UINT32 bestBytes = 0;
        for (DWORD i = 0; i < n; i++) {
            IUnknown *u = nullptr;
            IMFMediaType *t = nullptr;
            types->GetElement(i, &u);
            u->QueryInterface(IID_PPV_ARGS(&t));
            u->Release();
            UINT32 r = 0, c = 0, bytes = 0;
            t->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &r);
            t->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &c);
            t->GetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, &bytes);
            int score = (r == rate && c == channels) ? 3 : (r == rate) ? 2 : (r == 44100) ? 1 : 0;
            if (score > bestScore || (score == bestScore && bytes > bestBytes)) {
                if (outType) outType->Release();
                outType = t;
                bestScore = score;
                bestBytes = bytes;
            } else {
                t->Release();
            }
        }
        hr = outType ? S_OK : MF_E_TRANSCODE_NO_MATCHING_ENCODER;
    }
    if (SUCCEEDED(hr)) {
        UINT32 r = 0, c = 0;
        outType->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &r);
        outType->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &c);
        if (r != rate || c != channels) {
            pcm->Release();
            pcm = nullptr;
            hr = MFCreateMediaType(&pcm);
            if (SUCCEEDED(hr)) {
                pcm->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
                pcm->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_PCM);
                pcm->SetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, r);
                pcm->SetUINT32(MF_MT_AUDIO_NUM_CHANNELS, c);
                pcm->SetUINT32(MF_MT_AUDIO_BITS_PER_SAMPLE, 16);
                pcm->SetUINT32(MF_MT_AUDIO_BLOCK_ALIGNMENT, c * 2);
                pcm->SetUINT32(MF_MT_AUDIO_AVG_BYTES_PER_SECOND, r * c * 2);
                pcm->SetUINT32(MF_MT_ALL_SAMPLES_INDEPENDENT, TRUE);
                hr = reader->SetCurrentMediaType(MF_SOURCE_READER_FIRST_AUDIO_STREAM, nullptr, pcm);
            }
        }
    }
    if (SUCCEEDED(hr)) hr = MFCreateSinkWriterFromURL(out_path, nullptr, nullptr, &writer);
    if (SUCCEEDED(hr)) hr = writer->AddStream(outType, &stream);
    if (SUCCEEDED(hr)) hr = writer->SetInputMediaType(stream, pcm, nullptr);
    if (SUCCEEDED(hr)) hr = writer->BeginWriting();
    while (SUCCEEDED(hr)) {
        DWORD flags = 0;
        LONGLONG ts = 0;
        IMFSample *sample = nullptr;
        hr = reader->ReadSample(MF_SOURCE_READER_FIRST_AUDIO_STREAM, 0, nullptr, &flags, &ts, &sample);
        if (FAILED(hr)) break;
        if (sample) {
            hr = writer->WriteSample(stream, sample);
            sample->Release();
        }
        if (flags & MF_SOURCE_READERF_ENDOFSTREAM) break;
    }
    if (SUCCEEDED(hr)) hr = writer->Finalize();
    if (types) types->Release();
    if (outType) outType->Release();
    if (pcm) pcm->Release();
    if (writer) writer->Release();
    if (reader) reader->Release();
    mf_release();
    return (int)hr;
}
