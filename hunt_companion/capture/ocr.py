"""Text recognition with the OCR engine built into Windows (Windows.Media.Ocr), nothing to install.

Python can't call WinRT without extra packages, but Windows PowerShell 5.1 (powershell.exe, part of
every Windows 10/11) can. The image goes to it on stdin and the text comes back on stdout, so the
picture never touches the disk.

  ocr.read(png_bytes, scales=(1, 2)) -> [Result(lines=[Line(text, words=[Word(text, x, y, w, h)])])]
"""
from __future__ import annotations

import base64
import json
import subprocess
from dataclasses import dataclass, field

from hunt_companion.ffmpeg import NOWIN

TIMEOUT = 30.0

# Reads PNG/BMP/JPEG bytes from stdin, prints one JSON object: {"lang", "w", "h", "lines": [...]}.
# lang = "" picks the first of the user's profile languages that has an OCR recognizer.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)  # accents: 'Botín', not the OEM code page
try {
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-Op($op, [type]$t) {
  $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $null = $task.Wait(-1); $task.Result }
$in = [Console]::OpenStandardInput(); $ms = New-Object IO.MemoryStream; $in.CopyTo($ms)
$ras = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$dw = New-Object Windows.Storage.Streams.DataWriter($ras.GetOutputStreamAt(0))
$dw.WriteBytes($ms.ToArray())
$null = Wait-Op ($dw.StoreAsync()) ([uint32]); $null = Wait-Op ($dw.FlushAsync()) ([bool])
$dec = Wait-Op ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
$lang = '__LANG__'
if ($lang) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language($lang))) }
else { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $eng) { throw "no OCR recognizer for '$lang'" }
$norm = __NORM__  # >0: scales are relative to an image this tall
$passes = foreach ($rel in @(__SCALES__)) {
  $scale = if ($norm -gt 0) { $rel * $norm / $dec.PixelHeight } else { $rel }
  $tf = New-Object Windows.Graphics.Imaging.BitmapTransform
  $tf.ScaledWidth = [uint32]($dec.PixelWidth * $scale); $tf.ScaledHeight = [uint32]($dec.PixelHeight * $scale)
  $tf.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Cubic
  $bmp = Wait-Op ($dec.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
    [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $tf,
    [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,
    [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $res = Wait-Op ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $lines = foreach ($l in $res.Lines) {
    @{ t = $l.Text; w = @(foreach ($x in $l.Words) { $r = $x.BoundingRect
       @{ t = $x.Text; b = @([int]($r.X / $scale), [int]($r.Y / $scale), [int]($r.Width / $scale),
                           [int]($r.Height / $scale)) } }) } }
  @{ scale = $rel; lines = @($lines) }
}
$out = @{ lang = $eng.RecognizerLanguage.LanguageTag; w = $dec.PixelWidth; h = $dec.PixelHeight; passes = @($passes) }
[Console]::Out.Write(($out | ConvertTo-Json -Depth 10 -Compress))
} catch { [Console]::Out.Write((@{ error = $_.Exception.Message } | ConvertTo-Json -Compress)) }
"""


@dataclass
class Word:
    text: str
    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


@dataclass
class Line:
    text: str
    words: list[Word] = field(default_factory=list)

    @property
    def box(self) -> tuple[int, int, int, int]:
        """(x0, y0, x1, y1) around all words."""
        xs = [w.x for w in self.words] + [w.x + w.w for w in self.words]
        ys = [w.y for w in self.words] + [w.y + w.h for w in self.words]
        return (min(xs), min(ys), max(xs), max(ys)) if self.words else (0, 0, 0, 0)


@dataclass
class Result:
    lang: str
    width: int
    height: int
    lines: list[Line]
    scale: float = 1.0


def parse(raw: dict) -> list[Result]:
    """One Result per scale the image was read at."""
    out = []
    for p in raw.get("passes") or []:
        lines = []
        for ln in p.get("lines") or []:
            words = [Word(w["t"], *w["b"]) for w in ln.get("w") or []]
            lines.append(Line(ln.get("t", ""), words))
        out.append(Result(raw.get("lang", ""), int(raw.get("w", 0)), int(raw.get("h", 0)), lines,
                          float(p.get("scale", 1.0))))
    return out


def available_languages() -> list[str]:
    cmd = ("$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime];"
           "[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object LanguageTag")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                       capture_output=True, text=True, timeout=TIMEOUT, creationflags=NOWIN)
    return [s.strip() for s in r.stdout.splitlines() if s.strip()]


def read(image: bytes, lang: str = "", scales: tuple[float, ...] = (1.0,), norm_height: int = 0) -> list[Result]:
    """OCR an encoded image (PNG/BMP/JPEG) once per scale (the image is enlarged first: each scale
    misses different small numbers, so callers can vote). Word boxes come back in the original
    image's pixels. With norm_height, scales are relative to that image height (1.0 = resize to it).
    Raises RuntimeError when the engine fails."""
    if any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-" for c in lang):
        raise ValueError(f"bad language tag: {lang!r}")
    script = _SCRIPT.replace("__LANG__", lang).replace("__NORM__", str(int(norm_height))).replace("__SCALES__", ",".join(f"{float(x):.3f}" for x in scales))
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                       input=image, capture_output=True, timeout=TIMEOUT, creationflags=NOWIN)
    try:
        raw = json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise RuntimeError(f"Windows OCR failed (exit {r.returncode})") from None
    if raw.get("error"):
        raise RuntimeError(f"Windows OCR failed: {raw['error']}")
    return parse(raw)
