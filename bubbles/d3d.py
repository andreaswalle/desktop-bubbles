"""Minimal Direct3D 11 and DirectComposition access through ctypes."""

import ctypes
import uuid
from ctypes import wintypes as w

P = ctypes.c_void_p
UINT = ctypes.c_uint
FLOAT = ctypes.c_float
HRESULT = ctypes.c_long  # checked manually, so failures name the call
ref = ctypes.byref

FORMAT_BGRA8 = 87

_d3d11 = ctypes.WinDLL("d3d11")
_d3d11.D3D11CreateDevice.restype = HRESULT
_d3d11.D3D11CreateDevice.argtypes = [P, UINT, P, UINT, P, UINT, UINT, P, P, P]
_compiler = ctypes.WinDLL("d3dcompiler_47")
_compiler.D3DCompile.restype = HRESULT
_compiler.D3DCompile.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, P, P,
                                 ctypes.c_char_p, ctypes.c_char_p, UINT, UINT, P, P]
_dcomp = ctypes.WinDLL("dcomp")
_dcomp.DCompositionCreateDevice.restype = HRESULT
_dcomp.DCompositionCreateDevice.argtypes = [P, P, P]


def check(hr, what):
    if hr < 0:
        raise OSError(f"{what} failed: 0x{hr & 0xFFFFFFFF:08X}")


def guid(text):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


IID_IDXGIDevice = guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
IID_IDXGIFactory2 = guid("50c83a1c-e072-4c48-87b0-3630fa36a6d0")
IID_ID3D11Texture2D = guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")
IID_IDCompositionDevice = guid("c37ea93a-e7aa-450d-b16f-9746cb0407f3")


class Com:
    """An owned COM pointer whose methods are called by vtable index."""

    def __init__(self, ptr):
        self.ptr = ptr
        self._methods = {}

    def call(self, index, restype, argtypes, *args):
        method = self._methods.get(index)
        if method is None:
            vtable = ctypes.cast(self.ptr, ctypes.POINTER(ctypes.POINTER(P)))[0]
            method = ctypes.WINFUNCTYPE(restype, P, *argtypes)(vtable[index])
            self._methods[index] = method
        return method(self.ptr, *args)

    def create(self, what, index, argtypes, *args):
        """Call a method whose last parameter returns a new COM object."""
        out = P()
        check(self.call(index, HRESULT, [*argtypes, P], *args, ref(out)), what)
        return Com(out.value)

    def release(self):
        if self.ptr:
            self.call(2, ctypes.c_ulong, [])
            self.ptr = None
            self._methods.clear()


class SWAP_CHAIN_DESC1(ctypes.Structure):
    _fields_ = [(n, UINT) for n in (
        "Width", "Height", "Format", "Stereo", "SampleCount", "SampleQuality", "BufferUsage",
        "BufferCount", "Scaling", "SwapEffect", "AlphaMode", "Flags")]


class PRESENT_PARAMETERS(ctypes.Structure):
    _fields_ = [("DirtyRectsCount", UINT), ("pDirtyRects", P), ("pScrollRect", P),
                ("pScrollOffset", P)]


class BUFFER_DESC(ctypes.Structure):
    _fields_ = [(n, UINT) for n in (
        "ByteWidth", "Usage", "BindFlags", "CPUAccessFlags", "MiscFlags", "Stride")]


class TEXTURE2D_DESC(ctypes.Structure):
    _fields_ = [(n, UINT) for n in (
        "Width", "Height", "MipLevels", "ArraySize", "Format", "SampleCount", "SampleQuality",
        "Usage", "BindFlags", "CPUAccessFlags", "MiscFlags")]


class RT_BLEND(ctypes.Structure):
    _fields_ = [(n, UINT) for n in ("Enable", "Src", "Dest", "Op", "SrcA", "DestA", "OpA")]
    _fields_ += [("WriteMask", ctypes.c_ubyte)]


