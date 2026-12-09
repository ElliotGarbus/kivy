import ctypes, os, sys
from ctypes import c_int, c_void_p, c_uint32, POINTER, Structure
class Surface(Structure):
    _fields_ = [('flags', c_uint32), ('format', c_uint32), ('w', c_int), ('h', c_int),
                ('pitch', c_int), ('pixels', c_void_p)]
libdir, image_dll, png = sys.argv[1], sys.argv[2], sys.argv[3]
os.add_dll_directory(libdir)
sdl = ctypes.CDLL(os.path.join(libdir, 'SDL3.dll'))
img = ctypes.CDLL(os.path.join(libdir, image_dll))
img.IMG_Load.restype = POINTER(Surface); img.IMG_Load.argtypes = [ctypes.c_char_p]
sdl.SDL_GetPixelFormatName.restype = ctypes.c_char_p
s = img.IMG_Load(png.encode()).contents
raw = ctypes.string_at(s.pixels, min(s.pitch * s.h, 16))
print(image_dll, s.w, 'x', s.h, sdl.SDL_GetPixelFormatName(s.format).decode(), 'pitch', s.pitch, 'bytes', raw.hex(' '))
class Palette(Structure):
    _fields_ = [('ncolors', c_int), ('colors', POINTER(ctypes.c_uint8 * 4))]
sdl.SDL_GetSurfacePalette.restype = POINTER(Palette); sdl.SDL_GetSurfacePalette.argtypes = [c_void_p]
sdl.SDL_ConvertSurface.restype = POINTER(Surface); sdl.SDL_ConvertSurface.argtypes = [c_void_p, c_uint32]
sdl.SDL_GetSurfaceColorKey.argtypes = [c_void_p, c_void_p]; sdl.SDL_GetSurfaceColorKey.restype = ctypes.c_bool
sp = img.IMG_Load(png.encode())
pal = sdl.SDL_GetSurfacePalette(sp)
if pal:
    p = pal.contents
    print('  palette', p.ncolors, [tuple(p.colors[i]) for i in range(p.ncolors)])
print('  colorkey', sdl.SDL_GetSurfaceColorKey(sp, None))
RGB24 = 0x17101803
c = sdl.SDL_ConvertSurface(sp, RGB24).contents
print('  -> RGB24', sdl.SDL_GetPixelFormatName(c.format).decode(), ctypes.string_at(c.pixels, 12).hex(' '))