class BLEND_DESC(ctypes.Structure):
    _fields_ = [("AlphaToCoverage", w.BOOL), ("Independent", w.BOOL), ("RT", RT_BLEND * 8)]


class SAMPLER_DESC(ctypes.Structure):
    _fields_ = [("Filter", UINT), ("U", UINT), ("V", UINT), ("W", UINT), ("MipLODBias", FLOAT),
                ("MaxAnisotropy", UINT), ("ComparisonFunc", UINT), ("Border", FLOAT * 4),
                ("MinLOD", FLOAT), ("MaxLOD", FLOAT)]


class VIEWPORT(ctypes.Structure):
    _fields_ = [(n, FLOAT) for n in ("X", "Y", "Width", "Height", "MinDepth", "MaxDepth")]


class MAPPED(ctypes.Structure):
    _fields_ = [("pData", P), ("RowPitch", UINT), ("DepthPitch", UINT)]


def compile_shader(source, entry, target):
    code, errors = P(), P()
    hr = _compiler.D3DCompile(source, len(source), b"bubble.hlsl", None, None,
                              entry, target, 1 << 15, 0, ref(code), ref(errors))
    if hr < 0:
        text = ""
        if errors.value:
            blob = Com(errors.value)
            text = ctypes.string_at(blob.call(3, P, []), blob.call(4, ctypes.c_size_t, []))
            text = text.decode(errors="replace")
            blob.release()
        raise RuntimeError(f"Shader {entry.decode()} did not compile:\n{text}")
    if errors.value:
        Com(errors.value).release()
    blob = Com(code.value)
    data = ctypes.string_at(blob.call(3, P, []), blob.call(4, ctypes.c_size_t, []))
    blob.release()
    return data


class Device:
    """A D3D11 device plus the few operations the bubbles need."""

    def __init__(self):
        dev, ctx = P(), P()
        check(_d3d11.D3D11CreateDevice(None, 1, None, 0x20, None, 0, 7,
                                       ref(dev), None, ref(ctx)), "D3D11CreateDevice")
        self.dev, self.ctx = Com(dev.value), Com(ctx.value)

    def shaders(self, source):
        vs = compile_shader(source, b"vs_main", b"vs_5_0")
        ps = compile_shader(source, b"ps_main", b"ps_5_0")
        args = [ctypes.c_char_p, ctypes.c_size_t, P]
        return (self.dev.create("CreateVertexShader", 12, args, vs, len(vs), None),
                self.dev.create("CreatePixelShader", 15, args, ps, len(ps), None))

    def constant_buffer(self, size):
        desc = BUFFER_DESC(ByteWidth=size, BindFlags=4)
        return self.dev.create("CreateBuffer", 3, [P, P], ref(desc), None)

    def premultiplied_blend(self):
        desc = BLEND_DESC()
        desc.RT[0] = RT_BLEND(1, 2, 6, 1, 2, 6, 1, 15)
        return self.dev.create("CreateBlendState", 20, [P], ref(desc))

    def linear_sampler(self):
        desc = SAMPLER_DESC(Filter=0x15, U=3, V=3, W=3, MaxAnisotropy=1, ComparisonFunc=1,
                            MaxLOD=1000)
        return self.dev.create("CreateSamplerState", 23, [P], ref(desc))

    def texture(self, width, height, mips=1, usage=0, bind=0, cpu=0, misc=0):
        desc = TEXTURE2D_DESC(width, height, mips, 1, FORMAT_BGRA8, 1, 0, usage, bind, cpu, misc)
        return self.dev.create("CreateTexture2D", 5, [P, P], ref(desc), None)

    def render_target(self, texture):
        return self.dev.create("CreateRenderTargetView", 9, [P, P], texture.ptr, None)

    def upload(self, resource, data, row_pitch=0):
        self.ctx.call(48, None, [P, UINT, P, P, UINT, UINT], resource.ptr, 0, None, data,
                      row_pitch, 0)

    def image(self, width, height, bgra):
        """Create a mipmapped image. Returns (texture, shader view)."""
        texture = self.texture(width, height, mips=0, bind=0x28, misc=1)
        self.upload(texture, bgra, width * 4)
        view = self.dev.create("CreateShaderResourceView", 7, [P, P], texture.ptr, None)
        self.ctx.call(54, None, [P], view.ptr)  # GenerateMips
        return texture, view

    def read_back(self, texture, width, height):
        staging = self.texture(width, height, usage=3, cpu=0x20000)
        try:
            self.ctx.call(47, None, [P, P], staging.ptr, texture.ptr)  # CopyResource
            mapped = MAPPED()
            check(self.ctx.call(14, HRESULT, [P, UINT, UINT, UINT, P], staging.ptr, 0, 1, 0,
                                ref(mapped)), "Map")
            rows = [ctypes.string_at(mapped.pData + y * mapped.RowPitch, width * 4)
                    for y in range(height)]
            self.ctx.call(15, None, [P, UINT], staging.ptr, 0)
            return b"".join(rows)
        finally:
            staging.release()

    def close(self):
        self.ctx.release()
        self.dev.release()


class TransparentSurface:
    """A per-pixel transparent swapchain shown in a window by DirectComposition."""

    def __init__(self, device, hwnd, width, height):
        self._owned = []
        try:
            own = self._own
            dxgi_ptr = P()
            check(device.dev.call(0, HRESULT, [P, P], IID_IDXGIDevice, ref(dxgi_ptr)),
                  "QueryInterface(IDXGIDevice)")
            dxgi = own(Com(dxgi_ptr.value))
            adapter = own(dxgi.create("GetAdapter", 7, []))
            factory = own(adapter.create("GetParent", 6, [P], IID_IDXGIFactory2))
            desc = SWAP_CHAIN_DESC1(
                Width=width, Height=height, Format=FORMAT_BGRA8, SampleCount=1,
                BufferUsage=0x20, BufferCount=2, Scaling=0,
                SwapEffect=3, AlphaMode=1)  # flip sequential, premultiplied alpha
            self.swapchain = own(factory.create(
                "CreateSwapChainForComposition", 24, [P, P, P], device.dev.ptr, ref(desc), None))
            self.texture = own(self.swapchain.create(
                "GetBuffer", 9, [UINT, P], 0, IID_ID3D11Texture2D))
            self.target = own(device.render_target(self.texture))

            comp_ptr = P()
            check(_dcomp.DCompositionCreateDevice(dxgi.ptr, IID_IDCompositionDevice,
                                                  ref(comp_ptr)), "DCompositionCreateDevice")
            comp = own(Com(comp_ptr.value))
            window = own(comp.create("CreateTargetForHwnd", 6, [w.HWND, w.BOOL], hwnd, True))
            visual = own(comp.create("CreateVisual", 7, []))
            check(visual.call(15, HRESULT, [P], self.swapchain.ptr), "SetContent")
            check(window.call(3, HRESULT, [P], visual.ptr), "SetRoot")
            check(comp.call(3, HRESULT, []), "Commit")
        except BaseException:
            self.close()
            raise

    def _own(self, obj):
        self._owned.append(obj)
        return obj

    def present(self, dirty=None):
        """Show the frame. `dirty` limits recomposition to (l, t, r, b) rectangles."""
        params = PRESENT_PARAMETERS()
        if dirty:
            rects = (w.RECT * len(dirty))(*(w.RECT(*r) for r in dirty))
            params.DirtyRectsCount = len(dirty)
            params.pDirtyRects = ctypes.cast(rects, P)
        check(self.swapchain.call(22, HRESULT, [UINT, UINT, P], 1, 0, ref(params)), "Present1")

    def close(self):
        while self._owned:
            self._owned.pop().release()
